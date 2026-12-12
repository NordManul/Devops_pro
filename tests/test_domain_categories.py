import pytest

from browser_threat_detector.analysis import domain_categories


@pytest.mark.parametrize(
    ("host", "expected_category"),
    [
        ("news.example.com", "news"),
        ("www.news.example.com", "news"),
        ("mixed.example.com", "other"),
    ],
)
def test_most_specific_catalog_entry_wins(monkeypatch, host, expected_category):
    catalog = {
        "example.com": ["education"],
        "news.example.com": ["news"],
        "mixed.example.com": ["news", "sports"],
    }
    monkeypatch.setattr(domain_categories, "_load_categories", lambda: catalog)

    assert domain_categories.classify_host(host) == expected_category


def test_invalid_idna_label_falls_back_to_other():
    host = "a" * 64 + ".example.com"

    assert domain_categories.classify_host(host) == "other"
