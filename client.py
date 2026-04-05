import socket
import threading
import sys
import random
import time

from protocol import pack_message, receive_message
from analyzer import PacketAnalyzer, StatsEngine
import security

HOST = '127.0.0.1'
PORT = 8000


class ChatClient:
    def __init__(self, host: str, port: int, username: str):
        self.host = host
        self.port = port
        self.username = username
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.running = False  # Shared flag; lets threads clean up gracefully

        # [Phase 3] Load / generate shared AES key
        security.generate_key()
        self.key = security.load_key()

    # ─────────────────────────────────────────────
    # Connection lifecycle
    # ─────────────────────────────────────────────
    def start(self):
        try:
            self.socket.connect((self.host, self.port))
            self.running = True
            print(f"[INFO] Connected to Chat Server at {self.host}:{self.port}")
            print("[INFO] Type /stats to see network analytics. Type quit to exit.\n")

            # Send the JOIN handshake first
            join_msg = pack_message(self.username, "", "JOIN")
            self.socket.sendall(join_msg)

            # Background thread for incoming messages
            recv_thread = threading.Thread(target=self._receive_loop, daemon=True)
            recv_thread.start()

            # Main thread blocks on user input
            self._send_loop()

        except ConnectionRefusedError:
            print("[ERROR] Server is not reachable. Start the server first!")
        except OSError as e:
            print(f"[ERROR] Socket error: {e}")
        finally:
            self._shutdown()

    def _shutdown(self):
        """Gracefully close the socket and stop all loops."""
        if self.running:
            self.running = False
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.socket.close()
        except OSError:
            pass

    # ─────────────────────────────────────────────
    # Receive thread
    # ─────────────────────────────────────────────
    def _receive_loop(self):
        """Continuosly read messages from the server and print them."""
        while self.running:
            try:
                msg, size = receive_message(self.socket)

                if msg is None:
                    # Server closed the connection cleanly
                    sys.stdout.write("\r" + " " * 60 + "\r")
                    print("[INFO] Disconnected from server.")
                    self.running = False
                    break

                sender       = msg.get("sender", "Unknown")
                content      = msg.get("content", "")
                msg_type     = msg.get("type", "TEXT")
                send_time    = msg.get("send_time", 0)
                is_encrypted = msg.get("is_encrypted", False)

                # [Phase 3] Decrypt if the payload was encrypted
                if is_encrypted:
                    try:
                        content = security.decrypt_message(content, self.key)
                    except Exception:
                        content = "[⚠ DECRYPTION FAILED — wrong key?]"

                # Clear the current input line before printing
                sys.stdout.write("\r" + " " * 70 + "\r")

                # [Phase 2] Log packet telemetry (pass encryption status)
                PacketAnalyzer.log_packet("IN", msg_type, sender, size,
                                          send_time, is_encrypted)

                # Pretty-print the message
                if msg_type == "INFO":
                    print(f"  *** [{sender}] {content} ***")
                else:
                    print(f"  [{sender}] {content}")

                # Re-draw the prompt so typing can continue
                print(f"{self.username} > ", end="", flush=True)

            except OSError:
                # Socket was closed (either by us or the server)
                if self.running:
                    print("\n[ERROR] Lost connection to the server.")
                self.running = False
                break
            except Exception as e:
                if self.running:
                    print(f"\n[ERROR] Receive error: {e}")
                self.running = False
                break

    # ─────────────────────────────────────────────
    # Send loop (runs in main thread)
    # ─────────────────────────────────────────────
    def _send_loop(self):
        """Read user input and send encrypted messages."""
        while self.running:
            try:
                content = input(f"{self.username} > ")
            except (EOFError, KeyboardInterrupt):
                break

            content = content.strip()

            if not content:
                continue

            # ── Built-in commands ──────────────────────────
            if content.lower() in ("quit", "exit"):
                break

            if content.lower() == "/stats":
                print(StatsEngine.get_dashboard())
                continue

            if content.lower() == "/help":
                print("\n  Commands: /stats  quit\n")
                continue

            # ── [Phase 2] Simulate TCP Packet Loss / RTO ──
            if random.random() < 0.10:   # 10% synthetic loss rate
                print("  [NETWORK] ⚠ Packet lost!  Simulating TCP Retransmission Timeout (RTO)…")
                time.sleep(random.uniform(0.5, 1.2))
                print("  [NETWORK] ↩ Retransmitting…")

            # ── [Phase 3] Encrypt and send ─────────────────
            try:
                ciphertext = security.encrypt_message(content, self.key)
                msg = pack_message(self.username, ciphertext, "TEXT", is_encrypted=True)
                self.socket.sendall(msg)
            except OSError as e:
                print(f"[ERROR] Failed to send message: {e}")
                break

        print("\n[INFO] Disconnecting…")


# ─────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 52)
    print("  🌐 Smart Chat  |  Network Analyzer  |  AES")
    print("=" * 52)
    username = input("Enter your username: ").strip()
    if username:
        ChatClient(HOST, PORT, username).start()
    else:
        print("[ERROR] Username cannot be empty.")
