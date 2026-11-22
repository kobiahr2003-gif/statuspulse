import os
import time
from datetime import datetime, timezone

import requests
import yaml
from pymongo import MongoClient

# Settings come from environment variables, with defaults
SITES_FILE = os.getenv("SITES_FILE", "sites.yaml")
INTERVAL = int(os.getenv("CHECK_INTERVAL", "60"))
TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "10"))
MONGO_URL = os.getenv("MONGO_URL")  # empty = print only, no database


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
        "checked_at": datetime.now(timezone.utc),
    }
    try:
        response = requests.get(
            site["url"],
            timeout=TIMEOUT,
            headers={"User-Agent": "StatusPulse/0.1 (portfolio project)"},
        )
        result["status_code"] = response.status_code
        result["up"] = response.status_code < 400
        result["error"] = None
    except requests.RequestException as exc:
        result["status_code"] = None
        result["up"] = False
        result["error"] = type(exc).__name__
    result["response_ms"] = round((time.monotonic() - started) * 1000)
    return result


def main():
    sites = load_sites(SITES_FILE)
    collection = None
    if MONGO_URL:
        collection = MongoClient(MONGO_URL)["statuspulse"]["checks"]

    print(f"StatusPulse checker started: {len(sites)} sites, every {INTERVAL}s", flush=True)
    while True:
        for site in sites:
            result = check_site(site)
            state = "UP  " if result["up"] else "DOWN"
            print(f"{state} {result['name']:<22} code={result['status_code']} {result['response_ms']}ms", flush=True)
            if collection is not None:
                collection.insert_one(result)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()