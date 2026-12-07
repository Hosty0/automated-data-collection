# Lab 6 — Quotes & Authors (variant 3)

Трёхслойное хранилище (raw → clean → mart) + SQLite + контракт pydantic + метрики качества + SCD2.

## Быстрый старт

```bash
pip install -r requirements.txt
python src/clean.py                 # очистка + rejects + protocol
python db/load.py --run 1           # первая загрузка + demo ограничений
python db/load.py --run 2           # идемпотентность (0 изменений)
python db/load.py --run 3 --mutate  # 2 записи изменены → history +2
python src/contract.py              # демо валидаторов на битых данных
```
Протокол, метрики, графики в quality_report.ipynb