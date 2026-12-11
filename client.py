
import os
import queue
import socket
import sys
import threading

import config
from file_transfer import receive_file, send_file
from file_utils import format_size, safe_filename, sha256_file
from protocol import (SocketReader, build, parse_message, send_line,
                      unescape_text)

PUSH_COMMANDS = {"INFO", "CHAT", "PM"}
REPLY_TIMEOUT = 15          # seconds to wait for a normal reply
TRANSFER_TIMEOUT = 300      # seconds to wait for a file operation

HELP_TEXT = """
Commands:
  users                  list online users
  files                  list files on the server
  upload <file>          upload a local file (SHA-256 verified)
  download <file>        download a server file into downloads/ (SHA-256 verified)
  run <cmd>              run an approved server command: TIME, HOSTNAME,
                         SERVER_INFO, LIST_FILES
  msg <text>             public chat message
  pm <user> <text>       private message
  help                   show this list
  logout                 disconnect
"""



def connect_to_server(host, port):
    """Connect with clear error messages. Returns a socket or None."""
    while True:
        print(f"Connecting to {host}:{port} ...")
        try:
            sock = socket.create_connection((host, port), timeout=config.CONNECT_TIMEOUT)
            sock.settimeout(None)            # blocking mode after connecting
            print("Connected to server.\n")
            return sock
        except ConnectionRefusedError:
            print("[ERROR] Connection refused: the PC answered but nothing listens on"
                  f" port {port}.\n  - Is server.py running?"
                  "\n  - Is the port the same in server and client?"
                  "\n  - Is a firewall blocking the port?")
        except socket.timeout:
            print(f"[ERROR] No answer from {host} within {config.CONNECT_TIMEOUT}s.\n"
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
            send_line(self.sock, build(*parts))

    def request(self, *parts, timeout=REPLY_TIMEOUT):
        """Send a request and wait for its reply: (COMMAND, [args])."""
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
                if command in PUSH_COMMANDS:
                    self._show_push(command, args)
                elif command == "FILE":
                    self._receive_download(args)
                else:
                    self.replies.put((command, args))
        except OSError:
            pass
        finally:
            self.running = False
            if not self.closing:
                print("\n[!] Connection to the server was lost.")
            self.replies.put(("CLOSED", []))

    def _show_push(self, command, args):
        if command == "INFO":
            text = f"* {args[0]}"
        elif command == "CHAT":
            text = f"[{args[0]}] {args[1]}"
        else:
            text = f"[private from {args[0]}] {args[1]}"
        print(f"\n{text}\n> ", end="", flush=True)

    def _receive_download(self, args):
        """Handle  FILE|name|size|sha256  followed by `size` raw bytes."""
        if len(args) != 3 or not args[1].isdigit():
            self.replies.put(("ERROR", ["Bad file metadata from server"]))
            return
        name = os.path.basename(args[0]) or "download.bin"
        size, expected = int(args[1]), args[2].lower()
        os.makedirs(config.DOWNLOADS_DIR, exist_ok=True)
        dest = os.path.join(config.DOWNLOADS_DIR, name)
        tmp = dest + ".part"
        try:
            receive_file(self.reader, tmp, size, config.CHUNK_SIZE)
            actual = sha256_file(tmp)                 # hash the SAVED file
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        ok = actual == expected
        if ok:
            os.replace(tmp, dest)
            self.send("FILE_OK", name)
        else:
            os.remove(tmp)                            # never keep a bad file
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
                print(f"[OK] {args[0]}")
                return True
            if cmd == "ERROR":
                print(f"[LOGIN FAILED] {args[0]} - try another name.")
                continue                              # ask again
            print(f"[ERROR] No valid reply from server ({cmd}).")
            return False

    def cmd_users(self):
        cmd, args = self.request("USERS")
        if cmd == "USERS":
            names = [n for n in args[0].split(",") if n]
            print(f"Online users ({len(names)}): " + ", ".join(names))
        else:
            self.show_problem(cmd, args)

    def cmd_files(self):
        cmd, args = self.request("LIST_FILES")
        if cmd != "FILES":
            return self.show_problem(cmd, args)
        items = [i for i in args[0].split(",") if i]
        if not items:
            return print("The server has no files.")
        print(f"{'File':<35}{'Size':>12}")
        for item in items:
            name, _, size = item.rpartition(":")
            print(f"{name:<35}{format_size(int(size)):>12}")

    def cmd_run(self, name):
        if not name:
            return print("Usage: run <TIME|HOSTNAME|SERVER_INFO|LIST_FILES>")
        cmd, args = self.request("RUN", name.strip())
        if cmd == "RESULT":
            print(f"--- {args[0]} ---\n{unescape_text(args[1])}\n---")
        else:
            self.show_problem(cmd, args)

    def cmd_upload(self, path):
        path = path.strip().strip("\"'")
        if not path:
            return print("Usage: upload <file>")
        if not os.path.isfile(path):
            return print(f"[ERROR] Local file not found: {path}")
        name = os.path.basename(path)
        try:
            safe_filename(name)
        except ValueError as e:
            return print(f"[ERROR] Cannot upload this name: {e}")
        size = os.path.getsize(path)
        digest = sha256_file(path)
        print(f"Local SHA-256 (before upload): {digest}")
        cmd, args = self.request("UPLOAD", name, size, digest)
        if not (cmd == "OK" and args and args[0] == "READY"):
            return self.show_problem(cmd, args)
        print(f"Uploading {name} ({format_size(size)}) ...")
        with self.send_lock:
            send_file(self.sock, path, config.CHUNK_SIZE)
        cmd, args = self.wait_reply(TRANSFER_TIMEOUT)
        if cmd == "FILE_OK":
            print(f"Server SHA-256 (after upload): {args[1]}")
            print(f"[OK] Hashes match - upload of '{name}' verified.")
        elif cmd == "FILE_ERROR":
            print(f"Server SHA-256 (after upload): {args[1]}")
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

    def cmd_msg(self, text):
        if not text:
            return print("Usage: msg <text>")
        cmd, args = self.request("MSG", text)
        if cmd != "OK":
            self.show_problem(cmd, args)

    def cmd_pm(self, rest):
        parts = rest.split(None, 1)
        if len(parts) < 2:
            return print("Usage: pm <user> <text>")
        cmd, args = self.request("PRIVATE", parts[0], parts[1])
        if cmd == "OK":
            print("[OK] Private message sent.")
        else:
            self.show_problem(cmd, args)

    def show_problem(self, cmd, args):
        if cmd == "ERROR":
            print(f"[SERVER ERROR] {args[0] if args else ''}")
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
                    "run": self.cmd_run, "msg": self.cmd_msg, "pm": self.cmd_pm,
                    "help": lambda a: print(HELP_TEXT)}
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
    host = sys.argv[1] if len(sys.argv) > 1 else config.SERVER_HOST
    port = int(sys.argv[2]) if len(sys.argv) > 2 else config.PORT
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
