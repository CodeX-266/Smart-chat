import json
import struct
import time

def pack_message(sender: str, content: str, msg_type: str = "TEXT", is_encrypted: bool = False) -> bytes:
    """
    Pack a message into a length-prefixed bytes payload.
    Added `send_time` for Phase 2: Latency Calculation.
    Added `is_encrypted` for Phase 3: Security.
    """
    payload = {
        "type": msg_type,
        "sender": sender,
        "content": content,
        "send_time": time.time(),
        "is_encrypted": is_encrypted
    }
    json_bytes = json.dumps(payload).encode('utf-8')
    # 4-byte integer (big-endian) prefix for message length
    size_prefix = struct.pack("!I", len(json_bytes))
    return size_prefix + json_bytes

def recv_exact(sock, num_bytes):
    """Wait and receive exactly num_bytes from the TCP socket."""
    data = b''
    while len(data) < num_bytes:
        chunk = sock.recv(num_bytes - len(data))
        if not chunk:
            return None # Connection closed cleanly or dropped
        data += chunk
    return data

def receive_message(sock) -> tuple:
    """
    Read a length-prefixed message from the socket and decode the JSON.
    Now returns a tuple: (decoded_message_dict, total_packet_bytes)
    """
    # 1. Read the 4-byte size prefix
    size_data = recv_exact(sock, 4)
    if not size_data:
        return None, 0
        
    (size,) = struct.unpack("!I", size_data)
    
    # 2. Read the actual JSON payload based on precise size
    payload_data = recv_exact(sock, size)
    if not payload_data:
        return None, 0
        
    total_bytes = 4 + size
    try:
        msg = json.loads(payload_data.decode('utf-8'))
        return msg, total_bytes
    except json.JSONDecodeError:
        return {"type": "ERROR", "sender": "System", "content": "Failed to decode", "send_time": 0}, total_bytes
