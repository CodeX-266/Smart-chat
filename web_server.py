"""
web_server.py — Flask + Flask-SocketIO bridge for the Smart Chat web UI.

Architecture:
  Browser  ←─ WebSocket (SocketIO) ─→  web_server.py  ←─ (in-process) ─→  analyzer / security

All business logic (analyzer, security, stats) is reused unchanged.
"""

import random
import time
import threading

from flask import Flask, render_template
from flask_socketio import SocketIO, emit, disconnect, join_room, leave_room

from analyzer import PacketAnalyzer, StatsEngine
import security

# ──────────────────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = "smartchat-secret-2024"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="eventlet")

# Ensure the shared AES key exists
security.generate_key()
AES_KEY = security.load_key()

# Thread-safe registry:  sid -> username
_lock = threading.Lock()
_sid_to_username: dict[str, str] = {}   # session-id → username
_username_to_sid: dict[str, str] = {}   # username → session-id

# ──────────────────────────────────────────────────────────────────────────────
# HTTP routes
# ──────────────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


# ──────────────────────────────────────────────────────────────────────────────
# SocketIO events
# ──────────────────────────────────────────────────────────────────────────────

@socketio.on("connect")
def on_connect():
    print(f"[WS] Client connected: {_get_sid()}")


@socketio.on("disconnect")
def on_disconnect():
    sid = _get_sid()
    with _lock:
        username = _sid_to_username.pop(sid, None)
        if username:
            _username_to_sid.pop(username, None)

    if username:
        print(f"[WS] '{username}' disconnected ({sid})")
        _broadcast_system(f"{username} left the chat 👋", exclude=sid)
        _push_user_list()
        _push_stats()


@socketio.on("join")
def on_join(data):
    """Client sends: { username }"""
    sid = _get_sid()
    username = (data.get("username") or "").strip()
    if not username:
        emit("error", {"message": "Username cannot be empty."})
        return

    with _lock:
        # Reject duplicate usernames
        if username in _username_to_sid:
            emit("error", {"message": f"Username '{username}' is already taken."})
            return
        _sid_to_username[sid] = username
        _username_to_sid[username] = sid

    print(f"[WS] '{username}' joined ({sid}). Online: {len(_sid_to_username)}")

    # Track join as a "packet"
    size = len(username.encode()) + 50   # approximate envelope
    PacketAnalyzer.log_packet("IN", "JOIN", username, size, time.time(), False)

    emit("welcome", {
        "message": f"Welcome, {username}! 🎉  End-to-end encryption is active.",
        "online": list(_sid_to_username.values()),
    })

    _broadcast_system(f"{username} joined the chat 🟢", exclude=sid)
    _push_user_list()  # update every client's online sidebar
    _push_stats()


@socketio.on("message")
def on_message(data):
    """Client sends: { content: <plaintext string>, recipient: <optional username> }"""
    sid = _get_sid()

    with _lock:
        username = _sid_to_username.get(sid)
    if not username:
        emit("error", {"message": "Not joined. Send a join event first."})
        return

    plaintext = (data.get("content") or "").strip()
    recipient = data.get("recipient") # null/None = General
    if not plaintext:
        return

    # ── Intrusion Detection (before record so we check *previous* timestamp) ──
    spam = StatsEngine.is_spam(username)

    # ── Encrypt the payload (AES / Fernet) ────────────────────────────────────
    ciphertext = security.encrypt_message(plaintext, AES_KEY)

    # Simulated packet size: 4-byte header + JSON envelope
    payload_size = 4 + len(ciphertext.encode()) + 80

    # ── Log / record the packet ───────────────────────────────────────────────
    msg_type = "PRIVATE" if recipient else "TEXT"
    PacketAnalyzer.log_packet("IN", msg_type, username, payload_size, time.time(), True)

    # ── Congestion simulation ─────────────────────────────────────────────────
    congestion_delay = 0.0
    if StatsEngine.message_count > 10:
        congestion_delay = min(0.5, (StatsEngine.message_count - 10) * 0.05)
        if congestion_delay > 0:
            print(f"  [CONGESTION] Injecting {congestion_delay:.2f}s delay")
            time.sleep(congestion_delay)

    # ── Packet-loss simulation (10 % synthetic) ───────────────────────────────
    packet_lost = random.random() < 0.10
    rto_delay   = 0.0
    if packet_lost:
        rto_delay = round(random.uniform(0.5, 1.2), 3)
        print(f"  [NETWORK] Packet lost for '{username}'! RTO={rto_delay}s")
        time.sleep(rto_delay)
        print(f"  [NETWORK] Retransmitting for '{username}'…")

    # ── Analyzer packet log entry (to push to all clients) ───────────────────
    log_entry = {
        "timestamp": time.strftime("%H:%M:%S"),
        "direction": "←",
        "sender": username,
        "recipient": recipient or "General",
        "type": msg_type,
        "size": payload_size,
        "latency": round(StatsEngine.total_latency / max(StatsEngine.message_count, 1), 2),
        "encrypted": True,
        "packet_lost": packet_lost,
        "rto_delay": rto_delay,
        "congestion_delay": congestion_delay,
        "ciphertext_preview": ciphertext[:40] + "…",
    }

    # ── Routing logic: Broadcast or Private ─────────────────────────────────
    if recipient:
        with _lock:
            target_sid = _username_to_sid.get(recipient)
        
        if target_sid:
            # Send to recipient and echo back to sender
            _send_single_message(target_sid, username, plaintext, log_entry, is_private=True)
            _send_single_message(sid, username, plaintext, log_entry, is_private=True, target_label=recipient)
        else:
            emit("error", {"message": f"User '{recipient}' is offline."})
            return
    else:
        _broadcast_message(username, plaintext, log_entry, exclude=sid)
        # Echo the log entry back to the sender
        emit("packet_log", log_entry)
    if spam:
        emit("warning", {"message": "⚠ Flood/spam detected — slow down!"})
    if packet_lost:
        emit("network_event", {"type": "rto", "delay": rto_delay})
    if congestion_delay > 0:
        emit("network_event", {"type": "congestion", "delay": congestion_delay})

    _push_stats()


@socketio.on("get_stats")
def on_get_stats():
    emit("stats", _build_stats())


# ── WebRTC Signaling ──────────────────────────────────────────────────────────

@socketio.on("call_user")
def on_call_user(data):
    """Alice calls Bob: { to: username, offer: sdp }"""
    sid = _get_sid()
    recipient = data.get("to")
    offer = data.get("offer")
    
    with _lock:
        sender = _sid_to_username.get(sid)
        target_sid = _username_to_sid.get(recipient)
    
    if target_sid and sender:
        # Log the signaling packet
        PacketAnalyzer.log_packet("OUT", "SIGNAL", sender, 500, time.time(), False)
        socketio.emit("incoming_call", {"from": sender, "offer": offer}, to=target_sid)


@socketio.on("make_answer")
def on_make_answer(data):
    """Bob answers Alice: { to: username, answer: sdp }"""
    sid = _get_sid()
    recipient = data.get("to")
    answer = data.get("answer")
    
    with _lock:
        sender = _sid_to_username.get(sid)
        target_sid = _username_to_sid.get(recipient)
        
    if target_sid and sender:
        PacketAnalyzer.log_packet("OUT", "SIGNAL", sender, 500, time.time(), False)
        socketio.emit("call_accepted", {"from": sender, "answer": answer}, to=target_sid)


@socketio.on("ice_candidate")
def on_ice_candidate(data):
    """Relay ICE candidates between peers."""
    sid = _get_sid()
    recipient = data.get("to")
    candidate = data.get("candidate")
    
    with _lock:
        sender = _sid_to_username.get(sid)
        target_sid = _username_to_sid.get(recipient)
        
    if target_sid and sender:
        # ICE candidates are small signaling packets
        PacketAnalyzer.log_packet("OUT", "ICE", sender, 150, time.time(), False)
        socketio.emit("ice_candidate", {"from": sender, "candidate": candidate}, to=target_sid)


@socketio.on("end_call")
def on_end_call(data):
    """Signal the other peer to hang up."""
    sid = _get_sid()
    recipient = data.get("to")
    with _lock:
        target_sid = _username_to_sid.get(recipient)
    if target_sid:
        socketio.emit("call_ended", to=target_sid)


# ──────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────────────────────────

def _get_sid() -> str:
    from flask import request
    return request.sid   # type: ignore[attr-defined]


def _broadcast_system(message: str, exclude: str = None):
    """Push a system INFO message to every connected client."""
    payload = {"sender": "Server", "content": message, "type": "info"}
    with _lock:
        sids = list(_sid_to_username.keys())
    for sid in sids:
        if sid != exclude:
            socketio.emit("system_message", payload, to=sid)


def _broadcast_message(sender: str, plaintext: str, log_entry: dict, exclude: str = None):
    """Push a chat message + its analyzer log to every connected client."""
    payload = {
        "sender": sender,
        "content": plaintext,
        "log": log_entry,
    }
    with _lock:
        sids = list(_sid_to_username.keys())
    for sid in sids:
        if sid != exclude:
            socketio.emit("chat_message", payload, to=sid)
            socketio.emit("packet_log", log_entry, to=sid)


def _send_single_message(target_sid: str, sender: str, plaintext: str, log_entry: dict, is_private: bool = False, target_label: str = None):
    """Sends a message to exactly one client."""
    payload = {
        "sender": sender,
        "content": plaintext,
        "log": log_entry,
        "is_private": is_private,
        "target": target_label # for echo-back
    }
    socketio.emit("chat_message", payload, to=target_sid)
    socketio.emit("packet_log", log_entry, to=target_sid)


def _build_stats() -> dict:
    top = StatsEngine.user_activity.most_common(1)
    top_user = f"{top[0][0]} ({top[0][1]} msgs)" if top else "N/A"
    avg_lat  = (
        StatsEngine.total_latency / StatsEngine.message_count
        if StatsEngine.message_count > 0 else 0
    )
    return {
        "total_messages" : StatsEngine.message_count,
        "total_bytes"    : StatsEngine.total_bytes,
        "avg_latency"    : round(avg_lat, 2),
        "top_user"       : top_user,
        "online_count"   : len(_sid_to_username),
    }


def _push_stats():
    """Broadcast updated stats to every connected client."""
    socketio.emit("stats", _build_stats())


def _push_user_list():
    """Broadcast the current online user list to every connected client."""
    with _lock:
        users = list(_sid_to_username.values())
    socketio.emit("user_list", {"users": users})


# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 56)
    print("  🌐 Smart Chat Web Server  |  http://localhost:5000")
    print("=" * 56)
    socketio.run(app, host="0.0.0.0", port=5000, debug=False)
