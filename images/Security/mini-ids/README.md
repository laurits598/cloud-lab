# Mini IDS

Self-contained runtime package for the packet-window IDS.

## Run with PowerShell

Open PowerShell as Administrator, then run:

```powershell
Set-Location "C:\path\to\mini-ids"
python -m pip install -r requirements.txt
python run_cli.py
```

Update `protected_ips` and, if needed, `interface` in `config.yaml` first.

## Build and run the container

```powershell
docker build -t mini-ids .
docker run --rm --network host --cap-add NET_RAW --cap-add NET_ADMIN mini-ids
```

The three files under `models/` are one model and must stay together. Runtime
alerts are created under `logs/`.
