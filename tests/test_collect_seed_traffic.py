"""
Тесты логики collect_seed_traffic.py: накопление визитов, пропуск
завершённых доменов, обработка ошибок. Playwright мокается — реальный
браузер не запускается, эти тесты быстрые и не требуют сети.

Запуск (из корня проекта):
    pytest tests/test_collect_seed_traffic.py -v
"""

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


class FakePage:
    """Имитирует playwright Page — можно задать, какие домены 'падают'."""

    def __init__(self, fail_domains=None):
        self.fail_domains = fail_domains or set()
        self.visited_urls = []

    def goto(self, url, timeout, wait_until):
        self.visited_urls.append(url)
        for fail_domain in self.fail_domains:
            if fail_domain in url:
                raise TimeoutError(f"имитация сбоя для {fail_domain}")


def make_fake_sync_playwright(fail_domains=None):
    """Создаёт мок sync_playwright(), который создаёт FakePage с заданными сбоями."""
    page_holder = {}

    class FakeContext:
        def new_page(self):
            page = FakePage(fail_domains)
            page_holder["page"] = page
            return page

        def close(self):
            pass

    class FakeBrowser:
        def new_context(self, ignore_https_errors):
            assert ignore_https_errors is True
            return FakeContext()

        def close(self):
            pass

    class FakeChromium:
        def launch(self, proxy, headless):
            assert headless is True
            return FakeBrowser()

    class FakePlaywrightContext:
        def __enter__(self):
            obj = MagicMock()
            obj.chromium = FakeChromium()
            return obj

        def __exit__(self, *a):
            pass

    return lambda: FakePlaywrightContext(), page_holder


@pytest.fixture
def mock_playwright(monkeypatch):
    """Подменяет playwright.sync_api на управляемый мок для каждого теста."""
    fake_module = types.ModuleType("playwright.sync_api")

    def setup(fail_domains=None):
        fake_sync_pw, page_holder = make_fake_sync_playwright(fail_domains)
        fake_module.sync_playwright = fake_sync_pw
        return page_holder

    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake_module)

    # Модуль collect_seed_traffic импортирует playwright.sync_api ВНУТРИ
    # функции (ленивый импорт), так что достаточно подменить sys.modules
    # до вызова collect_traffic — переимпорт модуля collect_seed_traffic
    # каждый раз не нужен, но если он уже был импортирован кэшированно,
    # явно удалим кэш, чтобы получить свежий импорт с моком.
    sys.modules.pop("browser_threat_detector.rules.collect_seed_traffic", None)

    return setup


def _get_module():
    from browser_threat_detector.rules import collect_seed_traffic
    return collect_seed_traffic


def test_single_run_makes_exactly_one_attempt_per_domain(mock_playwright, tmp_path):
    """Один запуск collect_traffic должен сделать РОВНО один визит на домен,
    а не сразу все target_visits — чтобы повторы естественно растягивались
    по отдельным запускам скрипта."""
    mock_playwright()
    m = _get_module()

    status = {}
    status_path = str(tmp_path / "status.json")

    with patch("time.sleep"):
        stats = m.collect_traffic(["example.com"], status, status_path, target_visits=5)

    assert stats["attempted"] == 1
    assert stats["success"] == 1
    assert m.count_successful_visits(status["example.com"]) == 1
    assert len(status["example.com"]["attempts"]) == 1


def test_domain_skipped_after_reaching_target(mock_playwright, tmp_path):
    """После 5 успешных запусков домен должен пропускаться на 6-м."""
    mock_playwright()
    m = _get_module()

    status = {}
    status_path = str(tmp_path / "status.json")

    with patch("time.sleep"):
        for _ in range(5):
            m.collect_traffic(["example.com"], status, status_path, target_visits=5)

        stats_sixth_run = m.collect_traffic(["example.com"], status, status_path, target_visits=5)

    assert stats_sixth_run["attempted"] == 0
    assert stats_sixth_run["already_complete"] == 1
    assert m.count_successful_visits(status["example.com"]) == 5


def test_failed_attempts_do_not_count_toward_target(mock_playwright, tmp_path):
    """Неудачные визиты не должны засчитываться в целевой счётчик успешных —
    но должны сохраняться в истории attempts для прозрачности."""
    mock_playwright(fail_domains={"flaky.com"})
    m = _get_module()

    status = {}
    status_path = str(tmp_path / "status.json")

    with patch("time.sleep"):
        stats = m.collect_traffic(["flaky.com"], status, status_path, target_visits=5)

    assert stats["success"] == 0
    assert stats["failed"] == 1
    assert m.count_successful_visits(status["flaky.com"]) == 0
    assert len(status["flaky.com"]["attempts"]) == 1
    assert status["flaky.com"]["attempts"][0]["status"] == "failed"
    assert status["flaky.com"]["attempts"][0]["error"] is not None


def test_progress_persists_across_separate_loads(mock_playwright, tmp_path):
    """Прогресс должен сохраняться на диск и корректно читаться заново —
    имитация двух ПОЛНОСТЬЮ отдельных запусков скрипта (новый процесс)."""
    status_path = str(tmp_path / "status.json")

    mock_playwright()
    m = _get_module()

    with patch("time.sleep"):
        # "Запуск 1" — отдельная загрузка status с диска
        status_run1 = m.load_status(status_path)
        m.collect_traffic(["example.com"], status_run1, status_path, target_visits=5)

        # "Запуск 2" — тоже отдельная загрузка, как будто это новый процесс
        status_run2 = m.load_status(status_path)
        m.collect_traffic(["example.com"], status_run2, status_path, target_visits=5)

    final_status = m.load_status(status_path)
    assert m.count_successful_visits(final_status["example.com"]) == 2


def test_multiple_domains_independent_progress(mock_playwright, tmp_path):
    """Разные домены должны отслеживаться независимо друг от друга."""
    mock_playwright(fail_domains={"bad.com"})
    m = _get_module()

    status = {}
    status_path = str(tmp_path / "status.json")

    with patch("time.sleep"):
        stats = m.collect_traffic(["good.com", "bad.com"], status, status_path, target_visits=5)

    assert m.count_successful_visits(status["good.com"]) == 1
    assert m.count_successful_visits(status["bad.com"]) == 0
    assert stats["success"] == 1
    assert stats["failed"] == 1

def test_ci_failure_demo():
    assert False, "Intentional failure for the DevOps demonstration"
