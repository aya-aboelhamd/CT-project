import socket
from config import SERVER_HOST, PORT
from protocol import Connection, ProtocolError, ConnectionClosed, build_message, parse_message


class ClientSession:
    """تحتفظ بحالة العميل الحالية: هل هو متصل، واسم المستخدم بعد نجاح الـ Login."""

    def __init__(self, host=SERVER_HOST, port=PORT):
        self.host = host
        self.port = port
        self.conn = None
        self.username = None

    def connect(self):
        """إنشاء TCP socket والاتصال بالسيرفر."""
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw_sock.connect((self.host, self.port))
        self.conn = Connection(raw_sock)

    def send_command(self, command, *args):
        """إرسال أمر منسق مثل LOGIN|reem واستقبال سطر الرد من السيرفر."""
        if self.conn is None:
            raise RuntimeError("Not connected to server")

        message = build_message(command, *args)
        self.conn.send_line(message)

        reply_line = self.conn.recv_line()
        if reply_line is None:
            raise ConnectionClosed("Server closed the connection")

        return parse_message(reply_line)

    def login(self, username):
        """تنفيذ تسجيل الدخول والتحقق من رد السيرفر."""
        if self.username is not None:
            print(f"[!] Already logged in as '{self.username}'.")
            return True

        username = username.strip()
        if not username:
            print("[!] Username cannot be empty.")
            return False

        cmd, args = self.send_command("LOGIN", username)

        if cmd == "OK":
            self.username = username
            print(f"[+] {args[0] if args else 'Logged in successfully.'}")
            return True

        err_code = args[0] if len(args) > 0 else "ERROR"
        err_msg = args[1] if len(args) > 1 else "Login failed."
        print(f"[!] Login failed ({err_code}): {err_msg}")
        return False

    def close(self):
        """إغلاق الاتصال بأمان."""
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        self.username = None


def prompt_login(client):
    """حلقة تسجيل دخول: تطلب اسم مستخدم لحد ما ينجح أو المستخدم يكتب quit."""
    while client.username is None:
        name = input("Enter username to login (or 'quit' to exit): ").strip()
        if name.lower() == "quit":
            return False
        client.login(name)
    return True


def main():
    client = ClientSession()
    try:
        print(f"Connecting to {client.host}:{client.port}...")
        client.connect()
        print("[+] Connected to server.")

        if not prompt_login(client):
            print("Exiting before login.")
            return

        print(f"Logged in as '{client.username}'. Available here: LOGIN|<name>, USERS, HELP, LOGOUT")
        while True:
            user_input = input(f"[{client.username or 'guest'}]> ").strip()
            if not user_input:
                continue

            parts = user_input.split("|")
            cmd = parts[0].strip().upper()
            args = [p.strip() for p in parts[1:]]

            if cmd == "LOGIN":
                if len(args) != 1:
                    print("[!] Usage: LOGIN|<username>")
                    continue
                client.login(args[0])
                continue

            if cmd not in ("HELP", "LOGOUT") and client.username is None:
                print("[!] Please login first using: LOGIN|<username>")
                continue

            reply_cmd, reply_args = client.send_command(cmd, *args)

            if reply_cmd == "USERS":
                users_list = reply_args[0] if reply_args and reply_args[0] else "(none)"
                print(f"Online users: {users_list}")
            elif reply_cmd == "OK":
                print(f"[OK] {' | '.join(reply_args)}")
            elif reply_cmd == "ERROR":
                code = reply_args[0] if len(reply_args) > 0 else "ERROR"
                msg = reply_args[1] if len(reply_args) > 1 else ""
                print(f"[ERROR - {code}] {msg}")
            else:
                print(f"Server -> {reply_cmd}: {' | '.join(reply_args)}")

            if cmd == "LOGOUT":
                client.username = None
                break

    except ConnectionRefusedError:
        print("[!] Could not connect to server. Make sure server.py is running.")
    except (ProtocolError, ConnectionClosed, OSError) as e:
        print(f"[!] Network/Protocol error: {e}")
    finally:
        client.close()
        print("Disconnected.")

if __name__ == "__main__":
    main()