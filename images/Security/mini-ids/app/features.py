"""Aggregate packets into per-source rolling traffic windows."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import time

from .detection_policy import WINDOW_SECONDS


@dataclass(frozen=True)
class PacketEvent:
    timestamp: float
    length: int
    syn: bool
    icmp: bool
    arp: bool
    destination_port: int | None
    protocol: str
    tcp_flags: int


class FeatureExtractor:
    """Return model features for the latest two seconds from each source."""

    def __init__(
        self,
        window_seconds=WINDOW_SECONDS,
        clock=time.monotonic,
        protected_ips=None,
    ):
        self.window_seconds = float(window_seconds)
        self.clock = clock
        self.protected_ips = set(protected_ips or [])
        self.events = defaultdict(deque)

    def extract(self, packet):
        now = self.clock()
        is_arp = packet.haslayer("ARP")
        is_ip = packet.haslayer("IP")
        if not (is_arp or is_ip):
            return None

        source = packet["ARP"].psrc if is_arp else packet["IP"].src
        destination = packet["ARP"].pdst if is_arp else packet["IP"].dst
        if self.protected_ips and destination not in self.protected_ips:
            return None

        destination_port = None
        is_syn = False
        is_icmp = False
        protocol = "other"
        tcp_flags = 0
        if is_ip and packet.haslayer("TCP"):
            protocol = "tcp"
            destination_port = int(packet["TCP"].dport)
            tcp_flags = int(packet["TCP"].flags)
            is_syn = bool(tcp_flags & 0x02) and not bool(tcp_flags & 0x10)
        elif is_ip and packet.haslayer("UDP"):
            protocol = "udp"
            destination_port = int(packet["UDP"].dport)
        elif is_ip and packet.haslayer("ICMP"):
            protocol = "icmp"
            is_icmp = True
        elif is_arp:
            protocol = "arp"

        queue = self.events[source]
        queue.append(
            PacketEvent(
                now,
                len(packet),
                is_syn,
                is_icmp,
                is_arp,
                destination_port,
                protocol,
                tcp_flags,
            )
        )
        cutoff = now - self.window_seconds
        while queue and queue[0].timestamp < cutoff:
            queue.popleft()

        ports = {event.destination_port for event in queue if event.destination_port is not None}
        return {
            "packets_per_second": len(queue) / self.window_seconds,
            "bytes_per_second": sum(event.length for event in queue) / self.window_seconds,
            "syn_packets_per_second": sum(event.syn for event in queue) / self.window_seconds,
            "icmp_packets_per_second": sum(event.icmp for event in queue) / self.window_seconds,
            "arp_packets_per_second": sum(event.arp for event in queue) / self.window_seconds,
            "unique_destination_ports": float(len(ports)),
            "source_ip": source,
            "destination_ip": destination,
            "scan_type": classify_scan_type(queue),
        }


def classify_scan_type(events):
    """Infer common Nmap scan modes from inbound packet flags.

    A completed TCP handshake is the only server-side evidence that separates
    a connect scan from a SYN scan. Closed-port attempts look identical for the
    two modes, so this classification is necessarily an inference.
    """
    tcp_events = [event for event in events if event.protocol == "tcp"]
    udp_ports = {
        event.destination_port for event in events if event.protocol == "udp"
    }
    syn_ports = {
        event.destination_port
        for event in tcp_events
        if event.tcp_flags & 0x02 and not event.tcp_flags & 0x10
    }
    ack_ports = {
        event.destination_port
        for event in tcp_events
        if event.tcp_flags & 0x10 and not event.tcp_flags & 0x02
    }
    flag_scan_ports = {
        "TCP NULL scan": {
            event.destination_port for event in tcp_events if event.tcp_flags == 0
        },
        "TCP FIN scan": {
            event.destination_port for event in tcp_events if event.tcp_flags == 0x01
        },
        "TCP Xmas scan": {
            event.destination_port for event in tcp_events if event.tcp_flags == 0x29
        },
        "TCP ACK scan": {
            event.destination_port for event in tcp_events if event.tcp_flags == 0x10
        },
        "UDP scan": udp_ports,
    }
    dominant_name, dominant_ports = max(
        flag_scan_ports.items(), key=lambda item: len(item[1])
    )
    all_ports = {
        event.destination_port
        for event in events
        if event.destination_port is not None
    }
    if syn_ports & ack_ports:
        return "TCP connect scan (inferred)"
    if dominant_ports and len(dominant_ports) >= max(3, len(all_ports) // 2):
        return dominant_name
    if syn_ports:
        return "TCP SYN scan"
    if udp_ports:
        return "UDP scan"
    return "unknown"
