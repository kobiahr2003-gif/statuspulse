# StatusPulse

A small uptime monitor: checks a list of websites every minute,
stores the results in MongoDB and shows a live status page.

## Architecture

sites.yaml -> checker (Python) -> MongoDB -> web (Flask) -> status page

## Run it

    docker compose up -d --build

Then open http://localhost:8080

## Tech

Python, Flask, MongoDB, Docker, Docker Compose

## Roadmap

- [x] Stage 1: checker, database and status page in Docker Compose
- [ ] Stage 2: Kubernetes, Helm and CI/CD
- [ ] Stage 3: Prometheus, Grafana and Telegram alerts
- [ ] Stage 4: checks from multiple regions
- [ ] Stage 5: cost watchdog
- [ ] Stage 6: AWS with Terraform