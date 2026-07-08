# CloudLab


## File Tree
---
```
CloudLab/
├── README.md
│
├── compose/
│   └── template.yaml
│
├── images/
│   ├── ubuntu/
│   │   └── Dockerfile
│   ├── debian/
│   │   └── Dockerfile
│   ├── rocky/
│   │   └── Dockerfile
│   ├── alpine/
│   │   └── Dockerfile
│   └── fedora/
│       └── Dockerfile
│
├── tools/
│   ├── __init__.py
│   └── build_image.py
│
├── src/
│   ├── config.py
│   └── deploy.py
│
└── main.py
```
---

## Build Images

To build a specific image, run:

### Standard images
```bash
python3 -m tools.build_image ubuntu
python3 -m tools.build_image debian
python3 -m tools.build_image rocky
python3 -m tools.build_image alpine
python3 -m tools.build_image fedora
```
clear

### Database images
```bash
# Relational databases
postgres:latest
mysql:latest
mariadb:latest

# Document and key-value databases
mongo:latest
redis:latest

# Analytics and time-series databases
clickhouse/clickhouse-server:latest
influxdb:latest
```

| Image | Type | Typical use |
|---|---|---|
| PostgreSQL | Relational | General-purpose applications and structured data |
| MySQL | Relational | Web applications and broadly compatible SQL workloads |
| MariaDB | Relational | MySQL-compatible deployments |
| MongoDB | Document | Flexible JSON-like documents |
| Redis | Key-value | Caching, queues, and fast temporary data |
| ClickHouse | Column-oriented | Analytics and large reporting workloads |
| InfluxDB | Time series | Metrics, monitoring, and timestamped data |

> Database images are not yet registered in `tools/build_image.py`. The entries
> above are image candidates and cannot be built with the CloudLab build command
> until support is added.
clear
