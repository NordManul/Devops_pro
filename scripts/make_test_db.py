"""
Создаёт тестовую SQLite-базу со структурой, аналогичной Chrome History,
чтобы проверить парсер перед запуском на реальном файле.

Запуск из корня проекта: python scripts/make_test_db.py
"""

import sqlite3
import time
from pathlib import Path

DB_PATH = Path("data/raw/test_history.sqlite")

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
if DB_PATH.exists():
    DB_PATH.unlink()

conn = sqlite3.connect(str(DB_PATH))
cur = conn.cursor()

cur.execute("""
CREATE TABLE urls (
    id INTEGER PRIMARY KEY,
    url LONGVARCHAR,
    title LONGVARCHAR,
    visit_count INTEGER DEFAULT 0,
    last_visit_time INTEGER NOT NULL
)
""")

cur.execute("""
CREATE TABLE visits (
    id INTEGER PRIMARY KEY,
    url INTEGER,
    visit_time INTEGER NOT NULL,
    transition INTEGER DEFAULT 0
)
""")

CHROME_EPOCH_OFFSET = 11644473600


def to_chrome_time(unix_timestamp):
    return int((unix_timestamp + CHROME_EPOCH_OFFSET) * 1_000_000)


now = int(time.time())

test_urls = [
    (1, "https://github.com/anthropics", "GitHub", 12, to_chrome_time(now - 3600)),
    (2, "https://paypa1-secure-login.ru/verify?user=admin", "PayPal Secure", 1, to_chrome_time(now - 1800)),
    (3, "https://mail.google.com/", "Gmail", 40, to_chrome_time(now - 7200)),
    (4, "https://xg7f9q2z.duckdns.org/payload", "", 1, to_chrome_time(now - 900)),
    (5, "https://stackoverflow.com/questions/12345", "Stack Overflow", 5, to_chrome_time(now - 5000)),
]

cur.executemany("INSERT INTO urls VALUES (?, ?, ?, ?, ?)", test_urls)

test_visits = [
    (1, 1, to_chrome_time(now - 3600), 0),
    (2, 2, to_chrome_time(now - 1800), 1),
    (3, 3, to_chrome_time(now - 7200), 0),
    (4, 4, to_chrome_time(now - 900), 5),
    (5, 5, to_chrome_time(now - 5000), 0),
]

cur.executemany("INSERT INTO visits VALUES (?, ?, ?, ?)", test_visits)

conn.commit()
conn.close()

print(f"Тестовая база создана: {DB_PATH}")
