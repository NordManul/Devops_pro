"""Offline inference for the bundled URL classifier."""

import gzip
import json
import math
import re
from collections import Counter
from pathlib import Path

MODEL_FORMAT = "url-char-tfidf-logistic-v1"
_WHITESPACE = re.compile(r"\s\s+")


class URLModel:
    def __init__(
        self, threshold: float, intercept: float, ngrams: dict[str, tuple[float, float]]
    ):
        self.threshold = threshold
        self.intercept = intercept
        self.ngrams = ngrams

    @classmethod
    def load(cls, path: Path) -> "URLModel":
        with gzip.open(path, "rt", encoding="utf-8") as file:
            data = json.load(file)

        if data["format"] != MODEL_FORMAT:
            raise ValueError("Unsupported URL model format")
        threshold = float(data["threshold"])
        intercept = float(data["intercept"])
        if not (0 <= threshold <= 1 and math.isfinite(intercept)):
            raise ValueError("Invalid URL model parameters")

        ngrams = {}
        for gram, (idf, coefficient) in data["ngrams"].items():
            if not (
                3 <= len(gram) <= 5
                and 0 < idf < math.inf
                and math.isfinite(coefficient)
            ):
                raise ValueError("Invalid URL model weights")
            ngrams[gram] = (idf, coefficient)
        if not ngrams:
            raise ValueError("URL model vocabulary is empty")
        return cls(threshold, intercept, ngrams)

    def score_url(self, url: str) -> float:
        normalized = _WHITESPACE.sub(" ", url.lower())
        counts = Counter(
            normalized[start : start + size]
            for size in (3, 4, 5)
            for start in range(len(normalized) - size + 1)
        )
        norm_squared = 0.0
        dot_product = 0.0
        for gram, count in counts.items():
            weights = self.ngrams.get(gram)
            if weights is None:
                continue
            idf, coefficient = weights
            tfidf = (1 + math.log(count)) * idf
            norm_squared += tfidf * tfidf
            dot_product += tfidf * coefficient

        margin = self.intercept
        if norm_squared:
            margin += dot_product / math.sqrt(norm_squared)
        if margin >= 0:
            return 1 / (1 + math.exp(-margin))
        odds = math.exp(margin)
        return odds / (1 + odds)
