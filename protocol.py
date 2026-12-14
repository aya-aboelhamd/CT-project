import threading

from config import ENCODING

DELIMITER = "|"
MAX_LINE = 1024
MAX_REPLY_LINE = 65536


class ProtocolError(Exception):
    pass


class ConnectionClosed(Exception):
    pass


class Connection:
    def __init__(self, sock):
        self.sock = sock
        self._buffer = b""
        self.send_lock = threading.RLock()

    def send_line(self, text):
        text = text.replace("\\r", " ").replace("\\n", " ")
        with self.send_lock:
            self.sock.sendall((text + "\\n").encode(ENCODING))

    def send_bytes(self, data):
        with self.send_lock:
            self.sock.sendall(data)

    def try_send_line(self, text, timeout=5):
        if not self.send_lock.acquire(timeout=timeout):
            return False
        try:
            self.send_line(text)
            return True
        except OSError:
            return False
        finally:
            self.send_lock.release()

    def recv_line(self, max_len=MAX_LINE):
        while True:
            newline_index = self._buffer.find(b"\\n")

            if newline_index != -1:
                if newline_index > max_len:
                    raise ProtocolError("LINE_TOO_LONG")

                line = self._buffer[:newline_index]
                self._buffer = self._buffer[newline_index + 1:]

                try:
                    return line.rstrip(b"\\r").decode(ENCODING)
                except UnicodeDecodeError as e:
                    raise ProtocolError("BAD_ENCODING") from e

            if len(self._buffer) > max_len:
                raise ProtocolError("LINE_TOO_LONG")

            data = self.sock.recv(4096)

            if not data:
                if self._buffer:
                    raise ProtocolError("INCOMPLETE_LINE")
                return None

            self._buffer += data

    def recv_exact(self, n):
        if not isinstance(n, int) or n < 0:
            raise ValueError("n must be a non-negative integer")

        out = bytearray()

        take = min(len(self._buffer), n)
        out += self._buffer[:take]
        self._buffer = self._buffer[take:]

        while len(out) < n:
            data = self.sock.recv(min(4096, n - len(out)))

            if not data:
                raise ConnectionClosed(
                    f"expected {n} bytes, got {len(out)}"
                )

            out += data

        return bytes(out)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def build_message(command, *args):
    return DELIMITER.join([command, *map(str, args)])


def parse_message(line):
    line = line.strip()

    if not line:
        return "", []

    parts = line.split(DELIMITER)
    return parts[0].upper(), parts[1:]
