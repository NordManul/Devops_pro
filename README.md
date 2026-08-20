# ML-Project-Logs

Анализ логов браузера для детекции небезопасных сайтов и паттернов атак.

## Структура проекта

```
ML-Project-Logs/
├── config/
│   └── config.yaml              # пути к файлам, пороги, параметры модели
│
├── data/
│   ├── raw/                     # сырые данные как есть: копии History, тестовые SQLite-базы
│   ├── interim/                 # промежуточные данные (объединённые источники, ещё без признаков)
│   ├── processed/               # финальные данные, готовые для модели (train/test с признаками)
│   └── external/                # публичные датасеты (PhishTank, Kaggle)
│
├── src/
│   └── browser_threat_detector/ # основной код проекта, оформлен как Python-пакет
│       ├── ingestion/           # чтение сырых логов -> нормализованный формат
│       │   ├── parse_history.py       # парсинг истории браузера (SQLite)
│       │   └── parse_proxy_log.py     # парсинг лога mitmproxy
│       │
│       ├── features/            # превращение URL/домена в числовые признаки
│       │   ├── url_features.py        # длина URL, энтропия, спецсимволы
│       │   └── domain_features.py     # возраст домена (WHOIS), TLD, HTTPS
│       │
│       ├── detection/           # rule-based эвристики, отдельно от ML
│       │   └── rules.py
│       │
│       ├── models/              # обучение и инференс ML-модели
│       │   ├── train.py
│       │   └── predict.py
│       │
│       └── utils/                # общие вспомогательные функции
│           └── io.py
│
├── scripts/                     # разовые/вспомогательные скрипты
│   ├── make_test_db.py          # генерация тестовой SQLite-базы для проверки парсера
│   └── run_pipeline.sh          # запуск всего пайплайна одной командой
│
├── dashboard/
│   └── app.py                   # Streamlit-дашборд для визуализации
│
├── notebooks/                   # Jupyter-ноутбуки для разведки данных
│
├── models/                      # обученные модели (.pkl) — НЕ в git
│
├── tests/                       # тесты для ingestion / features / detection
│
├── docs/
│   └── architecture.md          # подробное описание архитектуры
│
├── .gitignore
├── requirements.txt
└── README.md
```

## Принцип разбиения кода

- **ingestion** — только чтение сырых логов, ничего не знает про признаки или модель
- **features** — превращает нормализованные данные в числа для модели
- **detection** — простые правила/эвристики, работают независимо от ML
- **models** — обучение и инференс ML-модели, отдельно от rule-based детекции

## Установка

```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Статус

- [x] Структура проекта
- [ ] Парсинг истории браузера
- [ ] Сбор HTTP-трафика (mitmproxy)
- [ ] Датасет угроз + нормализация
- [ ] Feature engineering
- [ ] ML-модель
- [ ] Визуализация (Streamlit)
- [ ] Тесты + документация
