import json
import os
import subprocess
import time
from pathlib import Path

import httpx2

API_URL = "http://127.0.0.1:8000"
GRAFANA_URL = "http://127.0.0.1:3000"
DEMO_FILE = Path("data/demo/demo_history.sqlite")
DASHBOARD_FILE = Path("monitoring/grafana/dashboards/api.json")
SUCCESSFUL_UPLOADS = (
    'api_http_requests_total{job="app",route="/api/analyze",status="200"} >= 1'
)


def wait_for_json(client, url, description, matches, *, timeout=45, **request_options):
    deadline = time.monotonic() + timeout
    while True:
        try:
            response = client.get(url, **request_options)
            response.raise_for_status()
            if matches(response.json()):
                print(f"OK: {description}", flush=True)
                return
            problem = "JSON did not contain the expected result"
        except (httpx2.HTTPError, ValueError) as error:
            problem = str(error)

        if time.monotonic() >= deadline:
            raise RuntimeError(f"{description}: {problem}")
        time.sleep(2)


def has_samples(payload):
    data = payload.get("data", {})
    return (
        payload.get("status") == "success"
        and data.get("resultType") == "vector"
        and bool(data.get("result"))
    )


def check_api(client):
    for path in ("/", "/dashboard/static/history.js", "/dashboard/static/history.css"):
        response = client.get(f"{API_URL}{path}")
        response.raise_for_status()
    print("OK: dashboard and static assets", flush=True)

    response = client.get(f"{API_URL}/health")
    response.raise_for_status()
    if response.json() != {"status": "ok", "model_loaded": True}:
        raise RuntimeError("GET /health did not confirm that the bundled model loaded")
    print("OK: GET /health", flush=True)

    response = client.get(f"{API_URL}/api/demo")
    response.raise_for_status()
    demo = response.json()
    if (
        demo["summary"]["visits_analyzed"] != 3
        or demo["summary"]["truncated"] is not False
    ):
        raise RuntimeError("GET /api/demo did not return the three demo visits")
    print("OK: GET /api/demo returned all three visits", flush=True)

    with DEMO_FILE.open("rb") as fixture:
        response = client.post(
            f"{API_URL}/api/analyze",
            files={"file": (DEMO_FILE.name, fixture, "application/octet-stream")},
        )
    response.raise_for_status()
    upload = response.json()
    if upload["source"]["mode"] != "upload" or upload["summary"] != demo["summary"]:
        raise RuntimeError(
            "POST /api/analyze did not return the expected upload summary"
        )
    print("OK: POST /api/analyze processed all three uploaded visits", flush=True)


def check_monitoring(client):
    prometheus_port = os.getenv("PROMETHEUS_HOST_PORT", "9090")
    query_url = f"http://127.0.0.1:{prometheus_port}/api/v1/query"
    wait_for_json(
        client,
        query_url,
        'Prometheus reports up{job="app"} = 1',
        has_samples,
        params={"query": 'up{job="app"} == 1'},
    )
    wait_for_json(
        client,
        query_url,
        "Prometheus received the successful upload counter",
        has_samples,
        params={"query": SUCCESSFUL_UPLOADS},
    )

    wait_for_json(
        client,
        query_url,
        "Prometheus received the upload analysis histogram",
        has_samples,
        params={
            "query": 'api_history_analysis_duration_seconds_count{job="app",mode="upload"} >= 1'
        },
    )

    dashboard = json.loads(DASHBOARD_FILE.read_text(encoding="utf-8"))
    dashboard_uid = dashboard["metadata"]["name"]
    expected_panels = set(dashboard["spec"]["elements"])
    grafana_auth = ("admin", os.environ["CI_GRAFANA_PASSWORD"])
    wait_for_json(
        client,
        f"{GRAFANA_URL}/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/{dashboard_uid}",
        f"Grafana provisioned dashboard {dashboard_uid} with its panels",
        lambda payload: (
            payload.get("metadata", {}).get("name") == dashboard_uid
            and expected_panels <= set(payload.get("spec", {}).get("elements", {}))
        ),
        auth=grafana_auth,
    )
    wait_for_json(
        client,
        f"{GRAFANA_URL}/api/datasources/proxy/uid/prometheus/api/v1/query",
        "Grafana's Prometheus data source returned the successful upload counter",
        has_samples,
        params={"query": SUCCESSFUL_UPLOADS},
        auth=grafana_auth,
    )


def check_availability_alert(client):
    url = f"{GRAFANA_URL}/api/prometheus/grafana/api/v1/rules"
    auth = ("admin", os.environ["CI_GRAFANA_PASSWORD"])

    def wait_for_state(state, description):
        def matches(payload):
            return any(
                rule.get("name") == "API недоступен"
                and rule.get("state") == state
                and rule.get("health") == "ok"
                for group in payload.get("data", {}).get("groups", [])
                for rule in group.get("rules", [])
            )

        wait_for_json(client, url, description, matches, timeout=90, auth=auth)

    wait_for_state(
        "inactive", "Grafana API alert is normal while the service is healthy"
    )
    subprocess.run(["docker", "compose", "stop", "app"], check=True, timeout=30)
    try:
        wait_for_state("firing", "Grafana API alert fires after the service stops")
    finally:
        subprocess.run(["docker", "compose", "start", "app"], check=True, timeout=30)

    wait_for_json(
        client,
        f"{API_URL}/health",
        "API returns healthy with the bundled model after restart",
        lambda payload: payload == {"status": "ok", "model_loaded": True},
    )
    wait_for_state("inactive", "Grafana API alert resolves after the service recovers")


if __name__ == "__main__":
    with httpx2.Client(timeout=5, trust_env=False) as client:
        check_api(client)
        check_monitoring(client)
        check_availability_alert(client)
