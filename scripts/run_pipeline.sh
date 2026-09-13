#!/usr/bin/env bash
#
# Единый запуск всего пайплайна детекции угроз.
#
# Порядок шагов важен: baseline/правила Слоя 2 опираются на историю
# браузера и proxy-лог, которые должны быть собраны заранее (это
# отдельные, не автоматизируемые в один клик шаги — требуют реального
# браузинга через mitmproxy).
#
# Запуск (из корня проекта):
#   bash scripts/run_pipeline.sh
#
# Флаги:
#   --skip-history       не пересобирать историю браузера
#   --skip-url-training  не переобучать классификатор URL (Слой 1) —
#                         полезно, если модель уже обучена, а датасет
#                         скачивать/парсить заново долго (235k строк)

set -e  # остановиться при первой же ошибке — не продолжать пайплайн
        # на заведомо неполных/некорректных данных

SKIP_HISTORY=false
SKIP_URL_TRAINING=false

for arg in "$@"; do
    case $arg in
        --skip-history) SKIP_HISTORY=true ;;
        --skip-url-training) SKIP_URL_TRAINING=true ;;
    esac
done

step() {
    echo ""
    echo "============================================================"
    echo "  $1"
    echo "============================================================"
}

check_file() {
    if [ ! -f "$1" ]; then
        echo ""
        echo "ОШИБКА: не найден обязательный файл: $1"
        echo "$2"
        exit 1
    fi
}

# --- Шаг 1: история браузера (Слой 2, источник baseline) ---
if [ "$SKIP_HISTORY" = false ]; then
    step "Шаг 1/6: Парсинг истории браузера"
    python src/browser_threat_detector/ingestion/parse_history.py --all
else
    step "Шаг 1/6: Парсинг истории браузера (пропущено, --skip-history)"
fi

check_file "data/processed/history.csv" \
    "История браузера не найдена. Запусти без --skip-history, либо вручную: \
python src/browser_threat_detector/ingestion/parse_history.py"

# --- Проверка наличия proxy-лога (собирается отдельно, вручную) ---
check_file "data/raw/proxy_log.jsonl" \
    "Proxy-лог не найден. Собери трафик перед запуском пайплайна: \
mitmdump -s src/browser_threat_detector/ingestion/proxy_addon.py"

# --- Шаг 2: правила Слоя 2 — IP/сертификат baseline ---
step "Шаг 2/6: Baseline по IP/сертификатам (правила, Слой 2)"
python src/browser_threat_detector/rules/domain_baseline.py

# --- Шаг 3: правила Слоя 2 — всплеск/маячок к незнакомому домену ---
step "Шаг 3/6: Детекция всплеска/маячка к незнакомому домену (правила, Слой 2)"
python src/browser_threat_detector/rules/burst_rule.py

# --- Шаг 4: признаки для ML Слоя 2 ---
step "Шаг 4/6: Извлечение поведенческих признаков (ML, Слой 2)"
python src/browser_threat_detector/ml_model/pattern_features.py

# --- Шаг 5: обучение/применение ML-модели Слоя 2 ---
step "Шаг 5/6: Обучение и оценка риска (ML, Слой 2)"
python src/browser_threat_detector/ml_model/train_pattern_model.py
python src/browser_threat_detector/ml_model/score_pattern_events.py

# --- Шаг 6: классификатор URL (Слой 1) ---
if [ "$SKIP_URL_TRAINING" = false ]; then
    step "Шаг 6/6: Обучение классификатора URL (Слой 1)"
    python src/browser_threat_detector/rules/train_url_classifier.py
else
    step "Шаг 6/6: Классификатор URL (пропущено, --skip-url-training)"
fi

step "Пайплайн завершён"
echo "Результаты:"
echo "  data/processed/domain_baseline.json     — baseline IP/сертификатов"
echo "  data/processed/detected_anomalies.json  — тревоги правил (IP/сертификат)"
echo "  data/processed/burst_rule_alerts.json   — тревоги правил (всплеск/маячок)"
echo "  data/processed/pattern_scores.csv       — оценка риска ML по каждому событию"
echo "  models/pattern_model.pkl                — обученная ML-модель (Слой 2)"
echo "  models/model.pkl                        — обученный классификатор URL (Слой 1)"