# Лабораторная работа № 7 — вариант 3

Устойчивый и легальный пайплайн HTML + API с реальными сетевыми прогонами A/B/C. Источники: Quotes to Scrape, Open Library и httpbin.org для HTTP 404/500. Python 3.10+.

## Установка и запуск

```powershell
python src/collect.py --mode A
python src/collect.py --mode B
python src/collect.py --mode C
```

A - прогон без повторов и breaker, обязательные ограничения robots и API сохраняются

B - token bucket, адаптивная задержка, повторы и breaker

C - B плюс условные запросы, gzip и попытка инкрементальности по sitemap lastmod. Состояние сохраняется между прогонами; не удаляйте etags.json между A/B/C. Код завершения 2 означает остановку хотя бы одного источника по политике программы (включая недоступность robots), даже если другие собрали данные


## Анализ результатов

```powershell
python src/compare.py
python -m notebook
```

Первый скрипт создаёт `reports/comparison.md`, `reports/latency.png`, `reports/statuses.png`

В Jupyter откройте `analysis.ipynb` из корня и выполните Run All Cells