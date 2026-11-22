import os
from datetime import datetime, timedelta, timezone

from flask import Flask, render_template
from pymongo import MongoClient

MONGO_URL = os.getenv("MONGO_URL", "mongodb://localhost:27017")

app = Flask(__name__)
checks = MongoClient(MONGO_URL)["statuspulse"]["checks"]


@app.route("/")
def index():
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    sites = []
    for name in sorted(checks.distinct("name")):
        last = checks.find_one({"name": name}, sort=[("checked_at", -1)])
        recent = {"name": name, "checked_at": {"$gte": since}}
        total = checks.count_documents(recent)
        ups = checks.count_documents({**recent, "up": True})
        sites.append({
            "name": name, 
            "url": last["url"],
            "up": last["up"],
            "status_code": last["status_code"],
            "response_ms": last["response_ms"],
            "checked_at": last["checked_at"],
            "uptime": round(ups / total * 100, 2) if total else None,
        })
    return render_template("index.html", sites=sites)


@app.route("/health")
def health():
    return {"status": "ok"}