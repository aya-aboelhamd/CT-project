| ID | Module / Area | Test Case / Input | Expected | Actual | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| T1 | `config.py` | Load `HOST`, `SERVER_HOST`, `PORT`, `ENCODING`, `CHUNK_SIZE`, `SERVER_FILES_DIR`, `DOWNLOADS_DIR`, `LOG_FILE` | Valid types & portable `Path` objects under `BASE_DIR` | Valid types & portable `Path` objects under `BASE_DIR` | Pass |
| T2 | `commands.py` | `RUN\|TIME` | Current timestamp string returned | Tested via `commands.run_command("TIME")` -> timestamp string | Pass |
| T3 | `commands.py` | `RUN\|time` (lowercase) | Normalized to `TIME` and returns timestamp | Tested via `commands.run_command("time")` -> timestamp string | Pass |
| T4 | `commands.py` | `RUN\|` (empty command) | Raises `ValueError` (server maps to `ERROR`) | Raises `ValueError` | Pass |
| T5 | `commands.py` | `RUN\|rm -rf` (unsafe/unsupported) | Raises `ValueError`; no shell execution | Raises `ValueError` | Pass |
| T6 | `logger.py` | Log `startup`, `connect`, `login`, `upload/download`, `RUN`, `errors`, `disconnect` | Entries written to `server.log` and console with level & timestamp | Verified on console and `server.log` | Pass |
| T7 | Integration (`server.py` + `logger.py`) | Server runs with `logger.py` events | All server events logged through `logger.py` | Tested live with `client.py` (connect, login, RUN TIME, rejected RM -RF, disconnect, shutdown) -> all logged | Pass |
