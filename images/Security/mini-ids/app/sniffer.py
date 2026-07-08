"""Live packet capture with Scapy."""

from scapy.all import sniff


def start_sniffer(interface, bpf_filter, callback):
    """Sniff forever, calling `callback(packet)` for each packet. Blocks until stopped."""
    sniff(iface=interface, filter=bpf_filter, prn=callback, store=False)
