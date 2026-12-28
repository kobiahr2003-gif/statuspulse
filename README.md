# StatusPulse

[![CI](https://github.com/kobiahr2003-gif/statuspulse/actions/workflows/ci.yml/badge.svg)](https://github.com/kobiahr2003-gif/statuspulse/actions/workflows/ci.yml)

**StatusPulse** is an uptime monitor for popular Israeli and international websites.
Checkers in three regions test every site once a minute, a Flask dashboard shows the
majority status of each site, Prometheus and Grafana watch the system, and alerts go to Telegram.

It is a hands-on DevOps portfolio project, built in six stages: from Docker Compose on a
laptop, through Kubernetes, Helm, CI/CD, monitoring and cost control, to AWS infrastructure
provisioned with Terraform.

![StatusPulse dashboard: majority status per site and the result from each region](docs/screenshots/dashboard.png)

*The dashboard: each site's status by majority vote, with the result from every region (il, eu, us).*

![Grafana uptime panel](docs/screenshots/grafana.png)

*Grafana: uptime per site over 24 hours, from the checkers' Prometheus metrics.*

## What this project shows

- **Containers** - two Python services with their own Dockerfiles, run together with Docker Compose
- **Kubernetes and Helm** - one chart deploys everything; three regional checkers come from a single template with `range`
- **CI/CD** - every push is linted (`ruff`, `helm lint`), built and pushed to GHCR, tagged with the commit SHA
- **Observability** - custom Prometheus metrics, a ServiceMonitor, alert rules as code, a Grafana dashboard as code, Telegram alerts
- **FinOps** - a daily CronJob compares requested vs. used resources and reports an estimated monthly cost
- **Infrastructure as Code** - Terraform creates the AWS environment, and `terraform destroy` removes it after each session
- **Security habits** - no secrets in Git, SSH open only to my IP, the Kubernetes API reached only through an SSH tunnel

## Architecture

```mermaid
flowchart LR
    subgraph K8s["Kubernetes (minikube locally, k3s on AWS EC2)"]
        direction LR
        C1[checker il] --> M[(MongoDB)]
        C2[checker eu] --> M
        C3[checker us] --> M
        M --> W[web<br/>Flask + Gunicorn<br/>2 replicas]
        P[Prometheus] -- scrape --> C1
        P -- scrape --> C2
        P -- scrape --> C3
        P --> G[Grafana]
        P --> A[Alertmanager]
        CJ[cost-watchdog<br/>CronJob 08:00] -- PromQL --> P
    end
    C1 -- every 60s --> S((Websites))
    C2 --> S
    C3 --> S
    A --> T[Telegram]
    CJ --> T
    U[Browser] --> W
```

| Component | Technology | Role |
|---|---|---|
| `checker` | Python, requests, prometheus_client | One per region. Checks every site, records status and response time, exposes metrics |
| `mongo` | MongoDB 7 | Stores every check on a persistent volume |
| `web` | Flask, Gunicorn | Dashboard: majority status per site and the result from each region |
| `cost-watchdog` | Python (stdlib only), CronJob | Daily cost and over-provisioning report |
| monitoring | kube-prometheus-stack | Prometheus, Grafana and Alertmanager |
| infrastructure | Terraform, AWS EC2, k3s | Cloud environment, created and destroyed per session |

## Quick start (Docker Compose)

```bash
git clone https://github.com/kobiahr2003-gif/statuspulse.git
cd statuspulse
docker compose up -d --build
```

Open http://localhost:8080. Edit `sites.yaml` to change the list of sites, then `docker compose restart checker`.

`sites.yaml` includes two test entries on purpose (an endpoint that always returns 500 and a
domain that does not exist) to prove that failures are detected.

---

## The six stages

### Stage 1 - Docker Compose

Checker, MongoDB and dashboard running locally with one command.
The check interval and request timeout are set with `CHECK_INTERVAL` and `REQUEST_TIMEOUT` in `docker-compose.yml`.

### Stage 2 - Kubernetes, Helm and CI/CD

The plain manifests in `k8s/` were written first, for learning. Deploys use the Helm chart in `helm/statuspulse`.

| Resource | Details |
|---|---|
| `statuspulse-mongo` | Deployment (Recreate strategy) + PersistentVolumeClaim + Service |
| `statuspulse-checker-<region>` | One Deployment per region, generated from `regions` in `values.yaml` |
| `statuspulse-web` | 2 replicas, readiness and liveness probes on `/health` |
| `statuspulse-sites` | ConfigMap generated from `values.yaml`; a checksum annotation restarts the checkers when the list changes |

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request:

1. **Lint** - `ruff` for Python and `helm lint` for the chart
2. **Build** - both images are built; on `main` they are pushed to GHCR, tagged with the commit SHA and `latest`

Deploys pin the exact commit SHA, so every running version is traceable to a commit:

```bash
SHA=$(git rev-parse HEAD)
helm upgrade --install statuspulse helm/statuspulse -n statuspulse --create-namespace \
  -f helm/statuspulse/values-ghcr.yaml \
  --set images.checker.tag=$SHA --set images.web.tag=$SHA
helm rollback statuspulse -n statuspulse   # back to the previous version
```

### Stage 3 - Monitoring and alerts

The checker exposes metrics on port 8000 (`/metrics`):

| Metric | Type | Meaning |
|---|---|---|
| `statuspulse_checks_total` | Counter | Number of checks, by site and result |
| `statuspulse_site_up` | Gauge | 1 = up, 0 = down |
| `statuspulse_response_ms` | Gauge | Last response time in ms |

- **kube-prometheus-stack** is installed with `monitoring/values.yaml`
- A **ServiceMonitor** in the chart tells Prometheus to scrape the checkers every 30s
- **Alert rules** live in the chart as a `PrometheusRule`
- **Alertmanager** sends StatusPulse alerts to a Telegram bot; the token lives in a git-ignored values file
- The **Grafana dashboard** is stored as code in `monitoring/statuspulse-dashboard.json` and loaded from a labeled ConfigMap
- Sites can set `expected_status` (for example a site that blocks bots with 403), so "alive but blocking" is not reported as down

### Stage 4 - Multi-region checks

Three checkers (`il`, `eu`, `us`) check every site independently.

- **Quorum:** a site is DOWN only if more than half of the regions see it down
- **Alerts:**
  - `StatusPulseSiteDown` - most regions see the site down (a real outage)
  - `StatusPulseRegionalIssue` - most sites are down in one region (a network problem in that region)
  - `StatusPulseCheckerMissing` - fewer checkers are running than regions
- **Tested by simulation:** a 0.01s timeout in `eu` fired only the regional alert; an unreachable site fired only the site alert

The regions are logical: all three checkers run in the same cluster. Real multi-region would run
one checker per AWS region, using the same Terraform code with a provider per region.

### Stage 5 - Cost watchdog (FinOps)

A daily CronJob (`helm/statuspulse/files/watchdog.py`, Python standard library only) asks Prometheus
how much CPU and memory the namespace **requests** versus how much it actually **uses**, estimates
a monthly cost and sends the report to Telegram.

- Schedule: every day at 08:00 Asia/Jerusalem (`costWatchdog.schedule`)
- The Telegram token comes from a Kubernetes Secret (`optional: true`, so the job still runs without it)
- `StatusPulseOverProvisioned` fires when CPU requests are more than 10x actual usage for an hour
- Prices in `values.yaml` are example numbers, not real cloud prices

```bash
kubectl create job watchdog-test --from=cronjob/statuspulse-cost-watchdog -n statuspulse
kubectl logs -n statuspulse job/watchdog-test
```

### Stage 6 - AWS with Terraform

Terraform (`infra/terraform`) creates the AWS environment in `eu-central-1`, and the same Helm charts
from stages 2-5 are deployed to it without changes.

| Resource | Details |
|---|---|
| `data.aws_ami` | Finds the latest Ubuntu 24.04 image from Canonical |
| `aws_key_pair` | My SSH public key |
| `aws_security_group` | Inbound: port 22 only, only from my IP (validated - `0.0.0.0/0` is rejected) |
| `aws_instance` | EC2 with a 20GB gp3 disk; `user_data` installs k3s on first boot |

- The Kubernetes API is **not** exposed: `kubectl` and `helm` reach k3s through an SSH tunnel to `127.0.0.1:6443`
- All resources get `Project=statuspulse` and `ManagedBy=terraform` tags through `default_tags`, for cost tracking
- The environment exists only while I work: `terraform apply` at the start of a session, `terraform destroy` at the end

```bash
cd infra/terraform
export TF_VAR_my_ip="$(curl -s https://checkip.amazonaws.com)/32"
terraform init
terraform apply      # ... work ...
terraform destroy
```

---

## Problems I ran into and fixed

| Problem | Cause | Fix |
|---|---|---|
| CI failed on `helm lint` with a nil pointer error | A template read a value that had no default in `values.yaml` | Every value a template reads now has a default in `values.yaml` |
| New web pods in `CrashLoopBackOff` while the site still worked | The app served `/healthz` but the probes checked `/health`; the rolling update kept the old pods running | Matched the route to the probes, and learned to read `kubectl describe` events and `logs --previous` |
| `ImagePullBackOff` right after a deploy | `helm upgrade` ran before CI had pushed the image for that SHA | Deploy only after a green CI run |
| A site was silently missing from the Docker Compose checks | A bad indent in `sites.yaml` merged two entries into one, with no YAML error | Fixed the indent; validated the file by parsing it |

## Security

- No secrets in Git: the Telegram token lives in a Kubernetes Secret or a git-ignored values file
- Terraform state, `*.tfvars` and AWS credentials are never committed (`.gitignore`)
- The full Git history was scanned with [gitleaks](https://github.com/gitleaks/gitleaks): no leaks found
- On AWS, only SSH is open, only to one IP, and Terraform refuses `0.0.0.0/0`

## Project layout

```
statuspulse/
├── checker/                  # Python checker service + Dockerfile
├── web/                      # Flask dashboard + Dockerfile + templates/
├── sites.yaml                # list of sites (Docker Compose)
├── docker-compose.yml        # Stage 1
├── k8s/                      # Stage 2: plain manifests (learning)
├── helm/statuspulse/         # Stages 2-5: Helm chart
│   ├── templates/            # Deployments, ServiceMonitor, PrometheusRule, CronJob
│   └── files/watchdog.py     # Stage 5: cost watchdog script
├── monitoring/               # Stage 3: kube-prometheus-stack values + Grafana dashboard
├── infra/terraform/          # Stage 6: AWS EC2 + k3s
└── .github/workflows/ci.yml  # CI pipeline
```

## Tech stack

Python · Flask · MongoDB · Docker · Docker Compose · Kubernetes · Helm · k3s · GitHub Actions · GHCR ·
Prometheus · Grafana · Alertmanager · Terraform · AWS (EC2, IAM)

## Author

Kobi Aharonov - DevOps student
