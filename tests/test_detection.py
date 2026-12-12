from datetime import datetime, timezone

import pytest

from browser_threat_detector.analysis.analyzer import analyze_history
from browser_threat_detector.analysis.url_model import URLModel
from browser_threat_detector.ingestion.history_reader import (
    CHROME_EPOCH_OFFSET,
    ReadResult,
    Visit,
)


def make_visit(url: str, second: int = 0, title: str = "") -> Visit:
    return Visit(
        url=url,
        title=title,
        visit_time=datetime.fromtimestamp(second, tz=timezone.utc),
        visit_time_raw=(CHROME_EPOCH_OFFSET + second) * 1_000_000,
        transition_type="LINK",
        visit_count=1,
    )


def test_history_summary_orders_visits_and_groups_subdomains():
    visits = [
        make_visit("https://blog.example.com/", 3),
        make_visit("https://example.org/", 0),
        make_visit("https://www.example.com/", 2, "Home"),
        make_visit("https://www.example.com/", 1, "Home"),
    ]

    payload = analyze_history(
        ReadResult(visits=visits, total_visits=4, truncated=False, skipped_rows=0)
    )

    assert [item["url"] for item in payload["timeline"]] == [
        "https://example.org/",
        "https://www.example.com/",
        "https://www.example.com/",
        "https://blog.example.com/",
    ]
    assert [event["visit_time_raw"] for event in payload["events"]] == [
        (CHROME_EPOCH_OFFSET + second) * 1_000_000 for second in range(4)
    ]
    summary = payload["summary"]
    assert summary["visits_analyzed"] == 4
    assert summary["unique_urls"] == 3
    assert summary["unique_domains"] == 2
    assert summary["suspicious_count"] == 0
    assert summary["period"] == {
        "from": "1970-01-01T00:00:00+00:00",
        "to": "1970-01-01T00:00:03+00:00",
    }
    grouped_domain, other_domain = summary["domains"]
    assert grouped_domain == {
        "domain": "example.com",
        "visits": 3,
        "urls": 2,
        "suspicious": 0,
        "max_risk": None,
        "mean_risk": None,
        "titles": ["Home"],
    }
    assert other_domain["domain"] == "example.org"
    assert all(event["verdict"] == "unscored" for event in payload["events"])


def test_history_with_no_usable_urls_preserves_reader_counts():
    result = ReadResult(
        visits=[make_visit("http://[")],
        total_visits=2,
        truncated=False,
        skipped_rows=1,
    )

    payload = analyze_history(result)

    assert payload["events"] == payload["timeline"] == []
    assert payload["summary"]["visits_total"] == 2
    assert payload["summary"]["visits_analyzed"] == 0
    assert payload["summary"]["skipped_rows"] == 2
    assert payload["summary"]["period"] is None


@pytest.mark.parametrize(
    ("url", "expected_signal"),
    [
        ("https://bit.ly/example", "Сервис сокращения ссылок"),
        ("https://www.docs.example.com/", "Много поддоменов: 2"),
        ("https://abcdefghijkl.com/", "Высокая энтропия домена: 3.58"),
        ("https://example.com/a-b-c-d", "Много дефисов в адресе"),
        ("https://example.com/?q=" + "a" * 60, "Длинный хвост запроса"),
    ],
)
def test_suspicious_url_is_marked_for_review_without_model(url, expected_signal):
    result = ReadResult(
        visits=[make_visit(url)], total_visits=1, truncated=False, skipped_rows=0
    )

    payload = analyze_history(result)

    event, = payload["events"]
    assert expected_signal in event["signals"]
    assert event["verdict"] == "review"
    assert event["phishing_probability"] is None
    assert payload["summary"]["suspicious_count"] == 1


@pytest.mark.parametrize(
    ("threshold", "expected_verdict", "suspicious_count"),
    [(0.5, "phishing", 1), (0.5001, "safe", 0)],
)
def test_model_score_at_threshold_requires_review(
    threshold, expected_verdict, suspicious_count
):
    result = ReadResult(
        visits=[make_visit("https://example.com/")],
        total_visits=1,
        truncated=False,
        skipped_rows=0,
    )
    model = URLModel(threshold=threshold, intercept=0.0, ngrams={"xyz": (1.0, 1.0)})

    payload = analyze_history(result, model, threshold=threshold)

    event, = payload["events"]
    assert event["phishing_probability"] == 0.5
    assert event["verdict"] == expected_verdict
    assert payload["summary"]["suspicious_count"] == suspicious_count
