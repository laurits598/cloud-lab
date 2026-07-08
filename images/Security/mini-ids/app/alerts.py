"""Print alerts and append them to a CSV log file."""

import csv
import os
from datetime import datetime
import time

from .detection_policy import reasons


CSV_HEADER = [
    "timestamp",
    "probability",
    "reason",
    "scan_type",
    "src_ip",
    "dst_ip",
    "packets_per_second",
    "syn_per_second",
    "icmp_per_second",
    "arp_per_second",
    "unique_destination_ports",
]


class AlertLogger:
    def __init__(self, log_file, cooldown_seconds=30, clock=time.monotonic):
        self.log_file = log_file
        self.cooldown_seconds = float(cooldown_seconds)
        self.clock = clock
        self.last_alert_by_source = {}
        directory = os.path.dirname(log_file)
        if directory:
            os.makedirs(directory, exist_ok=True)
        if not os.path.exists(log_file):
            with open(log_file, "w", newline="") as file:
                csv.writer(file).writerow(CSV_HEADER)

    def alert(self, packet, sample, probability):
        if packet.haslayer("IP"):
            src_ip, dst_ip = packet["IP"].src, packet["IP"].dst
        else:
            src_ip, dst_ip = packet["ARP"].psrc, packet["ARP"].pdst

        now = self.clock()
        scan_type = sample.get("scan_type", "unknown")
        previous = self.last_alert_by_source.get(src_ip)
        is_type_upgrade = bool(
            previous
            and previous[1] in {"unknown", "TCP SYN scan"}
            and scan_type == "TCP connect scan (inferred)"
        )
        if (
            previous is not None
            and now - previous[0] < self.cooldown_seconds
            and not is_type_upgrade
        ):
            return False
        self.last_alert_by_source[src_ip] = (now, scan_type)

        timestamp = datetime.now().isoformat(timespec="seconds")
        found_reasons = reasons(sample)
        # A fast SYN scan naturally crosses the generic SYN-rate threshold;
        # report the more specific port-scan diagnosis instead of both.
        if "port scan" in found_reasons and "SYN flood" in found_reasons:
            found_reasons.remove("SYN flood")
        reason = ", ".join(found_reasons) or "model anomaly"
        alert_label = "ALERT UPDATE" if is_type_upgrade else "ALERT"
        print(
            f"[{alert_label}] {timestamp} source={src_ip} scan_type={scan_type} "
            f"reason={reason} prob={probability:.3f} "
            f"pps={sample['packets_per_second']:.1f} "
            f"unique_ports={int(sample['unique_destination_ports'])}"
        )
        with open(self.log_file, "a", newline="") as file:
            csv.writer(file).writerow(
                [
                    timestamp,
                    f"{probability:.6f}",
                    reason,
                    scan_type,
                    src_ip,
                    dst_ip,
                    f"{sample['packets_per_second']:.3f}",
                    f"{sample['syn_packets_per_second']:.3f}",
                    f"{sample['icmp_packets_per_second']:.3f}",
                    f"{sample['arp_packets_per_second']:.3f}",
                    int(sample["unique_destination_ports"]),
                ]
            )
        return True
