"""Run the short JMeter check against the local release candidate."""

import argparse
import json
import tempfile
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

from generate_fixtures import write_fixture
from run_benchmark import EXPECTED_VISITS, run_jmeter, write_json

USERS = 1
DURATION_SECONDS = 10


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jmeter-home", type=Path, required=True)
    parser.add_argument("--java", default="java")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    args.jmeter_jar = args.jmeter_home.resolve() / "bin" / "ApacheJMeter.jar"
    if not args.jmeter_jar.is_file():
        parser.error(f"JMeter jar is missing: {args.jmeter_jar}")

    out = args.out.resolve()
    if out.exists():
        parser.error(f"Choose a new report directory: {out}")

    with closing(HTTPConnection("127.0.0.1", args.port, timeout=5)) as connection:
        connection.request("GET", "/health")
        with connection.getresponse() as response:
            if response.status != 200:
                raise SystemExit(
                    f"Release candidate health check returned {response.status}"
                )
            health = json.load(response)
    if health.get("status") != "ok" or health.get("model_loaded") is not True:
        raise SystemExit("Release candidate must be healthy and load its URL model")

    with tempfile.TemporaryDirectory() as directory:
        fixture = Path(directory) / "load-test-1000.sqlite"
        write_fixture(fixture, EXPECTED_VISITS)
        stats = run_jmeter(args, fixture, out, USERS, DURATION_SECONDS, port=args.port)

    summary = {
        "image": args.image,
        "fixture_visits": EXPECTED_VISITS,
        "users": USERS,
        "planned_duration_s": DURATION_SECONDS,
        **stats,
    }
    write_json(out / "summary.json", summary)
    print(
        f"JMeter: {stats['requests']} requests, {stats['errors']} errors, "
        f"p95 {stats['p95_ms']} ms. Reports: {out}",
        flush=True,
    )
    if stats["errors"]:
        raise SystemExit("JMeter reported unsuccessful history uploads")


if __name__ == "__main__":
    main()
