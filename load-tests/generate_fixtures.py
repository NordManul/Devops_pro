import sqlite3
from pathlib import Path

output_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
output_dir.mkdir(parents=True, exist_ok=True)

# Chrome хранит время в микросекундах с 1601 года.
start = (1_765_000_000 + 11_644_473_600) * 1_000_000

for count in (1_000, 10_000):
    output = output_dir / f"load-test-{count}.sqlite"
    connection = sqlite3.connect(":memory:")
    connection.executescript("""
        CREATE TABLE urls (
            id INTEGER PRIMARY KEY,
            url TEXT NOT NULL,
            title TEXT,
            visit_count INTEGER,
            last_visit_time INTEGER
        );
        CREATE TABLE visits (
            id INTEGER PRIMARY KEY,
            url INTEGER NOT NULL,
            visit_time INTEGER,
            from_visit INTEGER,
            transition INTEGER
        );
    """)

    for number in range(1, count + 1):
        timestamp = start + number * 60_000_000
        url = f"https://site{number % 25}.example.test/page/{number}"
        connection.execute(
            "INSERT INTO urls VALUES (?, ?, ?, ?, ?)",
            (number, url, f"Demo page {number}", 1, timestamp),
        )
        connection.execute(
            "INSERT INTO visits VALUES (?, ?, ?, ?, ?)",
            (number, number, timestamp, 0, 0),
        )

    connection.commit()
    visit_count = connection.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
    output.write_bytes(connection.serialize())
    connection.close()
    print(f"{output.name}: {visit_count} visits")
