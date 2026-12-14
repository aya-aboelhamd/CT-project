import hashlib
import re
from pathlib import Path

from config import SERVER_FILES_DIR, DOWNLOADS_DIR, HASH_CHUNK_SIZE

FILENAME_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")

WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"}
WINDOWS_RESERVED |= {f"COM{i}" for i in range(1, 10)}
WINDOWS_RESERVED |= {f"LPT{i}" for i in range(1, 10)}


def ensure_folders():
    Path(SERVER_FILES_DIR).mkdir(parents=True, exist_ok=True)
    Path(DOWNLOADS_DIR).mkdir(parents=True, exist_ok=True)


def is_valid_filename(name):
    if not isinstance(name, str) or not FILENAME_RE.fullmatch(name):
        return False
    if name.lower().endswith(".part"):
        return False
    if name.endswith("."):
        return False
    if name.split(".")[0].upper() in WINDOWS_RESERVED:
        return False
    return True


def is_valid_sha256(value):
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def safe_path(folder, name):
    if not is_valid_filename(name):
        raise ValueError("Invalid file name")
    base = Path(folder).resolve()
    target = (base / name).resolve()
    if target.parent != base:
        raise ValueError("Path is outside the allowed folder")
    return target


def sha256_of_file(path, chunk_size=HASH_CHUNK_SIZE):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_hash(path, expected_hash):
    actual = sha256_of_file(path)
    return actual == str(expected_hash).lower(), actual


def list_server_files(folder=None):
    folder = Path(folder) if folder is not None else Path(SERVER_FILES_DIR)
    if not folder.is_dir():
        return []
    files = []
    for item in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        if item.is_file() and is_valid_filename(item.name):
            files.append((item.name, item.stat().st_size))
    return files
