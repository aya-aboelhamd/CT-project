import re
import socket
import threading

from config import HOST, PORT, SERVER_FILES_DIR, MAX_UPLOAD_SIZE
from protocol import Connection, ProtocolError, parse_message, build_message, DELIMITER
from file_utils import (ensure_folders, is_valid_filename, is_valid_sha256,
                        safe_path, sha256_of_file, list_server_files)
from file_transfer import send_file, receive_verified, TransferError
from commands import run_command
from logger import setup_logger, log_info, log_warning, log_error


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
    "RUN": 1,
    "CHAT": 1,
    "PM": 2,
    "HELP": 0,
    "LOGOUT": 0,
}
NO_LOGIN_NEEDED = {"LOGIN", "HELP", "LOGOUT"}

USERNAME_RE = re.compile(r"[A-Za-z0-9_-]{1,20}")
SIZE_RE = re.compile(r"[0-9]{1,15}")
MAX_CHAT_LEN = 500


class Session:

    def __init__(self, conn, addr):
        self.conn = conn
        self.addr = addr
        self.username = None

    @property
    def who(self):
        return f"{self.username or '-'}@{self.addr[0]}:{self.addr[1]}"


def error(code, text):
    return build_message("ERROR", code, text)


def broadcast(message, exclude=None):
    with clients_lock:
        targets = [(n, c) for n, c in clients.items() if c is not exclude]
    delivered = 0
    for name, conn in targets:
        if conn.try_send_line(message):
            delivered += 1
        else:
            log_warning("Could not deliver a message to %s", name)
    return delivered


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def handle_login(session, requested):
    if session.username is not None:
        return error("ALREADY_LOGGED_IN", f"Already logged in as {session.username}")

    if not requested:
        log_warning("Login failed from %s - empty username", session.who)
        return error("BAD_USERNAME", "Username cannot be empty")

    if not USERNAME_RE.fullmatch(requested):
        log_warning("Login failed from %s - invalid username", session.who)
        return error("BAD_USERNAME", "Use 1-20 characters: letters, digits, _ or -")

    with clients_lock:
        taken = any(name.lower() == requested.lower() for name in clients)
        if not taken:
            clients[requested] = session.conn

    if taken:
        log_warning("Login failed from %s - username '%s' already in use", session.who, requested)
        return error("USERNAME_TAKEN", "Username already in use")

    session.username = requested
    log_info("Login OK: %s", session.who)
    broadcast(build_message("INFO", f"{requested} joined"), exclude=session.conn)
    return build_message("OK", f"Welcome {requested}")


def handle_list_files(session):
    files = list_server_files()
    log_info("LIST_FILES by %s (%d files)", session.who, len(files))
    return build_message("FILES", ",".join(f"{name}:{size}" for name, size in files))


def handle_upload(session, args):
    name, size_text, expected_hash = args
    conn = session.conn

    if not is_valid_filename(name):
        log_warning("Upload rejected from %s - bad filename %r", session.who, name[:50])
        return error("BAD_FILENAME", "Invalid file name"), False

    if not SIZE_RE.fullmatch(size_text) or int(size_text) > MAX_UPLOAD_SIZE:
        log_warning("Upload rejected from %s - bad size %r for %s", session.who, size_text[:20], name)
        return error("BAD_SIZE", f"Size must be a number up to {MAX_UPLOAD_SIZE} bytes"), False

    if not is_valid_sha256(expected_hash):
        log_warning("Upload rejected from %s - bad hash for %s", session.who, name)
        return error("BAD_HASH", "SHA-256 must be 64 lowercase hex characters"), False

    size = int(size_text)
    try:
        dest = safe_path(SERVER_FILES_DIR, name)
    except ValueError:
        return error("BAD_FILENAME", "Invalid file name"), False

    conn.send_line("OK|READY")
    log_info("Upload started: %s -> %s (%d bytes)", session.who, name, size)

    try:
        match, actual = receive_verified(conn, dest, size, expected_hash)
    except TransferError as e:
        log_error("Upload failed %s %s: %s", session.who, name, e)
        return None, True

    if match:
        log_info("Upload OK: %s %s (%d bytes) sha256=%s", session.who, name, size, actual)
        return build_message("FILE_OK", name, actual), False

    log_warning("Upload INTEGRITY ERROR: %s %s expected=%s actual=%s",
                session.who, name, expected_hash, actual)
    return build_message("FILE_ERROR", name, expected_hash, actual), False


def handle_download(session, name):
    if not is_valid_filename(name):
        log_warning("Download rejected from %s - bad filename %r", session.who, name[:50])
        return error("BAD_FILENAME", "Invalid file name"), False

    try:
        path = safe_path(SERVER_FILES_DIR, name)
    except ValueError:
        return error("BAD_FILENAME", "Invalid file name"), False

    if not path.is_file():
        log_warning("Download failed for %s - file not found: %s", session.who, name)
        return error("FILE_NOT_FOUND", name), False

    try:
        size = path.stat().st_size
        digest = sha256_of_file(path)
    except OSError as e:
        log_error("Download failed for %s - cannot read %s: %s", session.who, name, e)
        return error("INTERNAL_ERROR", "Cannot read the file"), False

    with session.conn.send_lock:
        session.conn.send_line(build_message("FILE", name, size, digest))
        log_info("Download started: %s <- %s (%d bytes) sha256=%s", session.who, name, size, digest)

        try:
            send_file(session.conn, path)
        except TransferError as e:
            log_error("Download failed %s %s: %s", session.who, name, e)
            return None, True

    return None, False


def check_chat_text(text):
    if not text.strip():
        return error("EMPTY_MESSAGE", "Message cannot be empty")
    if len(text) > MAX_CHAT_LEN:
        return error("MESSAGE_TOO_LONG", f"Maximum {MAX_CHAT_LEN} characters")
    return None


def handle_chat(session, text):
    problem = check_chat_text(text)
    if problem:
        return problem
    text = text.strip()
    delivered = broadcast(build_message("CHAT", session.username, text), exclude=session.conn)
    log_info("CHAT public from %s to %d user(s): %s", session.who, delivered, text[:100])
    return build_message("OK", f"Delivered to {delivered} user(s)")


def handle_pm(session, target, text):
    problem = check_chat_text(text)
    if problem:
        return problem
    text = text.strip()
    with clients_lock:
        match = next(((n, c) for n, c in clients.items() if n.lower() == target.lower()), None)
    if match is None:
        log_warning("PM from %s failed - user '%s' is not online", session.who, target[:20])
        return error("USER_NOT_FOUND", f"User '{target}' is not online")
    name, conn = match
    if conn is session.conn:
        return error("CANNOT_PM_SELF", "You cannot send a private message to yourself")
    if not conn.try_send_line(build_message("PM", session.username, text)):
        log_warning("PM from %s to %s could not be delivered", session.who, name)
        return error("DELIVERY_FAILED", f"Could not deliver the message to {name}")
    log_info("PM %s -> %s (%d chars)", session.who, name, len(text))
    return build_message("OK", f"Private message delivered to {name}")


def handle_run(session, requested):
    name = requested.strip().upper()
    log_info("RUN %r requested by %s", name[:30], session.who)
    try:
        output = run_command(name)
    except ValueError:
        log_warning("RUN %r rejected (not in allow-list) from %s", name[:30], session.who)
        return error("UNSUPPORTED_COMMAND", "Command is not supported")
    log_info("RUN %s executed for %s", name, session.who)
    return build_message("OK", output)


def process_request(session, command, args):
    if command not in COMMAND_ARGS:
        return error("UNKNOWN_COMMAND", f"Unknown command: {command or '(empty)'}"), False

    if command == "CHAT" and len(args) > 1:
        args = [DELIMITER.join(args)]
    elif command == "PM" and len(args) > 2:
        args = [args[0], DELIMITER.join(args[1:])]

    expected = COMMAND_ARGS[command]
    if len(args) != expected:
        return error("BAD_ARGUMENTS", f"{command} expects {expected} argument(s)"), False

    if command not in NO_LOGIN_NEEDED and session.username is None:
        return error("NOT_LOGGED_IN", "Please LOGIN first"), False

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
        if command == "FILE_OK":
            log_info("Download verified by client: %s %r (hashes match)", session.who, args[0][:50])
        else:
            log_warning("Download INTEGRITY ERROR reported by client: %s %r", session.who, args[0][:50])
        return build_message("OK", "ACK"), False

    if command == "RUN":
        return handle_run(session, args[0]), False

    if command == "CHAT":
        return handle_chat(session, args[0]), False

    if command == "PM":
        return handle_pm(session, args[0], args[1]), False

    if command == "HELP":
        return build_message("OK", ",".join(COMMAND_ARGS)), False

    if command == "LOGOUT":
        return build_message("OK", "Goodbye"), True

    return error("INTERNAL_ERROR", "Unhandled command"), False


def handle_client(sock, addr):
    conn = Connection(sock)
    session = Session(conn, addr)
    log_info("Client connected: %s:%s", addr[0], addr[1])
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
                reply, close_now = process_request(session, command, args)
            except Exception as e:
                log_error("Unexpected error while handling %r from %s: %s", command, session.who, e)
                reply, close_now = error("INTERNAL_ERROR", "Server error"), False

            if reply is not None:
                conn.send_line(reply)
            if close_now:
                break
    except OSError as e:
        log_warning("Connection error with %s - %s", session.who, e)
    finally:
        remove_client(session)


def remove_client(session):
    if session.username is not None:
        with clients_lock:
            if clients.get(session.username) is session.conn:
                del clients[session.username]
    session.conn.close()
    log_info("Client disconnected: %s", session.who)
    if session.username is not None:
        broadcast(build_message("INFO", f"{session.username} left"))


def main():
    setup_logger()
    ensure_folders()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind((HOST, PORT))
    except OSError as e:
        log_error("Cannot bind to %s:%s - %s", HOST, PORT, e)
        server.close()
        return
    server.listen()
    server.settimeout(1.0)

    log_info("Server started on %s:%s (files folder: %s)", HOST, PORT, SERVER_FILES_DIR)
    print(f"Server listening on port {PORT}")
    print(f"Clients on the network should connect to: {get_local_ip()}:{PORT}")

    try:
        while True:
            try:
                client_sock, addr = server.accept()
            except socket.timeout:
                continue
            threading.Thread(
                target=handle_client,
                args=(client_sock, addr),
                daemon=True,
            ).start()
    except KeyboardInterrupt:
        log_info("Server shutting down")
    finally:
        server.close()


if __name__ == "__main__":
    main()