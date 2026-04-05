import socket
import threading
import time

from protocol import pack_message, receive_message
from analyzer import PacketAnalyzer, StatsEngine

HOST = '127.0.0.1'
PORT = 8000

# ── Thread-safe client registry ─────────────────────────────────────────────
_clients_lock = threading.Lock()
# Mapping: client_socket -> username
clients: dict = {}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def broadcast(message_data: bytes, exclude_socket=None):
    """Send a pre-packed bytes message to every connected client except
    the sender.  Thread-safe: takes a snapshot of the client list first."""
    with _clients_lock:
        targets = [s for s in clients if s is not exclude_socket]

    for sock in targets:
        try:
            sock.sendall(message_data)
        except OSError as e:
            print(f"[ERROR] Broadcast failed for a client: {e}")
            _remove_client(sock)


def _remove_client(client_socket: socket.socket):
    """Remove a client entry and close its socket safely (idempotent)."""
    with _clients_lock:
        username = clients.pop(client_socket, None)

    if username is None:
        return  # Already removed by another thread

    print(f"[INFO] {username} disconnected.")
    try:
        client_socket.close()
    except OSError:
        pass

    # Notify remaining peers
    leave_msg = pack_message("Server", f"{username} has left the chat.", "INFO")
    broadcast(leave_msg)


# ─────────────────────────────────────────────────────────────────────────────
# Per-client handler (runs in its own thread)
# ─────────────────────────────────────────────────────────────────────────────

def handle_client(client_socket: socket.socket, address: tuple):
    print(f"[INFO] New connection from {address}")

    # ── Handshake: expect a JOIN message ─────────────────────────────────────
    try:
        msg, size = receive_message(client_socket)
    except OSError as e:
        print(f"[WARNING] Could not read JOIN from {address}: {e}")
        client_socket.close()
        return

    if not msg or msg.get("type") != "JOIN":
        print(f"[WARNING] Bad handshake from {address}. Dropping connection.")
        client_socket.close()
        return

    username = msg.get("sender", "Unknown").strip() or "Unknown"
    is_enc   = msg.get("is_encrypted", False)

    # Log the JOIN packet (no spam check — it's the first message)
    PacketAnalyzer.log_packet("IN", "JOIN", username, size,
                              msg.get("send_time", 0), is_enc)

    # Register the client
    with _clients_lock:
        clients[client_socket] = username
    print(f"[INFO] '{username}' joined from {address}. Online: {len(clients)}")

    # Announce to everyone else
    broadcast(
        pack_message("Server", f"{username} has joined the chat! 👋", "INFO"),
        exclude_socket=client_socket,
    )

    # Private welcome
    try:
        client_socket.sendall(
            pack_message("Server", f"Welcome, {username}! Type /stats for analytics.", "INFO")
        )
    except OSError:
        _remove_client(client_socket)
        return

    # ── Main message loop ─────────────────────────────────────────────────────
    while True:
        try:
            msg, size = receive_message(client_socket)
        except OSError as e:
            print(f"[ERROR] recv error from {username} ({address}): {e}")
            break

        if msg is None:
            # Clean disconnect (recv returned 0 bytes)
            break

        is_enc = msg.get("is_encrypted", False)

        # BUG FIX: log (which calls StatsEngine.record) BEFORE is_spam check,
        # so is_spam compares the PREVIOUS timestamp, not the current one.
        PacketAnalyzer.log_packet("IN", msg.get("type", "TEXT"), username,
                                  size, msg.get("send_time", 0), is_enc)

        # ── [Phase 4] Intrusion Detection ────────────────────────────────────
        if StatsEngine.is_spam(username):
            print(f"  [IDS] ⚠  Spam/flood detected from '{username}'!")
            try:
                client_socket.sendall(
                    pack_message("Server",
                                 "⚠ Slow down — flood/spam detected!", "INFO")
                )
            except OSError:
                break

        # ── [Phase 4] Congestion Simulation ──────────────────────────────────
        if StatsEngine.message_count > 10:
            delay = min(0.5, (StatsEngine.message_count - 10) * 0.05)
            if delay > 0:
                print(f"  [CONGESTION] 🔴 High traffic — injecting {delay:.2f}s delay.")
                time.sleep(delay)

        # ── Relay to other clients ────────────────────────────────────────────
        if msg.get("type") == "TEXT":
            relay = pack_message(
                username, msg.get("content", ""), "TEXT", is_encrypted=is_enc
            )
            broadcast(relay, exclude_socket=client_socket)
            enc_label = "🔐 SECURE" if is_enc else "🔓 OPEN"
            print(f"[RELAY] {enc_label} | {username} → {len(clients)-1} peer(s)")

    _remove_client(client_socket)


# ─────────────────────────────────────────────────────────────────────────────
# Server entry point
# ─────────────────────────────────────────────────────────────────────────────

def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server.bind((HOST, PORT))
        server.listen(10)
        print(f"[START] 🌐 TCP Server on {HOST}:{PORT}")
        print("[START] Packet Analyzer + StatsEngine attached. Waiting for connections…\n")

        while True:
            try:
                client_socket, address = server.accept()
            except OSError:
                break  # server.close() was called (e.g. KeyboardInterrupt)

            t = threading.Thread(target=handle_client,
                                 args=(client_socket, address), daemon=True)
            t.start()

    except KeyboardInterrupt:
        print("\n[INFO] Shutting down server…")
    finally:
        server.close()
        print("[INFO] Server socket closed.")


if __name__ == "__main__":
    start_server()
