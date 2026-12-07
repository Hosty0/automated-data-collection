"""Пересборка clean-слоя из raw без обращения к сайтам.
Идемпотентный запуск: читает raw/*.jsonl, применяет clean.py.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clean import run_cleaning_pipeline

def main():
    raw_dir = Path(__file__).resolve().parents[1] / "raw"
    clean_dir = Path(__file__).resolve().parents[1] / "clean"
    clean_dir.mkdir(parents=True, exist_ok=True)
    print("=== Rebuild clean from raw ===")
    run_cleaning_pipeline(raw_dir, clean_dir)
    print("Done.")

if __name__ == "__main__":
    main()
