#!/usr/bin/env bash
set -euo pipefail

image="${1:?Pass the image tag or digest}"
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

curl -fsS --max-time 5 "$base_url/api/demo" |
  python -c 'import json, sys; summary = json.load(sys.stdin)["summary"]; assert summary["visits_analyzed"] == 3 and summary["truncated"] is False'
echo 'OK: GET /api/demo returned all three visits'

test "$(docker exec "$container" id -u)" = 10001
echo 'OK: the API container runs as UID 10001'
