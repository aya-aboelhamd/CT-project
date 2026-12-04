import os
import uuid
from pathlib import Path

from config import CHUNK_SIZE
from protocol import ConnectionClosed
from file_utils import verify_hash


class TransferError(Exception):
    pass


class FinalizeError(TransferError):
    pass


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


def send_file(conn, path):
    sent = 0

    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(CHUNK_SIZE)

                if not chunk:
                    break

                conn.send_bytes(chunk)
                sent += len(chunk)

    except OSError as e:
        raise TransferError(
            f"send failed after {sent} bytes: {e}"
        ) from e

    return sent


def recv_file(conn, dest_path, size):
    if not isinstance(size, int) or size < 0:
        raise ValueError("size must be a non-negative integer")

    remaining = size
    finished = False

    try:
        with open(dest_path, "wb") as f:
            while remaining > 0:
                chunk = conn.recv_exact(
                    min(CHUNK_SIZE, remaining)
                )

                written = f.write(chunk)

                if written != len(chunk):
                    raise OSError("Incomplete file write")

                remaining -= len(chunk)

        finished = True

    except (ConnectionClosed, OSError) as e:
        raise TransferError(
            f"receive failed, got {size - remaining} "
            f"of {size} bytes: {e}"
        ) from e

    finally:
        if not finished:
            _remove_quietly(dest_path)


def receive_verified(conn, final_path, size, expected_hash):
    final = Path(final_path)

    part = final.with_name(
        f"{final.name}.{uuid.uuid4().hex}.part"
    )

    recv_file(conn, part, size)

    try:
        match, actual = verify_hash(part, expected_hash)

        if match:
            os.replace(part, final)

        return match, actual

    except OSError as e:
        raise FinalizeError(
            f"could not finalize file: {e}"
        ) from e

    finally:
        if part.exists():
            _remove_quietly(part)