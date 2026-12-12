import argparse
import csv
import hashlib
import json
import math
import os
import platform
import sqlite3
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = [
    "docker",
    "compose",
    "-p",
    "devops-pro-bench",
    "-f",
    "docker-compose.yml",
    "-f",
    "load-tests/compose.benchmark.yml",
]
PROMETHEUS = "http://127.0.0.1:19091/api/v1"
LOCAL_HTTP = build_opener(ProxyHandler({}))
UP = 'up{job="app"}'
UPLOADS = 'api_http_requests_total{job="app",route="/api/analyze"}'
HTTP_BUCKETS = (
    'api_http_request_duration_seconds_bucket{job="app",route="/api/analyze"}'
)
ANALYSIS_BUCKETS = (
    'api_history_analysis_duration_seconds_bucket{job="app",mode="upload"}'
)
EXPECTED_VISITS = 1000


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def command_output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def app_container():
    container_id = command_output(*COMPOSE, "ps", "-q", "app")
    if not container_id:
        raise RuntimeError("Start the devops-pro-bench Compose stack first")
    return json.loads(command_output("docker", "inspect", container_id))[0]


def prometheus_query(endpoint="query", **params):
    with LOCAL_HTTP.open(f"{PROMETHEUS}/{endpoint}?{urlencode(params)}", timeout=5) as response:
        data = json.load(response)
    if data["status"] != "success":
        raise RuntimeError(f"Prometheus query failed: {params['query']}")
    return data


def scrape_after(epoch):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        result = prometheus_query(query=f"timestamp({UP}) and ({UP} == 1)")
        series = result["data"]["result"]
        if len(series) == 1 and float(series[0]["value"][1]) > epoch:
            return float(series[0]["value"][1])
        time.sleep(2)
    raise RuntimeError(
        "Prometheus did not scrape a healthy API after the benchmark boundary"
    )


def calculate_jtl(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        samples = list(csv.DictReader(source))
    if not samples:
        raise RuntimeError(f"JMeter produced no samples: {path}")
    elapsed = [int(row["elapsed"]) for row in samples]
    start = min(int(row["timeStamp"]) for row in samples) / 1000
    end = max(int(row["timeStamp"]) + int(row["elapsed"]) for row in samples) / 1000
    percentiles = (
        statistics.quantiles(elapsed, n=100, method="inclusive")
        if len(elapsed) > 1
        else elapsed * 99
    )
    duration = end - start
    if duration <= 0:
        raise RuntimeError(f"JMeter reported a nonpositive sample interval: {path}")
    return {
        "start_epoch": start,
        "end_epoch": end,
        "started_utc": datetime.fromtimestamp(start, timezone.utc).isoformat(),
        "finished_utc": datetime.fromtimestamp(end, timezone.utc).isoformat(),
        "duration_s": round(duration, 3),
        "requests": len(samples),
        "max_active_users": max(int(row["allThreads"]) for row in samples),
        "requests_per_s": round(len(samples) / duration, 3),
        "mean_ms": round(statistics.mean(elapsed), 2),
        "p50_ms": statistics.median(elapsed),
        "p95_ms": round(percentiles[94], 2),
        "p99_ms": round(percentiles[98], 2),
        "max_ms": max(elapsed),
        "errors": sum(
            row["success"].lower() != "true" or row["responseCode"] != "200"
            for row in samples
        ),
    }


def run_jmeter(args, fixture, folder, users, seconds, *, port=18080):
    folder.mkdir(parents=True)
    jtl = folder / "samples.jtl"
    cmd = [
        args.java,
        "-Xms256m",
        "-Xmx1g",
        "-jar",
        str(args.jmeter_jar),
        "-n",
        "-t",
        str(ROOT / "load-tests" / "analyze-history.jmx"),
        f"-JhistoryFile={fixture}",
        f"-Jport={port}",
        f"-Jusers={users}",
        f"-Jduration={seconds}",
        f"-JexpectedVisits={EXPECTED_VISITS}",
        "-Jjmeter.save.saveservice.output_format=csv",
        "-Jjmeter.save.saveservice.print_field_names=true",
        "-l",
        str(jtl),
        "-j",
        str(folder / "jmeter.log"),
    ]
    with (folder / "console.log").open("w", encoding="utf-8") as console:
        subprocess.run(
            cmd,
            cwd=ROOT,
            stdout=console,
            stderr=subprocess.STDOUT,
            timeout=seconds + 120,
            check=True,
        )
    return calculate_jtl(jtl)


def counter_delta(selector, before, after):
    final = f"({selector} @ {after:.3f})"
    initial = f"({selector} @ {before:.3f})"
    return f"{final} - ({initial} or (0 * {final}))"


def sample_value(response):
    samples = response["data"]["result"]
    if len(samples) != 1:
        return None
    value = float(samples[0]["value"][1])
    return round(value, 2) if math.isfinite(value) else None


def save_prometheus(folder, jtl, before, after):
    request_delta = counter_delta(UPLOADS, before, after)
    expressions = {"uploads_by_status": f"sum by (status) ({request_delta})"}
    for name, buckets in (
        ("api_p95_ms", HTTP_BUCKETS),
        ("analysis_p95_ms", ANALYSIS_BUCKETS),
    ):
        delta = counter_delta(buckets, before, after)
        expressions[name] = f"1000 * histogram_quantile(0.95, sum by (le) ({delta}))"
    instant = {
        name: {"query": query, "response": prometheus_query(query=query)}
        for name, query in expressions.items()
    }
    series = {
        name: {
            "query": query,
            "response": prometheus_query(
                "query_range",
                query=query,
                start=jtl["start_epoch"],
                end=jtl["end_epoch"],
                step="15s",
            ),
        }
        for name, query in {
            "available": UP,
            "uploads": UPLOADS,
            "api_buckets": HTTP_BUCKETS,
            "analysis_buckets": ANALYSIS_BUCKETS,
        }.items()
    }
    write_json(
        folder / "prometheus.json",
        {
            "first_scrape_epoch": before,
            "last_scrape_epoch": after,
            "start_epoch": jtl["start_epoch"],
            "end_epoch": jtl["end_epoch"],
            "instant": instant,
            "series": series,
        },
    )
    statuses = {
        row["metric"]["status"]: int(float(row["value"][1]))
        for row in instant["uploads_by_status"]["response"]["data"]["result"]
    }
    requests = sum(statuses.values())
    return {
        "prometheus_requests": requests,
        "prometheus_by_status": statuses,
        "request_counts_match": all(count >= 0 for count in statuses.values())
        and requests == jtl["requests"],
        "api_p95_ms": sample_value(instant["api_p95_ms"]["response"]),
        "analysis_p95_ms": sample_value(instant["analysis_p95_ms"]["response"]),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Run a local JMeter benchmark and save matching Prometheus evidence"
    )
    parser.add_argument("--jmeter-home", type=Path, required=True)
    parser.add_argument("--java", default="java")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--users", nargs="+", type=int, choices=(1, 5, 10), default=[1, 5, 10]
    )
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--warmup", type=int, default=10)
    args = parser.parse_args()
    if min(args.rounds, args.duration, args.warmup) < 1:
        parser.error("rounds, duration and warmup must be positive")
    args.jmeter_jar = args.jmeter_home.resolve() / "bin" / "ApacheJMeter.jar"
    if not args.jmeter_jar.is_file():
        parser.error(f"JMeter jar is missing: {args.jmeter_jar}")
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=False)
    fixture = ROOT / "data" / "raw" / "load-test-1000.sqlite"
    with sqlite3.connect(f"{fixture.as_uri()}?mode=ro", uri=True) as db:
        if db.execute("SELECT COUNT(*) FROM visits").fetchone()[0] != EXPECTED_VISITS:
            raise RuntimeError(
                "The benchmark fixture does not contain exactly 1000 visits"
            )

    container = app_container()
    image = json.loads(command_output(*COMPOSE, "config", "--format", "json"))[
        "services"
    ]["app"]["image"]
    if "@sha256:" not in image or container["Config"]["Image"] != image:
        raise RuntimeError(
            "The running API container does not match the benchmark image digest"
        )
    labels = container["Config"]["Labels"]
    java_process = subprocess.run(
        [args.java, "-version"], capture_output=True, text=True, check=True
    )
    java_version = (java_process.stderr or java_process.stdout).splitlines()[0]
    resources = command_output("docker", "info", "--format", "{{.NCPU}} {{.MemTotal}}")
    docker_cpus, docker_memory = map(int, resources.split())
    write_json(
        output / "environment.json",
        {
            "image": image,
            "version": labels["org.opencontainers.image.version"],
            "source_revision": labels["org.opencontainers.image.revision"],
            "os": platform.platform(),
            "host_logical_cpus": os.cpu_count(),
            "docker_cpus": docker_cpus,
            "docker_memory_bytes": docker_memory,
            "docker_version": command_output(
                "docker", "version", "--format", "{{.Server.Version}}"
            ),
            "java_version": java_version,
            "jmeter_distribution": args.jmeter_jar.parents[1].name,
            "fixture": fixture.name,
            "fixture_visits": EXPECTED_VISITS,
            "fixture_bytes": fixture.stat().st_size,
            "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
            "users": args.users,
            "rounds": args.rounds,
            "duration_s": args.duration,
            "warmup_s": args.warmup,
        },
    )
    entries = []
    for round_number in range(1, args.rounds + 1):
        shift = (round_number - 1) % len(args.users)
        for users in args.users[shift:] + args.users[:shift]:
            name = f"round-{round_number:02d}-users-{users:02d}"
            print(f"{name}: warming up", flush=True)
            warmup = run_jmeter(
                args, fixture, output / "warmup" / name, users, args.warmup
            )
            if warmup["errors"]:
                raise RuntimeError(
                    f"Warm-up had errors; see {output / 'warmup' / name}"
                )
            before = scrape_after(time.time())
            print(f"{name}: measuring", flush=True)
            folder = output / name
            stats = run_jmeter(args, fixture, folder, users, args.duration)
            after = scrape_after(time.time())
            current = app_container()
            if (current["Id"], current["State"]["StartedAt"]) != (
                container["Id"],
                container["State"]["StartedAt"],
            ):
                raise RuntimeError("The API container restarted during the benchmark")
            if not before < stats["start_epoch"] < stats["end_epoch"] < after:
                raise RuntimeError(
                    "Prometheus scrape times did not bracket the JMeter samples"
                )
            row = {
                "run": name,
                "round": round_number,
                "users": users,
                **stats,
                **save_prometheus(folder, stats, before, after),
            }
            write_json(folder / "summary.json", row)
            entries.append(row)
            write_json(output / "summary.json", entries)
            print(
                f"{name}: {row['requests_per_s']:.2f} req/s, p95 {row['p95_ms']} ms, {row['errors']} errors; Prometheus count match: {row['request_counts_match']}",
                flush=True,
            )
    print(f"Results: {output}")


if __name__ == "__main__":
    main()
