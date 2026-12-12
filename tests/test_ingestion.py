import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from browser_threat_detector.ingestion.history_reader import (
    HistoryNotFound,
    HistoryTooLarge,
    HistoryUnsupportedSchema,
    read_history,
)

DEMO = Path(__file__).resolve().parents[1] / "data/demo/demo_history.sqlite"


@pytest.fixture
def history_copy(tmp_path):
    path = tmp_path / "History"
    path.write_bytes(DEMO.read_bytes())
    return path


def test_missing_history_file(tmp_path):
    with pytest.raises(HistoryNotFound):
        read_history(tmp_path / "missing.sqlite")


def test_file_size_limit_accepts_exact_size(history_copy):
    size = history_copy.stat().st_size

    assert read_history(history_copy, max_bytes=size).total_visits == 3
    with pytest.raises(HistoryTooLarge):
        read_history(history_copy, max_bytes=size - 1)


def test_schema_with_missing_column_is_rejected(tmp_path):
    path = tmp_path / "History"
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(
            """
            CREATE TABLE urls (id INTEGER, url TEXT, title TEXT, visit_count INTEGER);
            CREATE TABLE visits (id INTEGER, url INTEGER, visit_time INTEGER);
            """
        )

    with pytest.raises(HistoryUnsupportedSchema, match="transition"):
        read_history(path)


@pytest.mark.parametrize("invalid_time", [0, "bad timestamp"])
def test_invalid_time_skips_only_the_affected_visit(history_copy, invalid_time):
    with closing(sqlite3.connect(history_copy)) as connection:
        connection.execute(
            "UPDATE visits SET visit_time = ? WHERE id = (SELECT MIN(id) FROM visits)",
            (invalid_time,),
        )
        connection.commit()

    result = read_history(history_copy)

    assert result.total_visits == 3
    assert result.skipped_rows == 1
    assert len(result.visits) == 2
    assert result.truncated is False


def test_invalid_optional_fields_keep_the_visit(history_copy):
    with closing(sqlite3.connect(history_copy)) as connection:
        connection.execute("UPDATE urls SET visit_count = 'unknown'")
        connection.execute("UPDATE visits SET transition = 'unknown'")
        connection.commit()

    result = read_history(history_copy)

    assert len(result.visits) == 3
    assert result.skipped_rows == 0
    assert all(visit.visit_count == 0 for visit in result.visits)
    assert all(visit.transition_type == "OTHER" for visit in result.visits)
