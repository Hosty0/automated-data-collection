"""
Метрики качества (≥7) + светофор + прерывание загрузки в mart при RED.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass
class Metric:
    name: str
    value: float
    threshold_green: float
    threshold_yellow: float
    higher_is_better: bool
    status: str  # green / yellow / red
    note: str = ""


def _status(value: float, green: float, yellow: float, higher: bool) -> str:
    if higher:
        if value >= green:
            return "green"
        if value >= yellow:
            return "yellow"
        return "red"
    else:
        if value <= green:
            return "green"
        if value <= yellow:
            return "yellow"
        return "red"


def compute_metrics(
    raw_count: int,
    clean_df: pd.DataFrame,
    rejects: list[dict],
    prev_clean_count: int | None = None,
) -> list[Metric]:
    metrics: list[Metric] = []
    n = len(clean_df)
    if n == 0:
        return [Metric("empty", 0, 1, 0.5, True, "red", "no clean rows")]

    # 1. Полнота обязательных полей
    req = ["quote", "author", "business_key"]
    comp_req = clean_df[req].notna().all(axis=1).mean()
    metrics.append(Metric(
        "completeness_required", comp_req, 0.99, 0.95, True,
        _status(comp_req, 0.99, 0.95, True),
        "доля записей с заполненными quote/author/business_key",
    ))

    # 2. Полнота необязательных полей (среднее)
    opt = [c for c in ["author_birth_date", "author_birth_location", "author_bio", "author_url", "tags"]
           if c in clean_df.columns]
    if opt:
        # tags: непустой список считается заполненным
        def present(s):
            if s is None or (isinstance(s, float) and pd.isna(s)):
                return False
            if isinstance(s, list):
                return len(s) > 0
            return bool(str(s).strip())
        rates = []
        for c in opt:
            rates.append(clean_df[c].map(present).mean())
        comp_opt = sum(rates) / len(rates)
    else:
        comp_opt = 1.0
    metrics.append(Metric(
        "completeness_optional", comp_opt, 0.4, 0.2, True,
        _status(comp_opt, 0.4, 0.2, True),
        "средняя полнота optional полей (HTML имеет bio, API — нет)",
    ))

    # 3. Уникальность бизнес-ключа
    uniq = clean_df["business_key"].nunique() / n
    metrics.append(Metric(
        "uniqueness_key", uniq, 1.0, 0.99, True,
        _status(uniq, 1.0, 0.99, True),
        "доля уникальных business_key",
    ))

    # 4. Валидность = clean / raw
    validity = n / raw_count if raw_count else 0.0
    metrics.append(Metric(
        "validity_rate", validity, 0.85, 0.70, True,
        _status(validity, 0.85, 0.70, True),
        "доля записей, прошедших очистку и контракт, от сырых",
    ))

    # 5. Доля отбраковки + распределение причин
    rej_rate = len(rejects) / raw_count if raw_count else 0.0
    metrics.append(Metric(
        "rejection_rate", rej_rate, 0.15, 0.30, False,
        _status(rej_rate, 0.15, 0.30, False),
        "доля отбракованных; причины в rejects.jsonl",
    ))

    # 6. Согласованность бизнес-правил (для HTML ожидаем author_url)
    html_mask = clean_df["_source"] == "quotes.toscrape.com"
    if html_mask.any():
        html_ok = (
            clean_df.loc[html_mask, "author_url"].notna().mean()
            if "author_url" in clean_df.columns else 1.0
        )
    else:
        html_ok = 1.0
    metrics.append(Metric(
        "html_author_url_presence", html_ok, 0.9, 0.7, True,
        _status(html_ok, 0.9, 0.7, True),
        "для HTML-источника ожидаем author_url",
    ))

    # 7. Актуальность (возраст самых свежих данных в часах)
    if "_collected_at" in clean_df.columns:
        try:
            ts = pd.to_datetime(clean_df["_collected_at"], utc=True)
            max_age_h = (datetime.now(timezone.utc) - ts.max()).total_seconds() / 3600
        except Exception:
            max_age_h = 999.0
    else:
        max_age_h = 999.0
    metrics.append(Metric(
        "freshness_hours", max_age_h, 24.0, 168.0, False,
        _status(max_age_h, 24.0, 168.0, False),
        "возраст самых свежих данных (часы); green ≤24h",
    ))

    # 8. Стабильность объёма относительно предыдущего прогона
    if prev_clean_count is not None and prev_clean_count > 0:
        ratio = n / prev_clean_count
        # зелёный, если объём в пределах ±20%
        if 0.8 <= ratio <= 1.2:
            st = "green"
        elif 0.5 <= ratio <= 1.5:
            st = "yellow"
        else:
            st = "red"
        metrics.append(Metric(
            "volume_stability", ratio, 0.8, 0.5, True,  # приблизительно
            st,
            f"отношение текущего объёма ({n}) к предыдущему ({prev_clean_count})",
        ))
    else:
        metrics.append(Metric(
            "volume_stability", 1.0, 0.8, 0.5, True, "green",
            "первый прогон — нет базы для сравнения",
        ))

    return metrics


def traffic_light(metrics: list[Metric]) -> str:
    statuses = [m.status for m in metrics]
    if "red" in statuses:
        return "RED"
    if "yellow" in statuses:
        return "YELLOW"
    return "GREEN"


def assert_can_load_mart(metrics: list[Metric]) -> None:
    verdict = traffic_light(metrics)
    if verdict == "RED":
        reds = [m.name for m in metrics if m.status == "red"]
        raise RuntimeError(
            f"Quality gate RED — загрузка в mart прервана. Красные метрики: {reds}"
        )


def metrics_to_df(metrics: list[Metric]) -> pd.DataFrame:
    return pd.DataFrame([
        {
            "metric": m.name,
            "value": round(m.value, 4),
            "green≥/≤": m.threshold_green,
            "yellow≥/≤": m.threshold_yellow,
            "status": m.status,
            "note": m.note,
        }
        for m in metrics
    ])


if __name__ == "__main__":
    # быстрая проверка, что модуль загружается
    print("quality module loaded")
