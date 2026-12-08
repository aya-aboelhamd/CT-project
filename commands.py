import platform
import socket
from datetime import datetime

from file_utils import list_server_files


ALLOWED_COMMANDS = {"TIME", "HOSTNAME", "SERVER_INFO", "LIST_FILES"}


def run_command(command_name):
    """تنفيذ أمر مسموح به فقط على السيرفر وإرجاع نتيجته كنص."""
    cmd = (command_name or "").strip().upper()

    if cmd not in ALLOWED_COMMANDS:
        raise ValueError(f"Unsupported command: {cmd}")

    if cmd == "TIME":
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if cmd == "HOSTNAME":
        return socket.gethostname()

    if cmd == "SERVER_INFO":
        return f"OS={platform.system()} {platform.release()} | Python={platform.python_version()}"

    if cmd == "LIST_FILES":
        files = list_server_files()
        if not files:
            return "No files in server_files"
        return ", ".join(f"{name} ({size}B)" for name, size in files)

    raise ValueError(f"Unsupported command: {cmd}")