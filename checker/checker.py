import os
import time
from datetime import UTC, datetime

import requests
import yaml
from prometheus_client import Counter, Gauge, start_http_server
from pymongo import MongoClient

SITES_FILE = os.getenv("SITES_FILE", "sites.yaml")
INTERVAL = int(os.getenv("CHECK_INTERVAL", "60"))
TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "10"))  # NEW in stage 4: float, not int
MONGO_URL = os.getenv("MONGO_URL")
METRICS_PORT = int(os.getenv("METRICS_PORT", "8000"))
REGION = os.getenv("REGION", "local")  # NEW in stage 4

# NEW in stage 4: every metric also has a "region" label
CHECKS = Counter("statuspulse_checks_total", "Number of site checks", ["site", "result", "region"])
SITE_UP = Gauge("statuspulse_site_up", "1 if the site is up, 0 if it is down", ["site", "region"])
RESPONSE_MS = Gauge("statuspulse_response_ms", "Last response time in milliseconds", ["site", "region"])


def load_sites(path):
    """Read the list of sites from the YAML file."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["sites"]


def check_site(site):
    """Check one site and return a result dictionary."""
    started = time.monotonic()
    result = {
        "name": site["name"],
        "url": site["url"],
        "region": REGION,  # NEW in stage 4
        "checked_at": datetime.now(UTC),
    }
    try:
        response = requests.get(
            site["url"],
            timeout=TIMEOUT,
            headers={"User-Agent": "StatusPulse/0.1 (portfolio project)"},
        )
        result["status_code"] = response.status_code
        expected = site.get("expected_status")
        if expected:
            result["up"] = response.status_code == expected
        else:
            result["up"] = response.status_code < 400
        result["error"] = None
    except requests.RequestException as exc:
        result["status_code"] = None
        result["up"] = False
        result["error"] = type(exc).__name__
    result["response_ms"] = round((time.monotonic() - started) * 1000)
    return result


def record_metrics(result):
    """Update the Prometheus metrics with one check result."""
    name = result["name"]
    CHECKS.labels(site=name, result="up" if result["up"] else "down", region=REGION).inc()
    SITE_UP.labels(site=name, region=REGION).set(1 if result["up"] else 0)
    RESPONSE_MS.labels(site=name, region=REGION).set(result["response_ms"])


def main():
    sites = load_sites(SITES_FILE)
    collection = None
    if MONGO_URL:
        collection = MongoClient(MONGO_URL)["statuspulse"]["checks"]

    start_http_server(METRICS_PORT)
    print(f"StatusPulse checker started in region {REGION}: {len(sites)} sites, every {INTERVAL}s", flush=True)
    while True:
        for site in sites:
            result = check_site(site)
            record_metrics(result)
            state = "UP  " if result["up"] else "DOWN"
            print(f"[{REGION}] {state} {result['name']:<22} code={result['status_code']} {result['response_ms']}ms", flush=True)
            if collection is not None:
                collection.insert_one(result)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()