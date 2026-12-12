import gzip
import json

import pytest

from browser_threat_detector.analysis.url_model import MODEL_FORMAT, URLModel


@pytest.fixture
def write_model(tmp_path):
    def write(**overrides):
        path = tmp_path / "model.json.gz"
        data = {
            "format": MODEL_FORMAT,
            "threshold": 0.65,
            "intercept": -1.0,
            "ngrams": {"abc": [1.0, 2.0]},
        }
        data.update(overrides)
        with gzip.open(path, "wt", encoding="utf-8") as file:
            json.dump(data, file)
        return path

    return write


def test_model_load_preserves_weights_and_score(write_model):
    model = URLModel.load(write_model())

    assert model.threshold == 0.65
    assert model.score_url("https://example.com/ABC") == pytest.approx(0.73105858)
    assert model.score_url("https://example.com/") == pytest.approx(0.26894142)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"format": "unsupported-v2"}, "Unsupported URL model format"),
        ({"threshold": 1.1}, "Invalid URL model parameters"),
        ({"intercept": "inf"}, "Invalid URL model parameters"),
        ({"ngrams": {"ab": [1.0, 2.0]}}, "Invalid URL model weights"),
        ({"ngrams": {"abc": [0.0, 2.0]}}, "Invalid URL model weights"),
        ({"ngrams": {}}, "URL model vocabulary is empty"),
    ],
    ids=[
        "unknown-format",
        "threshold-out-of-range",
        "non-finite-intercept",
        "short-ngram",
        "non-positive-idf",
        "empty-vocabulary",
    ],
)
def test_model_load_rejects_invalid_metadata(write_model, overrides, message):
    with pytest.raises(ValueError, match=message):
        URLModel.load(write_model(**overrides))
