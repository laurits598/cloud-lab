"""Single source of truth for the new IDS model's behavior.

The neural network is trained to approximate this documented policy.  Keeping
the policy separate makes training reproducible and gives operators concrete
traffic conditions with which to validate a newly built model.
"""

from __future__ import annotations

import numpy as np


MODEL_VERSION = "window-v1"
WINDOW_SECONDS = 2.0

FEATURE_NAMES = [
    "packets_per_second",
    "bytes_per_second",
    "syn_packets_per_second",
    "icmp_packets_per_second",
    "arp_packets_per_second",
    "unique_destination_ports",
]

SYN_FLOOD_PPS = 20.0
ICMP_FLOOD_PPS = 15.0
ARP_STORM_PPS = 15.0
PORT_SCAN_UNIQUE_PORTS = 15.0
PORT_SCAN_MIN_PPS = 8.0


def reasons(sample: dict[str, float]) -> list[str]:
    """Return every policy condition met by a feature sample."""
    found = []
    if sample["syn_packets_per_second"] >= SYN_FLOOD_PPS:
        found.append("SYN flood")
    if sample["icmp_packets_per_second"] >= ICMP_FLOOD_PPS:
        found.append("ICMP flood")
    if sample["arp_packets_per_second"] >= ARP_STORM_PPS:
        found.append("ARP storm")
    if (
        sample["unique_destination_ports"] >= PORT_SCAN_UNIQUE_PORTS
        and sample["packets_per_second"] >= PORT_SCAN_MIN_PPS
    ):
        found.append("port scan")
    return found


def policy_label(rows: np.ndarray) -> np.ndarray:
    """Label rows in FEATURE_NAMES order as 0 (normal) or 1 (bad)."""
    packets, _, syn, icmp, arp, ports = rows.T
    return (
        (syn >= SYN_FLOOD_PPS)
        | (icmp >= ICMP_FLOOD_PPS)
        | (arp >= ARP_STORM_PPS)
        | ((ports >= PORT_SCAN_UNIQUE_PORTS) & (packets >= PORT_SCAN_MIN_PPS))
    ).astype(np.float32)


def make_training_data(rows_per_class: int = 24_000, seed: int = 42):
    """Create balanced, deterministic policy examples for model training.

    Values are deliberately sampled on both sides of every decision boundary.
    This is a policy model, not a claim that synthetic traffic resembles every
    real network.  Captured, reviewed examples can be added in a future model
    version without changing the live feature contract.
    """
    rng = np.random.default_rng(seed)

    def normal_block(count):
        packets = rng.uniform(0, 120, count)
        # Half are hard negatives for the port-scan conjunction: many ports at
        # a rate below PORT_SCAN_MIN_PPS. The other half can have high packet
        # rates, but stay below the unique-port boundary.
        low_rate = np.arange(count) % 2 == 0
        packets[low_rate] = rng.uniform(0, PORT_SCAN_MIN_PPS * 0.95, low_rate.sum())
        ports = rng.integers(0, int(PORT_SCAN_UNIQUE_PORTS), count).astype(np.float32)
        ports[low_rate] = rng.integers(
            int(PORT_SCAN_UNIQUE_PORTS), 80, low_rate.sum()
        )

        syn = rng.random(count) * np.minimum(packets, SYN_FLOOD_PPS * 0.95)
        icmp = rng.random(count) * np.minimum(packets, ICMP_FLOOD_PPS * 0.95)
        arp = rng.random(count) * np.minimum(packets, ARP_STORM_PPS * 0.95)
        average_size = rng.uniform(60, 1500, count)
        return np.column_stack(
            [packets, packets * average_size, syn, icmp, arp, ports]
        ).astype(np.float32)

    normal = normal_block(rows_per_class)
    attacks = []
    block_sizes = [rows_per_class // 4] * 4
    block_sizes[-1] += rows_per_class - sum(block_sizes)

    # Each block crosses exactly one policy boundary. This prevents the model
    # from relying on accidental co-occurrence between attack indicators.
    for attack_index, count in enumerate(block_sizes):
        block = normal_block(count)
        if attack_index == 0:
            rate = rng.uniform(SYN_FLOOD_PPS * 1.02, 70, count)
            block[:, 0] = np.maximum(block[:, 0], rate)
            block[:, 2] = rate
        elif attack_index == 1:
            rate = rng.uniform(ICMP_FLOOD_PPS * 1.02, 60, count)
            block[:, 0] = np.maximum(block[:, 0], rate)
            block[:, 3] = rate
        elif attack_index == 2:
            rate = rng.uniform(ARP_STORM_PPS * 1.02, 60, count)
            block[:, 0] = np.maximum(block[:, 0], rate)
            block[:, 4] = rate
        else:
            block[:, 0] = rng.uniform(PORT_SCAN_MIN_PPS * 1.02, 120, count)
            block[:, 5] = rng.integers(int(PORT_SCAN_UNIQUE_PORTS), 80, count)
        block[:, 1] = block[:, 0] * rng.uniform(60, 1500, count)
        attacks.append(block)

    features = np.concatenate([normal, *attacks])
    targets = policy_label(features)
    if targets.sum() != rows_per_class:
        raise RuntimeError("Synthetic generator produced an unexpected label balance")
    order = rng.permutation(len(targets))
    return features[order], targets[order]


VALIDATION_CASES = {
    "normal web traffic": {
        "packets_per_second": 6.0,
        "bytes_per_second": 5_000.0,
        "syn_packets_per_second": 0.5,
        "icmp_packets_per_second": 0.0,
        "arp_packets_per_second": 0.0,
        "unique_destination_ports": 2.0,
    },
    "SYN flood": {
        "packets_per_second": 60.0,
        "bytes_per_second": 3_600.0,
        "syn_packets_per_second": 55.0,
        "icmp_packets_per_second": 0.0,
        "arp_packets_per_second": 0.0,
        "unique_destination_ports": 1.0,
    },
    "ICMP flood": {
        "packets_per_second": 45.0,
        "bytes_per_second": 2_700.0,
        "syn_packets_per_second": 0.0,
        "icmp_packets_per_second": 40.0,
        "arp_packets_per_second": 0.0,
        "unique_destination_ports": 0.0,
    },
    "ARP storm": {
        "packets_per_second": 40.0,
        "bytes_per_second": 2_400.0,
        "syn_packets_per_second": 0.0,
        "icmp_packets_per_second": 0.0,
        "arp_packets_per_second": 38.0,
        "unique_destination_ports": 0.0,
    },
    "port scan": {
        "packets_per_second": 35.0,
        "bytes_per_second": 2_100.0,
        "syn_packets_per_second": 10.0,
        "icmp_packets_per_second": 0.0,
        "arp_packets_per_second": 0.0,
        "unique_destination_ports": 32.0,
    },
}
