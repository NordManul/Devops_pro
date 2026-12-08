"""
Чтение файла History браузеров на Chromium в режиме «только чтение».

Модуль намеренно не пишет в исходную базу: SQLite открывается через URI
`file:...?mode=ro`, дополнительно включается `PRAGMA query_only`. Это
позволяет анализировать копию History, не рискуя повредить профиль
браузера и не создавая рядом файлов журнала.

Поддерживается структура, одинаковая у Chrome, Яндекс.Браузера и Edge:
таблицы `urls` (id, url, title, visit_count) и `visits`
(id, url, visit_time, transition).

Все ошибки чтения выражаются исключениями-наследниками HistoryError:
у каждого есть машинный код (`code`) и HTTP-статус (`http_status`),
чтобы REST API отдавал согласованный ответ.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

CHROME_EPOCH_OFFSET = 11_644_473_600  # секунд между 1601-01-01 и 1970-01-01
SQLITE_HEADER = b"SQLite format 3\x00"

TRANSITION_TYPES = {
    0: "LINK",
    1: "TYPED",
    2: "AUTO_BOOKMARK",
    3: "AUTO_SUBFRAME",
    4: "MANUAL_SUBFRAME",
    5: "GENERATED",
    6: "AUTO_TOPLEVEL",
    7: "FORM_SUBMIT",
    8: "RELOAD",
    9: "KEYWORD",
    10: "KEYWORD_GENERATED",
}
TRANSITION_CORE_MASK = 0xFF

REQUIRED_COLUMNS = {
    "urls": {"id", "url", "title", "visit_count"},
    "visits": {"id", "url", "visit_time", "transition"},
}

TOTAL_SQL = """
SELECT COUNT(*)
FROM urls
JOIN visits ON urls.id = visits.url
WHERE urls.url IS NOT NULL AND urls.url <> ''
"""

ROWS_SQL = """
SELECT
    urls.url AS url,
    COALESCE(urls.title, '') AS title,
    COALESCE(urls.visit_count, 0) AS visit_count,
    visits.visit_time AS visit_time_raw,
    visits.transition AS transition_raw
FROM urls
JOIN visits ON urls.id = visits.url
WHERE urls.url IS NOT NULL AND urls.url <> ''
ORDER BY visits.visit_time ASC, visits.id ASC
LIMIT ?
"""


class HistoryError(Exception):
    """Базовая ошибка чтения истории."""

    code = "history_error"
    http_status = 400


class HistoryNotFound(HistoryError):
    code = "history_not_found"
    http_status = 404


class HistoryTooLarge(HistoryError):
    code = "history_too_large"
    http_status = 413


class HistoryCorrupted(HistoryError):
    code = "history_corrupted"
    http_status = 400


class HistoryEmpty(HistoryError):
    code = "history_empty"
    http_status = 400


class HistoryLocked(HistoryError):
    code = "history_locked"
    http_status = 409


class HistoryUnsupportedSchema(HistoryError):
    code = "unsupported_schema"
    http_status = 400


@dataclass(frozen=True)
class Visit:
    """Один визит из файла History."""

    url: str
    title: str
    visit_time: datetime
    visit_time_raw: int
    transition_type: str
    visit_count: int


@dataclass(frozen=True)
class ReadResult:
    """Результат чтения файла History."""

    visits: list
    total_visits: int
    truncated: bool
    skipped_rows: int


def chrome_time_to_datetime(chrome_timestamp: int):
    """Переводит время Chrome (микросекунды с 1601-01-01) в datetime UTC."""
    if not chrome_timestamp:
        return None
    unix_seconds = chrome_timestamp / 1_000_000 - CHROME_EPOCH_OFFSET
    return datetime.fromtimestamp(unix_seconds, tz=timezone.utc)


def _sqlite_uri(path: Path) -> str:
    """URI SQLite с режимом только для чтения (работает и на Windows)."""
    posix_path = path.resolve().as_posix()
    return f"file:{quote(posix_path, safe='/:')}?mode=ro"


def _table_columns(conn: sqlite3.Connection, table: str) -> set:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row[1] for row in rows}


def _validate_schema(conn: sqlite3.Connection) -> None:
    problems = []
    for table, required in REQUIRED_COLUMNS.items():
        columns = _table_columns(conn, table)
        if not columns:
            problems.append(f"нет таблицы {table}")
            continue
        missing = sorted(required - columns)
        if missing:
            problems.append(f"в таблице {table} нет колонок: {', '.join(missing)}")
    if problems:
        raise HistoryUnsupportedSchema(
            "Файл не похож на History браузера на Chromium: " + "; ".join(problems)
        )


def read_history(
    path,
    *,
    max_rows: int = 5000,
    max_bytes: int = 64 * 1024 * 1024,
) -> ReadResult:
    """
    Читает файл History только для чтения.

    :param path: путь к файлу History (или его копии)
    :param max_rows: сколько визитов вернуть (остальные учитываются в
                     total_visits, а truncated становится True)
    :param max_bytes: максимальный допустимый размер файла
    """
    if max_rows < 1:
        raise ValueError("max_rows должен быть >= 1")

    path = Path(path)

    if not path.exists() or not path.is_file():
        raise HistoryNotFound(f"Файл истории не найден: {path}")

    size = path.stat().st_size
    if size == 0:
        raise HistoryEmpty("Файл истории пуст (0 байт)")
    if size > max_bytes:
        raise HistoryTooLarge(
            f"Размер файла {size} байт превышает лимит {max_bytes} байт"
        )

    try:
        with path.open("rb") as handle:
            header = handle.read(len(SQLITE_HEADER))
    except OSError as exc:
        raise HistoryCorrupted(f"Не удалось прочитать файл истории: {exc}") from exc

    if header != SQLITE_HEADER:
        raise HistoryCorrupted("Файл не является базой SQLite (неверный заголовок)")

    try:
        conn = sqlite3.connect(_sqlite_uri(path), uri=True, timeout=5.0)
    except sqlite3.Error as exc:
        raise HistoryCorrupted(f"Не удалось открыть базу истории: {exc}") from exc

    try:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("PRAGMA trusted_schema = OFF")
        _validate_schema(conn)

        total_visits = int(conn.execute(TOTAL_SQL).fetchone()[0])
        rows = conn.execute(ROWS_SQL, (max_rows + 1,)).fetchall()
    except HistoryError:
        raise
    except sqlite3.OperationalError as exc:
        message = str(exc).lower()
        # База занята браузером — это временная ситуация, её можно повторить.
        if "locked" in message:
            raise HistoryLocked(
                "Файл истории занят другим процессом (браузер открыт?)"
            ) from exc
        # Файл недоступен (нет прав, путь исчез) — повтор не поможет.
        if "unable to open" in message:
            raise HistoryCorrupted(
                f"Не удалось открыть файл истории: {exc}"
            ) from exc
        raise HistoryCorrupted(f"Ошибка чтения базы истории: {exc}") from exc
    except sqlite3.DatabaseError as exc:
        raise HistoryCorrupted(f"База истории повреждена: {exc}") from exc
    finally:
        conn.close()

    truncated = len(rows) > max_rows
    rows = rows[:max_rows]

    visits = []
    skipped = 0
    for url, title, visit_count, visit_time_raw, transition_raw in rows:
        try:
            visit_time = chrome_time_to_datetime(int(visit_time_raw))
        except (TypeError, ValueError, OverflowError, OSError):
            visit_time = None
        if visit_time is None:
            skipped += 1
            continue

        try:
            transition_code = int(transition_raw) & TRANSITION_CORE_MASK
        except (TypeError, ValueError, OverflowError):
            transition_code = -1
        try:
            visit_count = int(visit_count or 0)
        except (TypeError, ValueError, OverflowError):
            visit_count = 0

        visits.append(
            Visit(
                url=str(url),
                title=str(title or ""),
                visit_time=visit_time,
                visit_time_raw=int(visit_time_raw),
                transition_type=TRANSITION_TYPES.get(transition_code, "OTHER"),
                visit_count=visit_count,
            )
        )

    return ReadResult(
        visits=visits,
        total_visits=total_visits,
        truncated=truncated,
        skipped_rows=skipped,
    )
