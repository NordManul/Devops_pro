import sqlite3
from contextlib import closing
from pathlib import Path

# Chrome хранит время в микросекундах с 1601 года.
START_TIMESTAMP = (1_765_000_000 + 11_644_473_600) * 1_000_000

SCHEMA = """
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
    """


def write_fixture(output: Path, count: int) -> None:
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(SCHEMA)

        for number in range(1, count + 1):
            timestamp = START_TIMESTAMP + number * 60_000_000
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
        output.write_bytes(connection.serialize())


def main():
    output_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
    output_dir.mkdir(parents=True, exist_ok=True)
    for count in (1_000, 10_000):
        output = output_dir / f"load-test-{count}.sqlite"
        write_fixture(output, count)
        print(f"{output.name}: {count} visits")


if __name__ == "__main__":
    main()
