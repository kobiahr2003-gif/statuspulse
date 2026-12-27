"""StatusPulse cost watchdog: estimate monthly cost from Prometheus and report it."""

import json
import os
import urllib.parse
import urllib.request

PROMETHEUS_URL = os.getenv(
    "PROMETHEUS_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090"
)
NAMESPACE = os.getenv("TARGET_NAMESPACE", "statuspulse")
PRICE_CPU_HOUR = float(os.getenv("PRICE_CPU_HOUR", "0.03"))  # example price per vCPU-hour
PRICE_GB_HOUR = float(os.getenv("PRICE_GB_HOUR", "0.004"))  # example price per GB-hour
HOURS_PER_MONTH = 730


def query(promql):
    """Run one PromQL query and return a single number (0 if there is no data)."""
    url = f"{PROMETHEUS_URL}/api/v1/query?" + urllib.parse.urlencode({"query": promql})
    with urllib.request.urlopen(url, timeout=15) as response:
        data = json.load(response)
    result = data["data"]["result"]
    return float(result[0]["value"][1]) if result else 0.0


def send_telegram(text):
    """Send the report to Telegram, if a token and chat id were provided."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("Telegram is not configured, skipping send.")
        return
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with urllib.request.urlopen(url, data=body, timeout=15) as response:
        print("Telegram response status:", response.status)


def main():
    ns = f'namespace="{NAMESPACE}"'
    cpu_req = query(f'sum(kube_pod_container_resource_requests{{{ns}, resource="cpu"}})')
    cpu_use = query(f'sum(rate(container_cpu_usage_seconds_total{{{ns}, container!=""}}[1h]))')
    mem_req = query(
        f'sum(kube_pod_container_resource_requests{{{ns}, resource="memory"}}) / 1024^3'
    )
    mem_use = query(f'sum(container_memory_working_set_bytes{{{ns}, container!=""}}) / 1024^3')

    monthly = (cpu_req * PRICE_CPU_HOUR + mem_req * PRICE_GB_HOUR) * HOURS_PER_MONTH
    cpu_eff = (cpu_use / cpu_req * 100) if cpu_req else 0
    mem_eff = (mem_use / mem_req * 100) if mem_req else 0

    report = (
        f"StatusPulse cost report ({NAMESPACE})\n"
        f"CPU: requested {cpu_req:.3f} cores, used {cpu_use:.3f} ({cpu_eff:.1f}%)\n"
        f"Memory: requested {mem_req:.2f} GB, used {mem_use:.2f} GB ({mem_eff:.1f}%)\n"
        f"Estimated monthly cost (example prices): ${monthly:.2f}"
    )
    print(report)
    send_telegram(report)


if __name__ == "__main__":
    main()