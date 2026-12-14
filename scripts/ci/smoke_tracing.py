"""Verify trace export from a release image running in the Compose stack."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "data/demo/demo_history.sqlite"
OPENER = build_opener(ProxyHandler({}))
HISTORY_SPANS = {"history.copy_upload", "history.read_sqlite", "history.analyze"}


def wait_for_json(url, check, *, timeout=45):
    deadline = time.monotonic() + timeout
    while True:
        try:
            with OPENER.open(url, timeout=5) as response:
                chunks = [json.loads(line) for line in response if line.strip()]
            if check(chunks):
                return
            problem = "response did not contain the expected data"
        except (URLError, TimeoutError, ValueError) as error:
            problem = str(error)
        if time.monotonic() >= deadline:
            raise RuntimeError(f"{url}: {problem}")
        time.sleep(1)


def has_expected_trace(chunks):
    spans = [
        span
        for chunk in chunks
        for resource in chunk.get("result", {}).get("resourceSpans", [])
        if {"key": "service.name", "value": {"stringValue": "devops-pro-api"}}
        in resource["resource"].get("attributes", [])
        for scope in resource["scopeSpans"]
        for span in scope["spans"]
    ]
    request = next(
        (
            span
            for span in spans
            if span.get("kind") == 2 and span["name"] == "POST /api/analyze"
        ),
        None,
    )
    return request is not None and HISTORY_SPANS.issubset(
        span["name"] for span in spans if span.get("parentSpanId") == request["spanId"]
    )


def check_trace(api_url, jaeger_url):
    wait_for_json(
        f"{jaeger_url}/api/v3/services",
        lambda chunks: any("services" in chunk for chunk in chunks),
    )
    trace_id = uuid4().hex
    boundary = uuid4().hex
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "traceparent": f"00-{trace_id}-{uuid4().hex[:16]}-01",
    }
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{FIXTURE.name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body = prefix + FIXTURE.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    with OPENER.open(
        Request(f"{api_url}/api/analyze", data=body, headers=headers), timeout=10
    ) as response:
        summary = json.load(response)["summary"]
        if (
            response.status != 200
            or summary["visits_analyzed"] != 3
            or summary["truncated"]
        ):
            raise RuntimeError("The release image did not return all three demo visits")

    wait_for_json(f"{jaeger_url}/api/v3/traces/{trace_id}", has_expected_trace)
    print(
        f"OK: Jaeger trace {trace_id} includes the request and all three history spans"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Published digest or locally built release image")
    args = parser.parse_args()
    project = f"devops-trace-smoke-{uuid4().hex[:8]}"
    env = {**os.environ, "DEVOPS_PRO_IMAGE": args.image}
    compose = [
        "docker",
        "compose",
        "-p",
        project,
        "-f",
        "docker-compose.yml",
        "-f",
        "docker-compose.release.yml",
    ]
    try:
        subprocess.run(
            [*compose, "up", "-d", "--no-build", "--wait", "--wait-timeout", "90"],
            cwd=ROOT,
            env=env,
            check=True,
            timeout=180,
        )
        check_trace("http://127.0.0.1:8000", "http://127.0.0.1:16686")
    except Exception:
        subprocess.run(
            [*compose, "logs", "--no-color", "--tail", "60"],
            cwd=ROOT,
            env=env,
            check=False,
            timeout=30,
        )
        raise
    finally:
        subprocess.run(
            [*compose, "down", "--volumes"],
            cwd=ROOT,
            env=env,
            check=False,
            timeout=45,
        )


if __name__ == "__main__":
    main()
