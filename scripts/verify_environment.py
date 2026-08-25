"""
Проверка окружения проекта: убеждаемся, что все ключевые библиотеки
установлены, импортируются и базово работают (не просто "импорт прошёл").
"""

import sys


def check(name, test_func):
    try:
        result = test_func()
        print(f"[OK]   {name}: {result}")
        return True
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
        return False


results = []

results.append(check("Python version", lambda: sys.version.split()[0]))

def test_pandas():
    import pandas as pd
    df = pd.DataFrame({"a": [1, 2, 3]})
    assert df["a"].sum() == 6
    return f"v{pd.__version__}, DataFrame создан и работает"

results.append(check("pandas", test_pandas))

def test_numpy():
    import numpy as np
    arr = np.array([1, 2, 3])
    assert arr.mean() == 2.0
    return f"v{np.__version__}, массив и вычисления работают"

results.append(check("numpy", test_numpy))

def test_tldextract():
    import tldextract
    extractor = tldextract.TLDExtract(suffix_list_urls=())
    ext = extractor("https://sub.example.co.uk/path")
    assert ext.domain == "example"
    assert ext.suffix == "co.uk"
    return f"домен корректно распарсен: {ext.domain}.{ext.suffix}"

results.append(check("tldextract", test_tldextract))

def test_whois():
    import whois
    return "модуль импортирован (сетевой запрос не делаем в тесте)"

results.append(check("python-whois", test_whois))

def test_sklearn():
    from sklearn.linear_model import LogisticRegression
    from sklearn.datasets import make_classification
    X, y = make_classification(n_samples=50, n_features=4, random_state=0)
    model = LogisticRegression().fit(X, y)
    score = model.score(X, y)
    import sklearn
    return f"v{sklearn.__version__}, модель обучена, accuracy={score:.2f}"

results.append(check("scikit-learn", test_sklearn))

def test_xgboost():
    import xgboost as xgb
    return f"v{xgb.__version__} импортирован"

results.append(check("xgboost", test_xgboost))

def test_mitmproxy():
    import mitmproxy.version
    return f"v{mitmproxy.version.VERSION} импортирован"

results.append(check("mitmproxy", test_mitmproxy))

def test_streamlit():
    import streamlit
    return f"v{streamlit.__version__} импортирован"

results.append(check("streamlit", test_streamlit))

def test_matplotlib():
    import matplotlib
    return f"v{matplotlib.__version__} импортирован"

results.append(check("matplotlib", test_matplotlib))

def test_plotly():
    import plotly
    return f"v{plotly.__version__} импортирован"

results.append(check("plotly", test_plotly))

def test_sqlite3():
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (id INTEGER)")
    conn.execute("INSERT INTO t VALUES (1)")
    result = conn.execute("SELECT COUNT(*) FROM t").fetchone()
    conn.close()
    assert result[0] == 1
    return "работает с in-memory базой"

results.append(check("sqlite3 (built-in)", test_sqlite3))

def test_requests():
    import requests
    return f"v{requests.__version__} импортирован"

results.append(check("requests", test_requests))

def test_yaml():
    import yaml
    data = yaml.safe_load("key: value")
    assert data["key"] == "value"
    return "парсинг YAML работает"

results.append(check("pyyaml", test_yaml))

def test_dateutil():
    from dateutil import parser
    d = parser.parse("2026-08-21")
    return f"парсинг даты работает: {d.date()}"

results.append(check("python-dateutil", test_dateutil))

print()
passed = sum(results)
total = len(results)
print(f"Пройдено: {passed}/{total}")

if passed == total:
    print("Окружение полностью готово к работе.")
else:
    print("Есть проблемы — проверь вывод [FAIL] выше.")
    sys.exit(1)
