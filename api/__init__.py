"""REST-сервис анализатора истории браузера.

Пакет добавляет каталог src/ в sys.path, чтобы модули
browser_threat_detector импортировались без установки пакета —
так же, как это делают скрипты проекта.
"""

import sys
from pathlib import Path

_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))
