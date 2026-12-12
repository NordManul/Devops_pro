#!/usr/bin/env bash
set -euo pipefail

image="${1:?Pass the image reference or ID}"
host_port="${IMAGE_SMOKE_PORT:-18080}"
container="$(docker run --detach --publish "127.0.0.1:$host_port:8000" "$image")"

cleanup() {
  if [[ $? -ne 0 ]]; then
    docker logs "$container" >&2 || true
  fi
  docker rm --force "$container" >/dev/null || true
}
trap cleanup EXIT

base_url="http://127.0.0.1:$host_port"
curl -fsS --retry 12 --retry-all-errors --retry-delay 1 --max-time 5 "$base_url/health" |
  python -c 'import json, sys; assert json.load(sys.stdin)["status"] == "ok"'
echo 'OK: GET /health'

curl -fsS --max-time 5 "$base_url/" |
  python -c 'import sys; assert "/dashboard/static/history.js" in sys.stdin.read()'
curl -fsS --max-time 5 "$base_url/dashboard/static/history.js" -o /dev/null
curl -fsS --max-time 5 "$base_url/dashboard/static/history.css" -o /dev/null
curl -fsS --max-time 5 "$base_url/dashboard/static/covers/education.webp" -o /dev/null
echo 'OK: dashboard and static assets'

curl -fsS --max-time 5 "$base_url/api/demo" |
  python -c '
import json
import sys
data = json.load(sys.stdin)
assert data["summary"]["visits_analyzed"] == 3 and data["summary"]["truncated"] is False
assert [event["category"] for event in data["events"]] == ["other", "other", None]
'
echo 'OK: GET /api/demo returned all three visits'

curl -fsS --max-time 5 -F 'file=@data/demo/demo_history.sqlite' "$base_url/api/analyze" |
  python -c 'import json, sys; data = json.load(sys.stdin); assert data["source"]["mode"] == "upload" and data["summary"]["visits_analyzed"] == 3'
curl -fsS --max-time 5 "$base_url/metrics" |
  python -c 'import sys; assert sys.argv[1] in sys.stdin.read()' 'api_history_analysis_duration_seconds_count{mode="upload"} 1.0'
echo 'OK: the uploaded fixture was analyzed and recorded in /metrics'

test "$(docker exec "$container" id -u)" = 10001
echo 'OK: the API container runs as UID 10001'

if [[ ${2:-} == "--with-jmeter" ]]; then
  python load-tests/run_release_smoke.py \
    --image "$image" --port "$host_port" \
    --jmeter-home "${JMETER_HOME:?Set JMETER_HOME to the JMeter distribution}" \
    --java "${JMETER_JAVA:-java}" \
    --out "${JMETER_REPORT_DIR:?Set JMETER_REPORT_DIR to a new report directory}"
fi
