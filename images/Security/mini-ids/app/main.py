"""Entry point: load config and model, then classify live traffic until stopped."""

from .alerts import AlertLogger
from .config import load_config
from .features import FeatureExtractor
from .predictor import Predictor
from .sniffer import start_sniffer
from .detection_policy import reasons


def main():
    config = load_config()

    predictor = Predictor(config["model_path"], config["scaler_path"], config["features_path"])
    protected_ips = config.get("protected_ips") or []
    extractor = FeatureExtractor(protected_ips=protected_ips)
    alerts = AlertLogger(
        config["log_file"],
        cooldown_seconds=config.get("alert_cooldown_seconds", 30),
    )
    threshold = config["threshold"]
    verbose = config.get("verbose", False)

    def process_packet(packet):
        sample = extractor.extract(packet)
        if sample is None:
            return  # neither IP nor ARP
        probability = predictor.predict(sample)
        if verbose:
            print(f"prob={probability:.3f} {packet.summary()}")
        # The network supplies confidence; the policy guard ensures every
        # alert has at least one explicit, operator-visible reason.
        if probability >= threshold and reasons(sample):
            alerts.alert(packet, sample, probability)

    #print(f"[*] IDS {MODEL_VERSION} started (window={WINDOW_SECONDS:.0f}s, threshold={threshold}, "
    #      f"interface={config['interface'] or 'default'}, filter='{config['bpf_filter']}')")
    print(f"[*] Protected IPs: {', '.join(protected_ips) if protected_ips else 'all destinations'}")
    print(f"[*] Alerts -> {config['log_file']}. Stop with Ctrl+C.")

    try:
        start_sniffer(config["interface"], config["bpf_filter"], process_packet)
    except KeyboardInterrupt:
        print("\n[*] Stopped.")


if __name__ == "__main__":
    main()
