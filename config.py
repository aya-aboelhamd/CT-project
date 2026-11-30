from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

HOST = "0.0.0.0"
SERVER_HOST = "127.0.0.1"
PORT = 5000

ENCODING = "utf-8"

CHUNK_SIZE = 4096
HASH_CHUNK_SIZE = 4096

SERVER_FILES_DIR = BASE_DIR / "server_files"
DOWNLOADS_DIR = BASE_DIR / "downloads"

TRANSFER_TIMEOUT = 30
MAX_UPLOAD_SIZE = 100 * 1024 * 1024

LOG_FILE = BASE_DIR / "server.log"