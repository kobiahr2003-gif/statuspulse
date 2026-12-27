# StatusPulse

<!-- Paste the CI status badge here (Actions -> CI -> ... -> Create status badge) -->

**StatusPulse** is an uptime monitor for popular Israeli and international websites.
A Python checker tests every site once a minute, stores the results in MongoDB,
and a Flask dashboard shows the current status, response time and 24-hour uptime of each site.

This is a hands-on DevOps portfolio project, built stage by stage:
from Docker Compose on a laptop to Kubernetes, CI/CD, monitoring and the cloud.

## Roadmap

- [x] **Stage 1** - Python checker + MongoDB + Flask dashboard, running with Docker Compose
- [x] **Stage 2** - Kubernetes manifests, Helm chart and CI/CD with GitHub Actions
- [x] **Stage 3** - Monitoring with Prometheus and Grafana, alerts to Telegram
- [x] **Stage 4** - Multi-region checks
- [x] **Stage 5** - Cost watchdog
- [x] **Stage 6** - AWS infrastructure with Terraform

## Architecture

```mermaid
flowchart LR
    S[sites.yaml] --> C[checker<br/>Python]
    C -- every 60s --> W1((Websites))
    C -- results --> M[(MongoDB)]
    M --> F[web<br/>Flask + Gunicorn]
    F --> U[Browser :8080]
```

| Component | Technology | Role |
|---|---|---|
| `checker` | Python, requests, PyYAML | Checks every site, measures response time, saves the result |
| `mongo` | MongoDB 7 | Stores every check (with a persistent volume) |
| `web` | Flask, Gunicorn | Dashboard with status, response time and 24h uptime |

---

## Stage 1 - Docker Compose

### Run locally

```bash
git clone https://github.com/kobiahr2003-gif/statuspulse.git
cd statuspulse
docker compose up -d --build
```

Open http://localhost:8080 (the page refreshes every 30 seconds).

### Useful commands

```bash
docker compose ps              # status of the three services
docker compose logs -f checker # live check results
docker compose down            # stop (data is kept in the mongo-data volume)
```

### Configuration

- **Sites to check** - edit `sites.yaml`, then `docker compose restart checker`
- **Check interval** - `CHECK_INTERVAL` (seconds) in `docker-compose.yml`
- **Request timeout** - `REQUEST_TIMEOUT` (seconds), default 10

`sites.yaml` includes two test entries on purpose (an endpoint that always returns 500
and a domain that does not exist) to prove that failures are detected.

### Known behavior

Some sites (for example gov.il) return **403** to automated clients.
StatusPulse currently treats any status code of 400 or above as "down".

---

## Stage 2 - Kubernetes, Helm and CI/CD

### Run on Kubernetes (minikube)

```bash
minikube start
helm install statuspulse helm/statuspulse -n statuspulse --create-namespace \
  -f helm/statuspulse/values-ghcr.yaml \
  --set images.checker.tag=<SHA> --set images.web.tag=<SHA>
kubectl port-forward svc/statuspulse-web 8080:80 -n statuspulse
```

Replace `<SHA>` with a commit SHA that passed CI (`git rev-parse HEAD`).

### What runs in the cluster

| Resource | Details |
|---|---|
| `statuspulse-mongo` | Deployment (Recreate strategy) + PersistentVolumeClaim + Service |
| `statuspulse-checker` | Deployment with **1 replica** on purpose (two checkers would duplicate every check) |
| `statuspulse-web` | Deployment with 2 replicas, readiness and liveness probes on `/health` |
| `statuspulse-sites` | ConfigMap generated from `values.yaml`; a checksum annotation restarts the checker when the site list changes |

### CI/CD

Every push to `main` runs GitHub Actions (`.github/workflows/ci.yml`):

1. **Lint** - `ruff` for Python and `helm lint` for the chart
2. **Build** - both images are built and pushed to GHCR, tagged with the commit SHA and `latest`

Deploys use `helm upgrade` with the exact commit SHA, so every running version is traceable
to a commit, and `helm rollback` returns to the previous version in one command.

```bash
SHA=$(git rev-parse HEAD)
helm upgrade statuspulse helm/statuspulse -n statuspulse \
  -f helm/statuspulse/values-ghcr.yaml \
  --set images.checker.tag=$SHA --set images.web.tag=$SHA
helm history statuspulse -n statuspulse
helm rollback statuspulse -n statuspulse
```

---

## Stage 3 - Monitoring and alerts

The checker exposes Prometheus metrics on port 8000 (`/metrics`):

| Metric | Type | Meaning |
|---|---|---|
| `statuspulse_checks_total` | Counter | Number of checks, by site and result |
| `statuspulse_site_up` | Gauge | 1 = up, 0 = down |
| `statuspulse_response_ms` | Gauge | Last response time in ms |

- **kube-prometheus-stack** (Helm) runs Prometheus, Grafana and Alertmanager (`monitoring/values.yaml`)
- A **ServiceMonitor** in the chart tells Prometheus to scrape the checker every 30s
- A **PrometheusRule** fires `StatusPulseSiteDown` when a real site is down for 3 minutes,
  and `StatusPulseCheckerMissing` when the checker itself stops reporting
- **Alertmanager** routes StatusPulse alerts to a Telegram bot (the token lives in a git-ignored values file)
- The Grafana dashboard is stored as code in `monitoring/statuspulse-dashboard.json`

Sites can define `expected_status` (for example 403 for sites that block bots),
so "alive but blocking" is not reported as down.

## Stage 4 – Multi-region checks

Three checkers (`il`, `eu`, `us`) check every site independently.
A single Helm template creates all three with `range`.

- **Quorum:** a site is DOWN only if more than half of the regions see it down.
- **Alerts:**
  - `StatusPulseSiteDown` – most regions see the site down (real outage).
  - `StatusPulseRegionalIssue` – most sites are down in one region (network problem in that region).
  - `StatusPulseCheckerMissing` – fewer checkers are running than regions.
- **Tested by simulation:** a 0.01s timeout in `eu` fired only the regional alert; an unreachable `.invalid` site fired only the site alert.

> In this stage the regions are simulated on one cluster. In Stage 6 they run in real AWS regions.

## Stage 5 – Cost Watchdog (FinOps)

A daily Kubernetes CronJob that asks Prometheus how much CPU and memory the
`statuspulse` namespace requests versus how much it actually uses, estimates a
monthly cost, and sends a short report to Telegram.

- Script: `helm/statuspulse/files/watchdog.py` (Python stdlib only)
- Runs: every day at 08:00 Asia/Jerusalem (`costWatchdog.schedule`)
- Alert: `StatusPulseOverProvisioned` fires when CPU requests are >10x usage for 1h
- Prices in values.yaml are example numbers, not real cloud prices

Run it now:
    kubectl create job watchdog-test --from=cronjob/statuspulse-cost-watchdog -n statuspulse
    kubectl logs -n statuspulse job/watchdog-test

## Stage 6 – AWS with Terraform

Terraform (`infra/terraform`) provisions a single EC2 instance in eu-central-1
running k3s, then the same Helm charts from stages 2-5 are deployed to it.

- Resources: key pair, security group (SSH only, only from my IP), EC2 instance
- Ubuntu 24.04 AMI found with a `data "aws_ami"` source, k3s installed via user_data
- No public Kubernetes API: kubectl and helm reach k3s through an SSH tunnel
- All resources tagged `Project=statuspulse` via `default_tags` for cost tracking
- The environment is created per session and removed with `terraform destroy`

    cd infra/terraform
    export TF_VAR_my_ip="$(curl -s https://checkip.amazonaws.com)/32"
    terraform init && terraform apply

## Project layout

```
statuspulse/
├── checker/                 # Python checker service + Dockerfile
├── web/                     # Flask dashboard + Dockerfile + templates/
├── sites.yaml               # list of sites to check (Docker Compose)
├── docker-compose.yml       # Stage 1: run everything locally
├── k8s/                     # Stage 2: plain Kubernetes manifests (for learning)
├── helm/statuspulse/        # Stage 2: Helm chart (used for deploys)
└── .github/workflows/ci.yml # Stage 2: CI pipeline
```

## Tech stack

Python · Flask · MongoDB · Docker · Docker Compose · Kubernetes · Helm · GitHub Actions · GHCR

## Author

Kobi Aharonov - DevOps student