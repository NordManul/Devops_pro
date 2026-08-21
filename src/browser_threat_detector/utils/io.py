"""
Общие вспомогательные функции для работы с файлами и конфигурацией.
"""

import yaml
from pathlib import Path


def load_config(config_path: str = "config/config.yaml") -> dict:
    """
    Загружает config.yaml и возвращает как обычный словарь.

    Использование в любом скрипте проекта:

        from browser_threat_detector.utils.io import load_config
        config = load_config()
        threshold = config["detection"]["domain_age_threshold_days"]
    """
    path = Path(config_path)

    if not path.exists():
        raise FileNotFoundError(
            f"Файл конфига не найден: {config_path}. "
            f"Убедись, что запускаешь скрипт из корня проекта."
        )

    with open(path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)

    return config
