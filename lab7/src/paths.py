"""Пути из текущего рабочего каталога."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def prepare(root=ROOT):
    for name in ('logs/incidents', 'reports', 'state'):
        (root / name).mkdir(parents=True, exist_ok=True)
