# Communication Technology — TCP Client/Server Project

## 1. Project Overview

This project is a Python-based TCP client/server application that allows multiple clients to connect to one server over a local network (LAN) or on the same computer.

The server handles multiple clients simultaneously using multithreading. Each client logs in with a unique username and can use the following features:

- View currently connected users.
- List files available on the server.
- Upload files to the server.
- Download files from the server.
- Verify file integrity using SHA-256.
- Execute a limited set of predefined server commands.
- Send public messages to all connected clients.
- Send private messages to a specific client.

Downloaded files are saved in separate folders based on the client's username.

## 2. Requirements

- Python 3.9 or newer.
- No additional Python packages are required. The application uses Python's standard library.
- For testing on multiple devices, connect them to the same Wi-Fi network or LAN.
- The server must allow incoming TCP connections on the configured port (default: `5000`).

## 3. Project Structure

| File / Folder | Description |
|---|---|
| `server.py` | Starts the server, accepts client connections, and handles requests using separate threads. |
| `client.py` | Connects to the server, handles login, commands, chat, and file transfers. |
| `protocol.py` | Handles the TCP message format and communication between the client and server. |
| `file_transfer.py` | Handles file uploads, downloads, chunked transfers, and integrity checks. |
| `file_utils.py` | Handles filename validation, path checking, SHA-256 calculation, and file listing. |
| `commands.py` | Contains the predefined server commands. |
| `config.py` | Stores server settings, port numbers, folder paths, and transfer settings. |
| `logger.py` | Configures server logging. |
| `server_files/` | Shared folder where uploaded files are stored. |
| `downloads/` | Local folder for downloaded files, organized by username. |
| `tests/` | Contains the automated unit tests. |

## 4. Running the Server

On the computer that will act as the server:

1. Extract the project folder.
2. Open Command Prompt or PowerShell.
3. Navigate to the folder containing `server.py`.
4. Start the server:

```bash
python server.py
```

The server listens on the configured port (default: `5000`) and should bind to `0.0.0.0` to accept connections from other devices on the local network.

### Finding the Server IP Address

On Windows, open Command Prompt and run:

```bat
ipconfig
```

Find the active Wi-Fi or Ethernet adapter and copy its IPv4 Address.

For example:

```text
192.168.1.25
```

Use the actual IP address shown on your computer. Do not use `127.0.0.1` or `0.0.0.0` when connecting from another device.

## 5. Connecting Clients

### Client on the Same Computer

Open another terminal in the project folder and run:

```bash
python client.py 127.0.0.1 5000
```

### Client on Another Computer

Make sure the other computer is connected to the same network. Then run:

```bash
python client.py SERVER_LAN_IP 5000
```

Example:

```bash
python client.py 192.168.1.25 5000
```

Replace the example IP with the actual server IP address.

Each client must use a different username. If a username is already being used by another connected client, the server rejects the new login.

**Note:** `127.0.0.1` refers to the computer running the client, not the server. When connecting from another device, always use the server's LAN IP address.

## 6. Windows Firewall Configuration

If clients on other devices cannot connect, check the Windows Firewall settings on the server computer.

1. Open Windows Defender Firewall with Advanced Security.
2. Select **Inbound Rules**.
3. Create a **New Rule**.
4. Select **Port**.
5. Choose **TCP** and enter port `5000` (or the configured project port).
6. Select **Allow the connection**.
7. Apply the rule to the **Private** profile when using a trusted local network.
8. Give the rule a name, such as `CT TCP Server 5000`.

There is no need to disable the firewall or configure router port forwarding for a same-network test.

Make sure both devices are connected to the same network. Some guest Wi-Fi networks use client isolation, which prevents connected devices from communicating with each other.

## 7. Client Commands

After logging in successfully, the client can use the following commands:

| Command | Description |
|---|---|
| `users` | Shows the currently connected users. |
| `files` | Lists files available in the server's `server_files/` folder. |
| `upload` | Opens a file selection window, if available. |
| `upload <path>` | Uploads a file from the client's computer. |
| `download <filename>` | Downloads a file from the server. |
| `run TIME` | Gets the current server time. |
| `run HOSTNAME` | Gets the server computer's hostname. |
| `run SERVER_INFO` | Gets server operating system and Python version information, if supported. |
| `run LIST_FILES` | Lists server files through the approved command handler. |
| `chat <message>` | Sends a public message to other connected clients. |
| `pm <username> <message>` | Sends a private message to a specific user. |
| `help` | Displays available client commands. |
| `logout` | Disconnects the client from the server. |

For file paths containing spaces, use quotation marks:

```text
upload "C:\Users\Student\Desktop\my file.txt"
```

The server only accepts predefined commands. It does not allow unrestricted remote command execution.

### Public and Private Chat

The application supports two types of messages:

- **Public Chat:** Using `chat <message>`, the message is sent to the other connected clients.
- **Private Chat:** Using `pm <username> <message>`, the message is sent only to the selected online user.

The sender receives a confirmation or an error if the message cannot be delivered.

## 8. Separate Download Folders

Each client saves downloaded files in a folder named after its username.

For example:

```text
downloads/
├── menna/
│   ├── sample.txt
│   └── test.txt
└── aya/
    └── sample.txt
```

This means:

- Files downloaded by `menna` are saved in `downloads/menna/`.
- Files downloaded by `aya` are saved in `downloads/aya/`.
- Both users can download files with the same filename without overwriting each other's local copies.
- The folders are created automatically when needed.

**Important:** These folders are created on the client device. The server still uses one shared `server_files/` folder for uploaded files. Separate download folders do not mean that server-side files are private to each username.

## 9. File Transfer and SHA-256 Verification

SHA-256 is used to check that files are received correctly during uploads and downloads.

### Upload Process

1. The client calculates the file's SHA-256 hash.
2. It sends the filename, file size, and expected hash to the server.
3. The server checks the request and responds when it is ready.
4. The client sends the file data in chunks.
5. The server receives the file and calculates its SHA-256 hash.
6. The server compares the calculated hash with the hash sent by the client.

If both hashes match, the upload is completed successfully. Otherwise, the transfer is rejected.

### Download Process

1. The client requests a file by its name.
2. The server calculates the file size and SHA-256 hash.
3. The server sends the file information and then transfers the file in chunks.
4. The client temporarily saves the received data in a `.part` file.
5. The client calculates the received file's SHA-256 hash and compares it with the server's hash.
6. If the hashes match, the file is saved in the client's username-specific download folder. Otherwise, the temporary file is removed and an error is reported.

## 10. Running the Client on Android (Optional)

The client can also run on an Android phone using Termux. In this setup, the computer continues to run the server, while the phone connects as a client.

### Setup

1. Install Termux from a trusted distribution source.
2. Open Termux and install Python:

```bash
pkg update
pkg install python
```

3. Allow access to shared phone storage:

```bash
termux-setup-storage
```

4. Copy `client.py` to a folder on the phone, for example:

```text
Download/CTClient/
```

The client script uses Python's standard library, so it can run independently if its required settings are available. If the client depends on a local `config.py`, copy that file as well.

5. Navigate to the client folder:

```bash
cd /storage/emulated/0/Download/CTClient
```

6. Connect to the server using its LAN IP:

```bash
python client.py SERVER_LAN_IP 5000
```

Example:

```bash
python client.py 192.168.1.25 5000
```

7. Enter a username that is not already in use.

### Uploading Files from Android

To upload a file from the phone's Downloads folder, use its full path:

```text
upload /storage/emulated/0/Download/sample.txt
```

The graphical file selection window may not be available on Android, so using the full file path is the recommended method.

Downloaded files are saved in the client's configured `downloads/<username>/` directory.

**Note:** The phone and server computer must be connected to the same Wi-Fi/LAN. The server firewall must also allow incoming connections on the configured port. Use the server's LAN IP instead of `127.0.0.1`.

## 11. Demonstration Checklist

The following steps can be used to demonstrate the project features:

1. Start the server and show its IP address and port.
2. Connect at least three clients simultaneously.
3. Log in using three different usernames.
4. Try logging in with a duplicate username and show that it is rejected.
5. Use `users` to display connected clients.
6. Use `files` to display available server files.
7. Upload a file and show the SHA-256 verification result.
8. Download a file and show the hash verification result.
9. Download files using different usernames and show their separate local folders.
10. Send a public message using `chat <message>`.
11. Send a private message using `pm <username> <message>`.
12. Execute an approved command such as `run TIME`.
13. Try an unsupported command and request a file that does not exist.
14. Open the server log and show the recorded events.

## 12. Running Tests

To run the available automated tests, execute the following command from the project folder:

```bash
python -m unittest discover -s tests -v
```

The automated suite includes configuration, approved-command, logging, and TCP protocol-framing tests (including newline delimiters, fragmented messages, buffered file bytes, oversized lines, and clean disconnects). Run the live server/client demo separately to verify multi-client behavior, chat, file transfers, SHA-256 verification, and LAN connections.

## 13. Scope and Limitations

This project was developed for educational purposes as part of the Communication Technology course.

It demonstrates:

- TCP socket communication.
- Client/server architecture.
- Multithreading for handling multiple clients.
- Application-level communication protocols.
- Public and private messaging.
- File uploads and downloads using chunks.
- SHA-256 file integrity verification.
- Input validation and error handling.
- Server-side logging.

The application is not designed to be used as an internet-facing production service. It does not implement TLS encryption or password-based authentication. Testing should be performed on a trusted local network.