"""
Живой терминал-дашборд тревог безопасности — читает
data/raw/security_alerts.jsonl (который пишет proxy_addon_realtime.py)
и показывает тревоги в отдельном, чистом, всегда актуальном виде —
без шумного вывода самого mitmdump.

Запусти в ТРЕТЬЕМ терминале (первый — mitmdump, второй, если нужен —
для остальных команд):

    python src/browser_threat_detector/rules/watch_security_console.py

Оставь работать — новые тревоги будут появляться сверху автоматически,
пока mitmdump перехватывает трафик в фоне.
"""

import json
import time
from pathlib import Path

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.panel import Panel


ALERTS_PATH = Path("data/raw/security_alerts.jsonl")
POLL_INTERVAL_SECONDS = 0.5
MAX_ALERTS_SHOWN = 20

TYPE_LABELS = {
    "layer1": "Ссылка (Слой 1)",
    "ip_cert": "IP/сертификат",
    "burst_beacon": "Всплеск/маячок",
}


def read_new_alerts(file_position: int) -> tuple:
    """
    Читает новые строки из файла тревог начиная с file_position.
    Возвращает (список новых тревог, новая позиция в файле).
    Если файла ещё нет — возвращает пустой список, позиция не меняется.
    """
    if not ALERTS_PATH.exists():
        return [], file_position

    new_alerts = []
    with open(ALERTS_PATH, "r", encoding="utf-8") as f:
        f.seek(file_position)
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                new_alerts.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        new_position = f.tell()

    return new_alerts, new_position


def build_table(alerts: list, stats: dict) -> Panel:
    """Строит таблицу тревог для отображения — последние сверху."""
    table = Table(expand=True)
    table.add_column("Время", style="dim", width=10)
    table.add_column("Тип", width=16)
    table.add_column("Домен", width=24)
    table.add_column("Причина", ratio=1)

    for alert in reversed(alerts[-MAX_ALERTS_SHOWN:]):
        time_str = alert["timestamp"].split("T")[1][:8]
        type_label = TYPE_LABELS.get(alert["type"], alert["type"])
        table.add_row(
            time_str,
            f"[red]{type_label}[/red]",
            alert["host"],
            alert["reason"],
        )

    if not alerts:
        table.add_row("—", "—", "—", "[green]Тревог пока не было — трафик спокоен[/green]")

    header = (
        f"Всего тревог: {stats['total']}  |  "
        f"Ссылка: {stats['layer1']}  |  "
        f"IP/сертификат: {stats['ip_cert']}  |  "
        f"Всплеск/маячок: {stats['burst_beacon']}"
    )

    return Panel(table, title="Тревоги безопасности (в реальном времени)", subtitle=header)


def run_console() -> None:
    console = Console()
    file_position = 0
    all_alerts = []
    stats = {"total": 0, "layer1": 0, "ip_cert": 0, "burst_beacon": 0}

    console.print("[bold]Слежу за data/raw/security_alerts.jsonl...[/bold]")
    console.print("[dim]Убедись, что mitmdump с proxy_addon_realtime.py уже запущен в другом терминале.[/dim]\n")

    with Live(build_table(all_alerts, stats), console=console, refresh_per_second=2) as live:
        while True:
            new_alerts, file_position = read_new_alerts(file_position)

            if new_alerts:
                all_alerts.extend(new_alerts)
                for alert in new_alerts:
                    stats["total"] += 1
                    alert_type = alert.get("type", "unknown")
                    if alert_type in stats:
                        stats[alert_type] += 1

                live.update(build_table(all_alerts, stats))

            time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        run_console()
    except KeyboardInterrupt:
        print("\nОстановлено.")