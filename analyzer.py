import time
from datetime import datetime
from collections import Counter

class PacketAnalyzer:
    @staticmethod
    def log_packet(direction: str, packet_type: str, sender: str, size: int,
                   send_time: float, is_encrypted: bool = False):
        """
        Log network metadata about an incoming or outgoing packet.
        Demonstrates application-layer observability into transport-layer metrics.
        """
        receive_time = time.time()
        # Calculate latency in milliseconds (one-way trip proxy from send_time to now)
        latency_ms = (receive_time - send_time) * 1000 if send_time else 0.0
        timestamp = datetime.now().strftime("%H:%M:%S")

        # BUG FIX: dir_str and sec_str were missing — caused NameError on every packet
        dir_str = "→" if direction.upper() in ("OUT", "SEND") else "←"
        sec_str = "🔐 ENCRYPTED" if is_encrypted else "🔓 PLAINTEXT"

        log_msg = (
            f"  [ANALYZER {timestamp}] {dir_str} {sender} | "
            f"Type: {packet_type} | Size: {size} bytes | "
            f"Latency: {latency_ms:.2f}ms | {sec_str}"
        )

        print(f"\n{log_msg}")

        # Feed data into the statistics engine
        StatsEngine.record(sender, size, latency_ms)


class StatsEngine:
    """Global, class-level stats store (process-scoped singleton)."""
    total_bytes = 0
    message_count = 0
    total_latency = 0.0
    user_activity: Counter = Counter()
    # Maps username -> timestamp of their most recent message
    _user_last_msg_time: dict = {}

    @classmethod
    def record(cls, sender: str, size: int, latency: float):
        """Called by PacketAnalyzer after every received packet."""
        cls.total_bytes += size
        cls.message_count += 1
        cls.total_latency += latency
        cls.user_activity[sender] += 1
        # Update AFTER recording so is_spam() sees the previous slot correctly
        cls._user_last_msg_time[sender] = time.time()

    @classmethod
    def is_spam(cls, sender: str) -> bool:
        """
        Simple Intrusion Detection: flag a user if they send faster than
        one message per 500 ms.  Must be called AFTER record() so the
        timestamp reflects the *previous* message, not the current one.
        """
        now = time.time()
        # Get the timestamp of the message BEFORE the current one
        last_time = cls._user_last_msg_time.get(sender, 0)
        return (last_time != 0) and (now - last_time < 0.5)

    @classmethod
    def get_dashboard(cls) -> str:
        avg_latency = (
            cls.total_latency / cls.message_count if cls.message_count > 0 else 0
        )
        top = cls.user_activity.most_common(1)
        top_user_str = f"{top[0][0]} ({top[0][1]} msgs)" if top else "N/A"

        bar = "=" * 52
        sep = "-" * 52
        dash = "\n"
        dash += bar + "\n"
        dash += "  📊  NETWORK STATS DASHBOARD\n"
        dash += sep + "\n"
        dash += f"  Total Packets  : {cls.message_count}\n"
        dash += f"  Total Throughput: {cls.total_bytes} bytes\n"
        dash += f"  Avg Latency     : {avg_latency:.2f} ms\n"
        dash += f"  Top Active User : {top_user_str}\n"
        dash += bar + "\n"
        return dash
