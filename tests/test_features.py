import pytest

from browser_threat_detector.features.url_features import extract_url_features


@pytest.mark.parametrize(
    ("tail_length", "expected_bucket"),
    [(0, 0), (19, 1), (20, 2), (59, 2), (60, 3)],
)
def test_url_tail_length_bucket_boundaries(tail_length, expected_bucket):
    route = "https://example.com/catalog"
    url = f"{route}/{'a' * tail_length}" if tail_length else route

    features = extract_url_features(url)

    assert features["tail_length_bucket"] == expected_bucket


def test_digit_and_hyphen_counts_only_use_domain_and_first_path_segment():
    features = extract_url_features(
        "https://example.com/catalog-2/item-12345?item_id=67890"
    )

    assert features["num_digits"] == 1
    assert features["num_hyphens"] == 1
    assert features["has_deep_path"] == 1
    assert features["has_query"] == 1


def test_empty_url_has_no_domain_signals():
    features = extract_url_features("")

    assert features["domain_length"] == 0
    assert features["domain_entropy"] == 0.0
    assert features["has_ip_instead_of_domain"] == 0
