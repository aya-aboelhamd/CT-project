import logging
import re
import socket
import threading
from contextlib import contextmanager

from config import (
    HOST,
    PORT,
    ENCODING,
    LOG_FILE,
    SERVER_FILES_DIR,
    TRANSFER_TIMEOUT,
    MAX_UPLOAD_SIZE
)

from protocol import Connection, ProtocolError, parse_message, build_message

from file_utils import (
    ensure_folders,
    is_valid_filename,
    is_valid_sha256,
    safe_path,
    sha256_of_file,
    list_server_files
)

from file_transfer import (
    send_file,
    receive_verified,
    TransferError,
    FinalizeError
)

from commands import run_command


log = logging.getLogger("server")

clients = {}
clients_lock = threading.Lock()

COMMAND_ARGS = {
    "LOGIN": 1,
    "USERS": 0,
    "LIST_FILES": 0,
    "UPLOAD": 3,
    "DOWNLOAD": 1,
    "FILE_OK": 1,
    "FILE_ERROR": 1,
    "HELP": 0,
    "LOGOUT": 0,
    "RUN": 1
}

NO_LOGIN_NEEDED = {"LOGIN", "HELP", "LOGOUT"}

USERNAME_RE = re.compile(r"[A-Za-z0-9_-]{1,20}")
SIZE_RE = re.compile(r"[0-9]{1,15}")


class Session:
    def __init__(self, conn, addr):
        self.conn = conn
        self.addr = addr
        self.username = None
        self.pending_download = None

    @property
    def who(self):
        return f"{self.username or '-'}@{self.addr[0]}:{self.addr[1]}"


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding=ENCODING),
            logging.StreamHandler()
        ]
    )


def error(code, text):
    return build_message("ERROR", code, text)


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


@contextmanager
def transfer_timeout(sock):
    sock.settimeout(TRANSFER_TIMEOUT)

    try:
        yield
    finally:
        try:
            sock.settimeout(None)
        except OSError:
            pass


def handle_login(session, requested):
    if session.username is not None:
        return error(
            "ALREADY_LOGGED_IN",
            f"Already logged in as {session.username}"
        )

    if not requested:
        log.warning("Login failed from %s - empty username", session.who)
        return error("BAD_USERNAME", "Username cannot be empty")

    if not USERNAME_RE.fullmatch(requested):
        log.warning("Login failed from %s - invalid username", session.who)
        return error(
            "BAD_USERNAME",
            "Use 1-20 characters: letters, digits, _ or -"
        )

    with clients_lock:
        taken = any(
            name.lower() == requested.lower()
            for name in clients
        )

        if not taken:
            clients[requested] = session.conn

    if taken:
        log.warning(
            "Login failed from %s - username '%s' already in use",
            session.who,
            requested
        )
        return error("USERNAME_TAKEN", "Username already in use")

    session.username = requested

    log.info("Login OK: %s", session.who)

    return build_message("OK", f"Welcome {requested}")


def handle_list_files(session):
    files = list_server_files()

    log.info(
        "LIST_FILES by %s (%d files)",
        session.who,
        len(files)
    )

    return build_message(
        "FILES",
        ",".join(f"{name}:{size}" for name, size in files)
    )


def handle_upload(session, args):
    name, size_text, expected_hash = args
    conn = session.conn

    if not is_valid_filename(name):
        log.warning(
            "Upload rejected from %s - bad filename %r",
            session.who,
            name[:50]
        )
        return error("BAD_FILENAME", "Invalid file name"), False

    if (
        not SIZE_RE.fullmatch(size_text)
        or int(size_text) > MAX_UPLOAD_SIZE
    ):
        log.warning(
            "Upload rejected from %s - bad size %r for %s",
            session.who,
            size_text[:20],
            name
        )
        return error(
            "BAD_SIZE",
            f"Size must be a number up to {MAX_UPLOAD_SIZE} bytes"
        ), False

    if not is_valid_sha256(expected_hash):
        log.warning(
            "Upload rejected from %s - bad hash for %s",
            session.who,
            name
        )
        return error(
            "BAD_HASH",
            "SHA-256 must be 64 lowercase hex characters"
        ), False

    size = int(size_text)

    try:
        dest = safe_path(SERVER_FILES_DIR, name)
    except ValueError:
        return error("BAD_FILENAME", "Invalid file name"), False

    conn.send_line("OK|READY")

    log.info(
        "Upload started: %s -> %s (%d bytes)",
        session.who,
        name,
        size
    )

    try:
        with transfer_timeout(conn.sock):
            match, actual = receive_verified(
                conn,
                dest,
                size,
                expected_hash
            )

    except FinalizeError as e:
        log.error(
            "Upload failed (finalize) %s %s: %s",
            session.who,
            name,
            e
        )
        return error(
            "TRANSFER_FAILED",
            "Could not save the file on the server"
        ), False

    except TransferError as e:
        log.error(
            "Upload failed %s %s: %s",
            session.who,
            name,
            e
        )
        return None, True

    if match:
        log.info(
            "Upload OK: %s %s (%d bytes) sha256=%s",
            session.who,
            name,
            size,
            actual
        )

        return build_message("FILE_OK", name, actual), False

    log.warning(
        "Upload INTEGRITY ERROR: %s %s expected=%s actual=%s",
        session.who,
        name,
        expected_hash,
        actual
    )

    return build_message(
        "FILE_ERROR",
        name,
        expected_hash,
        actual
    ), False


def handle_download(session, name):
    if not is_valid_filename(name):
        log.warning(
            "Download rejected from %s - bad filename %r",
            session.who,
            name[:50]
        )
        return error("BAD_FILENAME", "Invalid file name"), False

    try:
        path = safe_path(SERVER_FILES_DIR, name)
    except ValueError:
        return error("BAD_FILENAME", "Invalid file name"), False

    if not path.is_file():
        log.warning(
            "Download failed for %s - file not found: %s",
            session.who,
            name
        )
        return error("FILE_NOT_FOUND", name), False

    try:
        size = path.stat().st_size
        digest = sha256_of_file(path)

    except OSError as e:
        log.error(
            "Download failed for %s - cannot read %s: %s",
            session.who,
            name,
            e
        )
        return error("INTERNAL_ERROR", "Cannot read the file"), False

    session.conn.send_line(
        build_message("FILE", name, size, digest)
    )

    log.info(
        "Download started: %s <- %s (%d bytes) sha256=%s",
        session.who,
        name,
        size,
        digest
    )

    try:
        with transfer_timeout(session.conn.sock):
            sent = send_file(session.conn, path)

    except TransferError as e:
        log.error(
            "Download failed %s %s: %s",
            session.who,
            name,
            e
        )
        return None, True

    if sent != size:
        log.error(
            "Download size mismatch %s %s: announced %d, sent %d",
            session.who,
            name,
            size,
            sent
        )
        return None, True

    session.pending_download = name

    return None, False


def handle_file_report(session, command, name):
    if session.pending_download != name:
        return error(
            "BAD_ARGUMENTS",
            "No matching download in progress"
        )

    session.pending_download = None

    if command == "FILE_OK":
        log.info(
            "Download verified by client: %s %s",
            session.who,
            name
        )
    else:
        log.warning(
            "Download INTEGRITY ERROR reported by client: %s %s",
            session.who,
            name
        )

    return build_message("OK", "ACK")


def process_request(session, command, args):
    if command not in COMMAND_ARGS:
        return error(
            "UNKNOWN_COMMAND",
            f"Unknown command: {command or '(empty)'}"
        ), False

    expected = COMMAND_ARGS[command]

    if len(args) != expected:
        return error(
            "BAD_ARGUMENTS",
            f"{command} expects {expected} argument(s)"
        ), False

    if command not in NO_LOGIN_NEEDED and session.username is None:
        return error(
            "NOT_LOGGED_IN",
            "Please LOGIN first"
        ), False

    if command == "LOGIN":
        return handle_login(session, args[0]), False

    if command == "USERS":
        with clients_lock:
            names = sorted(clients)

        return build_message("USERS", ",".join(names)), False

    if command == "LIST_FILES":
        return handle_list_files(session), False

    if command == "UPLOAD":
        return handle_upload(session, args)

    if command == "DOWNLOAD":
        return handle_download(session, args[0])

    if command in ("FILE_OK", "FILE_ERROR"):
        return handle_file_report(
            session,
            command,
            args[0]
        ), False

    if command == "RUN":
        try:
            result = run_command(args[0])
            return build_message("RESULT", result), False
        except ValueError:
            return error(
                "UNSUPPORTED_COMMAND",
                "Command is not supported"
            ), False

    if command == "HELP":
        return build_message(
            "OK",
            ",".join(COMMAND_ARGS)
        ), False

    if command == "LOGOUT":
        return build_message("OK", "Goodbye"), True

    return error("INTERNAL_ERROR", "Unhandled command"), False


def handle_client(sock, addr):
    conn = Connection(sock)
    session = Session(conn, addr)

    log.info(
        "Client connected: %s:%s",
        addr[0],
        addr[1]
    )

    try:
        while True:
            try:
                line = conn.recv_line()

            except ProtocolError as e:
                try:
                    conn.send_line(error(str(e), "Invalid message"))
                except OSError:
                    pass
                break

            if line is None:
                break

            command, args = parse_message(line)

            try:
                reply, close_now = process_request(
                    session,
                    command,
                    args
                )

            except Exception:
                log.exception(
                    "Unexpected error while handling %r from %s",
                    command,
                    session.who
                )
                reply = error("INTERNAL_ERROR", "Server error")
                close_now = False

            if reply is not None:
                conn.send_line(reply)

            if close_now:
                break

    except OSError as e:
        log.warning(
            "Connection error with %s - %s",
            session.who,
            e
        )

    finally:
        remove_client(session)


def remove_client(session):
    if session.username is not None:
        with clients_lock:
            if clients.get(session.username) is session.conn:
                del clients[session.username]

    session.conn.close()

    log.info(
        "Client disconnected: %s",
        session.who
    )


def main():
    setup_logging()
    ensure_folders()

    server = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    server.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1
    )

    try:
        server.bind((HOST, PORT))

    except OSError as e:
        log.error(
            "Cannot bind to %s:%s - %s",
            HOST,
            PORT,
            e
        )
        server.close()
        return

    server.listen()
    server.settimeout(1.0)

    log.info(
        "Server started on %s:%s (files folder: %s)",
        HOST,
        PORT,
        SERVER_FILES_DIR
    )

    print(f"Server listening on port {PORT}")
    print(
        f"Clients on the network should connect to: "
        f"{get_local_ip()}:{PORT}"
    )

    try:
        while True:
            try:
                client_sock, addr = server.accept()

            except socket.timeout:
                continue

            client_sock.settimeout(None)

            threading.Thread(
                target=handle_client,
                args=(client_sock, addr),
                daemon=True
            ).start()

    except KeyboardInterrupt:
        log.info("Server shutting down")

    finally:
        server.close()


if __name__ == "__main__":
    main()