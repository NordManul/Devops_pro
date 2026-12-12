"""
Тесты готовности окружения перед запуском сбора трафика.

Запуск (из корня проекта):
    python -m pytest -m collector_env tests/test_readiness.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.mark.collector_env
def test_required_packages_importable():
    """Все пакеты, нужные для сбора трафика, должны быть установлены."""
    missing = []

    for package_name in ["playwright", "tranco", "requests", "yaml"]:
        try:
            __import__(package_name)
        except ImportError:
            missing.append(package_name)

    assert not missing, (
        f"Не установлены пакеты: {missing}. Установи: pip install {' '.join(missing)}"
    )


@pytest.mark.collector_env
def test_playwright_chromium_available():
    """
    Проверяет, что Playwright может ЗАПУСТИТЬ Chromium (не только
    импортировать библиотеку) — то есть браузер реально скачан
    (`playwright install chromium`), а не только сам пакет.
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        browser.close()


def test_required_files_exist():
    """Все файлы, из которых собирается пайплайн сбора трафика, должны быть на месте."""
    project_root = Path(__file__).resolve().parents[1]

    required_files = [
        "src/browser_threat_detector/ingestion/proxy_addon.py",
        "src/browser_threat_detector/rules/ip_lookup.py",
        "src/browser_threat_detector/rules/build_seed_baseline.py",
        "src/browser_threat_detector/rules/collect_seed_traffic.py",
        "src/browser_threat_detector/utils/io.py",
        "config/config.yaml",
    ]

    missing = [f for f in required_files if not (project_root / f).exists()]

    assert not missing, f"Отсутствуют файлы: {missing}"


def test_config_has_required_paths():
    """config.yaml должен содержать все пути, которые использует сбор трафика."""
    from browser_threat_detector.utils.io import load_config

    config = load_config()

    assert "paths" in config, "В config.yaml нет секции paths"
    assert "processed_dir" in config["paths"], "В config.yaml нет paths.processed_dir"
    assert "external_dataset" in config["paths"], (
        "В config.yaml нет paths.external_dataset"
    )


def test_output_directories_are_writable():
    """data/raw, data/processed, models должны существовать и быть доступны для записи."""
    project_root = Path(__file__).resolve().parents[1]

    for dir_name in ["data/raw", "data/processed", "models"]:
        dir_path = project_root / dir_name
        dir_path.mkdir(parents=True, exist_ok=True)

        test_file = dir_path / ".write_test"
        try:
            test_file.write_text("test")
            test_file.unlink()
        except OSError:
            pytest.fail(f"Папка {dir_path} недоступна для записи")
