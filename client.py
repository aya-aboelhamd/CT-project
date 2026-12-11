
import hashlib
import os
import queue
import socket
import sys
import threading

try:
    import config
except ImportError:                      # works even without config.py
    config = None


def cfg(*names, default=None):
    for n in names:
        if config is not None and hasattr(config, n):
            return getattr(config, n)
    return default


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_HOST = os.environ.get("CT_SERVER_HOST") or cfg("SERVER_HOST", "CLIENT_HOST", default="127.0.0.1")
PORT = int(cfg("PORT", default=5000))
DOWNLOADS_DIR = str(cfg("DOWNLOADS_DIR", default=os.path.join(BASE_DIR, "downloads")))
ENCODING = cfg("ENCODING", default="utf-8")
CHUNK_SIZE = max(int(cfg("CHUNK_SIZE", "BUFFER_SIZE", default=65536)), 4096)
CONNECT_TIMEOUT = 5
REPLY_TIMEOUT = 15          # seconds to wait for a normal reply
TRANSFER_TIMEOUT = 300      # seconds to wait for a file operation
MAX_LINE = 64 * 1024

HELP_TEXT = """
Commands:
  users                  list online users
  files                  list files on the server
  upload <file>          upload a local file (SHA-256 verified)
  download <file>        download a server file into downloads/ (SHA-256 verified)
  run <cmd>              run an approved server command (e.g. TIME, HOSTNAME,
                         SERVER_INFO, LIST_FILES)
  help                   show this list
  logout                 disconnect
"""


# ------------------------------------------------------------------ helpers
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def format_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


# how many arguments to keep for a reply (the LAST one may contain '|')
SPLIT_LIMIT = {"OK": 1, "ERROR": 2, "RESULT": 2, "INFO": 1, "CHAT": 2, "PM": 2,
               "FILES": 1, "USERS": 1, "HELP": 1, "FILE_ERROR": 3}


def parse_message(line):
    command, sep, rest = line.strip().partition("|")
    command = command.strip().upper()
    if not sep:
        return command, []
    limit = SPLIT_LIMIT.get(command)
    return command, (rest.split("|", limit - 1) if limit else rest.split("|"))


def unescape_text(text):
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            out.append("\n" if text[i + 1] == "n" else text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def error_text(args):
    """ERROR|CODE|text  ->  'text (CODE)'"""
    if len(args) >= 2:
        return f"{args[1]} ({args[0]})"
    return args[0] if args else "unknown error"


class SocketReader:
    """Reads text lines AND raw file bytes from one TCP stream (buffered)."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = bytearray()

    def read_line(self):
        while True:
            idx = self.buf.find(b"\n")
            if idx != -1:
                line = bytes(self.buf[:idx])
                del self.buf[:idx + 1]
                return line.decode(ENCODING, errors="replace").rstrip("\r")
            if len(self.buf) > MAX_LINE:
                raise ConnectionError("message too long")
            data = self.sock.recv(CHUNK_SIZE)
            if not data:
                return None
            self.buf += data

    def read_bytes_to(self, fileobj, size):
        remaining = size
        while remaining > 0:
            if self.buf:
                take = min(len(self.buf), remaining)
                fileobj.write(self.buf[:take])
                del self.buf[:take]
                remaining -= take
            else:
                data = self.sock.recv(min(CHUNK_SIZE, remaining))
                if not data:
                    raise ConnectionError("connection closed during file transfer")
                fileobj.write(data)
                remaining -= len(data)


# ------------------------------------------------------------------ connection
def connect_to_server(host, port):
    """Connect with clear error messages. Returns a socket or None."""
    if host in ("0.0.0.0", ""):
        print("[WARNING] SERVER_HOST is 0.0.0.0 (a bind address). Using 127.0.0.1;"
              " put the server's real IP in config.py for other devices.")
        host = "127.0.0.1"
    while True:
        print(f"Connecting to {host}:{port} ...")
        try:
            sock = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT)
            sock.settimeout(None)
            print("Connected to server.\n")
            return sock
        except ConnectionRefusedError:
            print("[ERROR] Connection refused: the PC answered but nothing listens on"
                  f" port {port}.\n  - Is server.py running?"
                  "\n  - Is the port the same in server and client?"
                  "\n  - Is a firewall blocking the port?")
        except socket.timeout:
            print(f"[ERROR] No answer from {host} within {CONNECT_TIMEOUT}s.\n"
                  "  - Is the IP address correct? (run `ipconfig` on the server PC)"
                  "\n  - Are both devices on the same network? (try `ping`)"
                  "\n  - Is the firewall blocking the port?")
        except socket.gaierror:
            print(f"[ERROR] '{host}' is not a valid IP address or host name.")
        except OSError as e:
            print(f"[ERROR] Could not connect: {e}")
        try:
            if input("Try again? (y/n): ").strip().lower() != "y":
                return None
        except (EOFError, KeyboardInterrupt):
            return None


class Client:
    def __init__(self, sock):
        self.sock = sock
        self.reader = SocketReader(sock)
        self.send_lock = threading.Lock()
        self.replies = queue.Queue()
        self.username = None
        self.running = True
        self.closing = False
        threading.Thread(target=self._receiver, daemon=True).start()

    # -------------------------------------------------------------- low level
    def send(self, *parts):
        with self.send_lock:
            self.sock.sendall((("|".join(str(p) for p in parts)) + "\n").encode(ENCODING))

    def request(self, *parts, timeout=REPLY_TIMEOUT):
        if not self.running:
            return ("CLOSED", [])
        while not self.replies.empty():          # forget stale replies
            self.replies.get_nowait()
        self.send(*parts)
        return self.wait_reply(timeout)

    def wait_reply(self, timeout=REPLY_TIMEOUT):
        try:
            return self.replies.get(timeout=timeout)
        except queue.Empty:
            return ("TIMEOUT", [])

    # -------------------------------------------------------- receiver thread
    def _receiver(self):
        try:
            while True:
                line = self.reader.read_line()
                if line is None:
                    break
                command, args = parse_message(line)
                if command in ("INFO", "CHAT", "PM"):        # optional push messages
                    print(f"\n* {' '.join(args)}\n> ", end="", flush=True)
                elif command == "FILE":
                    self._receive_download(args)
                elif command == "OK" and args == ["ACK"]:
                    continue         # server's acknowledgement of FILE_OK/FILE_ERROR
                else:
                    self.replies.put((command, args))
        except OSError:
            pass
        finally:
            self.running = False
            if not self.closing:
                print("\n[!] Connection to the server was lost.")
            self.replies.put(("CLOSED", []))

    def _receive_download(self, args):
        """Handle  FILE|name|size|sha256  followed by `size` raw bytes."""
        if len(args) != 3 or not args[1].isdigit():
            self.replies.put(("ERROR", ["BAD_METADATA", "Bad file metadata from server"]))
            return
        name = os.path.basename(args[0]) or "download.bin"
        if name in (".", ".."):
            name = "download.bin"
        size, expected = int(args[1]), args[2].lower()
        os.makedirs(DOWNLOADS_DIR, exist_ok=True)
        dest = os.path.join(DOWNLOADS_DIR, name)
        tmp = dest + ".part"
        try:
            with open(tmp, "wb") as f:
                self.reader.read_bytes_to(f, size)           # chunked
            actual = sha256_file(tmp)                        # hash the SAVED file
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        ok = actual == expected
        if ok:
            os.replace(tmp, dest)
            self.send("FILE_OK", name)
        else:
            os.remove(tmp)                                   # never keep a bad file
            self.send("FILE_ERROR", name)
        self.replies.put(("DOWNLOAD_RESULT", [name, ok, size, expected, actual, dest]))

    # --------------------------------------------------------------- commands
    def login(self):
        while True:
            name = input("Username: ").strip()
            if not name or "|" in name:
                print("Please enter a name (without the | character).")
                continue
            cmd, args = self.request("LOGIN", name)
            if cmd == "OK":
                self.username = name
                print(f"[OK] {args[0] if args else 'Logged in'}")
                return True
            if cmd == "ERROR":
                print(f"[LOGIN FAILED] {error_text(args)} - try another name.")
                continue
            print(f"[ERROR] No valid reply from server ({cmd}).")
            return False

    def cmd_users(self):
        cmd, args = self.request("USERS")
        if cmd == "USERS":
            names = [n for n in (args[0] if args else "").split(",") if n]
            print(f"Online users ({len(names)}): " + ", ".join(names))
        else:
            self.show_problem(cmd, args)

    def cmd_files(self):
        cmd, args = self.request("LIST_FILES")
        if cmd != "FILES":
            return self.show_problem(cmd, args)
        items = [i for i in (args[0] if args else "").split(",") if i]
        if not items:
            return print("The server has no files.")
        print(f"{'File':<35}{'Size':>12}")
        for item in items:
            name, _, size = item.rpartition(":")
            print(f"{name:<35}{format_size(int(size)) if size.isdigit() else size:>12}")

    def cmd_run(self, name):
        if not name:
            return print("Usage: run <command>   (e.g. run TIME)")
        cmd, args = self.request("RUN", name.strip())
        if cmd in ("OK", "RESULT") and args:
            title = args[0] if cmd == "RESULT" and len(args) > 1 else name.strip().upper()
            print(f"--- output of {title} ---\n{unescape_text(args[-1])}\n---")
        else:
            self.show_problem(cmd, args)

    def cmd_upload(self, path):
        path = path.strip().strip("\"'")
        if not path:
            return print("Usage: upload <file>")
        if not os.path.isfile(path):
            return print(f"[ERROR] Local file not found: {path}")
        name = os.path.basename(path)
        if "|" in name:
            return print("[ERROR] File names may not contain the | character.")
        size = os.path.getsize(path)
        digest = sha256_file(path)
        print(f"Local SHA-256 (before upload): {digest}")
        cmd, args = self.request("UPLOAD", name, size, digest)
        if not (cmd == "OK" and args and args[0] == "READY"):
            return self.show_problem(cmd, args)
        print(f"Uploading {name} ({format_size(size)}) ...")
        with self.send_lock:
            with open(path, "rb") as f:
                while True:
                    chunk = f.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    self.sock.sendall(chunk)
        cmd, args = self.wait_reply(TRANSFER_TIMEOUT)
        if cmd == "FILE_OK":
            print(f"Server SHA-256 (after upload): {args[-1]}")
            print(f"[OK] Hashes match - upload of '{name}' verified.")
        elif cmd == "FILE_ERROR":
            print(f"Server SHA-256 (after upload): {args[-1]}")
            print(f"[INTEGRITY ERROR] Hashes differ - '{name}' was NOT stored.")
        else:
            self.show_problem(cmd, args)

    def cmd_download(self, name):
        name = name.strip().strip("\"'")
        if not name:
            return print("Usage: download <file>")
        print(f"Requesting {name} ...")
        cmd, args = self.request("DOWNLOAD", name, timeout=TRANSFER_TIMEOUT)
        if cmd == "DOWNLOAD_RESULT":
            fname, ok, size, expected, actual, dest = args
            print(f"Expected SHA-256 (from server): {expected}")
            print(f"Computed SHA-256 (saved file) : {actual}")
            if ok:
                print(f"[OK] Hashes match - saved {format_size(size)} to {dest}")
            else:
                print(f"[INTEGRITY ERROR] Hashes differ - '{fname}' was discarded.")
        else:
            self.show_problem(cmd, args)

    def show_problem(self, cmd, args):
        if cmd == "ERROR":
            print(f"[SERVER ERROR] {error_text(args)}")
        elif cmd == "TIMEOUT":
            print("[ERROR] The server did not answer in time.")
        elif cmd == "CLOSED":
            print("[ERROR] The connection is closed.")
        else:
            print(f"[ERROR] Unexpected reply: {cmd} {args}")

    def logout(self):
        self.closing = True
        try:
            if self.running:
                self.send("LOGOUT")
                self.wait_reply(2)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        print("Disconnected. Bye!")

    # -------------------------------------------------------------- main loop
    def run(self):
        print(HELP_TEXT)
        handlers = {"users": lambda a: self.cmd_users(),
                    "files": lambda a: self.cmd_files(),
                    "upload": self.cmd_upload, "download": self.cmd_download,
                    "run": self.cmd_run, "help": lambda a: print(HELP_TEXT)}
        while self.running:
            try:
                line = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line:
                continue
            word, _, rest = line.partition(" ")
            word = word.lower()
            if word in ("logout", "exit", "quit"):
                break
            handler = handlers.get(word)
            if handler is None:
                print(f"Unknown command '{word}'. Type 'help'.")
                continue
            try:
                handler(rest.strip())
            except OSError as e:
                print(f"[ERROR] Connection problem: {e}")
                break
        self.logout()


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else SERVER_HOST
    try:
        port = int(sys.argv[2]) if len(sys.argv) > 2 else PORT
    except ValueError:
        return print("Port must be a number.")
    sock = connect_to_server(host, port)
    if sock is None:
        return
    client = Client(sock)
    if client.login():
        client.run()
    else:
        client.logout()


if __name__ == "__main__":
    main()
