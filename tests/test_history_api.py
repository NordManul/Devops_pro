import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from browser_threat_detector.ingestion.history_reader import read_history

DEMO = Path(__file__).resolve().parents[1] / "data/demo/demo_history.sqlite"


@pytest.fixture
def client():
    with TestClient(create_app()) as test_client:
        yield test_client


def upload(client, data):
    return client.post("/api/analyze", files={"file": ("History", data)})


def test_synthetic_demo_and_upload_agree(client):
    assert client.get("/health").json() == {"status": "ok", "model_loaded": False}
    demo = client.get("/api/demo")
    response = upload(client, DEMO.read_bytes())
    assert demo.status_code == response.status_code == 200
    expected = demo.json()
    assert expected == json.loads(
        DEMO.with_name("example-response.json").read_text(encoding="utf-8")
    )
    actual = response.json()
    for key in ("summary", "timeline", "events"):
        assert actual[key] == expected[key]
    assert actual["source"] == {
        "filename": "History",
        "mode": "upload",
        "size_bytes": DEMO.stat().st_size,
    }
    summary = actual["summary"]
    assert summary["visits_total"] == summary["visits_analyzed"] == 3
    assert summary["unique_domains"] == 2
    assert summary["suspicious_count"] == 1
    assert summary["threshold"] is None
    event = actual["events"][2]
    assert event["title"] == "Demo review"
    assert event["visit_time"].endswith("+00:00")
    assert event["verdict"] == "review"
    assert event["phishing_probability"] is None
    assert "IP-адрес вместо доменного имени" in event["signals"]


def test_reader_does_not_change_the_source(tmp_path):
    path = tmp_path / "History copy #1"
    path.write_bytes(DEMO.read_bytes())
    before = hashlib.sha256(path.read_bytes()).digest()
    result = read_history(path, max_rows=2)
    assert len(result.visits) == 2
    assert result.total_visits == 3
    assert result.truncated
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert list(tmp_path.iterdir()) == [path]


def test_valid_database_without_visits(client):
    with sqlite3.connect(":memory:") as connection:
        connection.deserialize(DEMO.read_bytes())
        connection.execute("DELETE FROM visits")
        connection.commit()
        response = upload(client, connection.serialize())
    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["visits_total"] == 0
    assert payload["timeline"] == payload["events"] == []


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (b"", "history_empty"),
        (b"not SQLite", "history_corrupted"),
        (b"SQLite format 3\x00" + bytes(100), "history_corrupted"),
    ],
)
def test_invalid_history(client, data, error):
    response = upload(client, data)
    assert response.status_code == 400
    assert response.json()["error"] == error


def test_wrong_schema(client):
    with sqlite3.connect(":memory:") as connection:
        connection.execute("CREATE TABLE unrelated (id INTEGER)")
        response = upload(client, connection.serialize())
    assert response.status_code == 400
    assert response.json()["error"] == "unsupported_schema"


def test_missing_file(client):
    response = client.post("/api/analyze")
    assert response.status_code == 422
    assert response.json()["error"] == "file_required"


def test_text_field_is_not_a_file(client):
    response = client.post("/api/analyze", files={"file": (None, "text value")})
    assert response.status_code == 422
    assert response.json()["error"] == "file_required"


def test_size_limit(monkeypatch):
    limit = DEMO.stat().st_size
    monkeypatch.setenv("HISTORY_MAX_BYTES", str(limit))
    with TestClient(create_app()) as client:
        assert upload(client, DEMO.read_bytes()).status_code == 200
        response = upload(client, DEMO.read_bytes() + b"x")
        assert response.status_code == 413
        assert response.json()["error"] == "history_too_large"
        response = upload(client, bytes(limit + 65_537))
        assert response.status_code == 413


def test_bad_row_does_not_break_other_visits(client):
    with sqlite3.connect(":memory:") as connection:
        connection.deserialize(DEMO.read_bytes())
        connection.execute("UPDATE urls SET url = 'http://[' WHERE id = 2")
        connection.commit()
        response = upload(client, connection.serialize())
    assert response.status_code == 200
    assert response.json()["summary"]["skipped_rows"] == 1
    assert response.json()["summary"]["visits_analyzed"] == 2


def test_dashboard_and_assets_are_served(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "Открыть демо" in page.text
    for name in ("history.js", "history.css"):
        path = f"/dashboard/static/{name}"
        assert path in page.text
        assert client.get(path).status_code == 200


def test_metrics_keep_http_and_analysis_duration_separate(client):
    assert client.get("/api/demo").status_code == 200
    assert upload(client, DEMO.read_bytes()).status_code == 200
    assert client.post("/api/analyze").status_code == 422

    response = client.get("/metrics")
    assert response.status_code == 200
    assert (
        'api_http_requests_total{route="/api/analyze",status="200"} 1.0'
        in response.text
    )
    assert (
        'api_http_requests_total{route="/api/analyze",status="422"} 1.0'
        in response.text
    )
    assert (
        'api_http_request_duration_seconds_count{route="/api/analyze"} 2.0'
        in response.text
    )
    assert (
        'api_history_analysis_duration_seconds_count{mode="demo"} 1.0' in response.text
    )
    assert (
        'api_history_analysis_duration_seconds_count{mode="upload"} 1.0'
        in response.text
    )
