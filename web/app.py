import os
from datetime import UTC, datetime

from flask import Flask, render_template
from pymongo import MongoClient

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")

app = Flask(__name__)
checks = MongoClient(MONGO_URL)["statuspulse"]["checks"]


def latest_results():
    """Return the newest check of every (site, region) pair."""
    pipeline = [
        {"$sort": {"checked_at": -1}},
        {
            "$group": {
                "_id": {"name": "$name", "region": {"$ifNull": ["$region", "local"]}},
                "doc": {"$first": "$$ROOT"},
            }
        },
    ]
    return [row["doc"] for row in checks.aggregate(pipeline)]


def region_states(results):
    """Group results by site: {site_name: {region: True/False}}."""
    states = {}
    for r in results:
        region = r.get("region", "local")
        states.setdefault(r["name"], {})[region] = r["up"]
    return states


def build_rows():
    results = latest_results()
    states = region_states(results)
    newest = {}
    for r in results:
        current = newest.get(r["name"])
        if current is None or r["checked_at"] > current["checked_at"]:
            newest[r["name"]] = r

    rows = []
    for name, regions in sorted(states.items()):
        last = newest[name]
        up = sum(regions.values()) * 2 > len(regions)  # majority (quorum)
        rows.append(
            {
                "name": name,
                "url": last["url"],
                "up": up,
                "regions": sorted(regions.items()),
                "status_code": last.get("status_code"),
                "response_ms": last.get("response_ms"),
                "checked_at": last["checked_at"].strftime("%H:%M:%S"),
            }
        )
    return rows


@app.route("/")
def index():
    rows = build_rows()
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    return render_template("index.html", rows=rows, now=now)


@app.route("/healthz")
def healthz():
    return {"status": "ok"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
