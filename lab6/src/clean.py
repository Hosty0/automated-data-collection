"""
Шесть обязательных шагов очистки с протоколом.
1. Нормализация текста (NFKC, \\xa0, zero-width, схлопывание пробелов)
2. Бизнес-ключ (slug автора + hash текста цитаты)
3. Типизация
4. Пропуски (обязательные → reject)
5. Дубликаты (по бизнес-ключу, оставляем самую свежую)
6. Бизнес-правила (≥5)
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (ValueError, TypeError):
        pass
    s = str(value)
    if s.lower() in ("nan", "none", "null", ""):
        return None
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\xa0", " ").replace("\u200b", "").replace("\u200c", "").replace("\u200d", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s if s else None


def make_business_key(author: str | None, quote: str | None) -> str | None:
    if author is None or quote is None:
        return None
    try:
        if pd.isna(author) or pd.isna(quote):
            return None
    except (ValueError, TypeError):
        pass
    a = str(author).casefold().strip()
    q = str(quote).casefold().strip()
    if not a or not q:
        return None
    # стабильный ключ без URL
    h = hashlib.sha256(f"{a}|{q}".encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^a-z0-9]+", "-", a)[:40].strip("-")
    return f"{slug}_{h}"


# Protocol logger

class Protocol:
    def __init__(self):
        self.steps: list[dict] = []

    def log(self, step: str, before: int, after: int, changed: int = 0, note: str = ""):
        self.steps.append({
            "step": step,
            "rows_before": before,
            "rows_after": after,
            "removed": before - after,
            "changed": changed,
            "note": note,
        })
        print(f"  [{step}] before={before} after={after} removed={before-after} changed={changed} | {note}")

    def to_df(self) -> pd.DataFrame:
        return pd.DataFrame(self.steps)


# Cleaning steps

def step1_normalize(df: pd.DataFrame, proto: Protocol) -> pd.DataFrame:
    before = len(df)
    text_cols = ["quote", "author", "author_birth_date", "author_birth_location",
                 "author_bio", "author_url", "source_page_url"]
    changed = 0
    for col in text_cols:
        if col not in df.columns:
            continue
        orig = df[col].astype(str)
        df[col] = df[col].map(normalize_text)
        changed += (orig != df[col].astype(str)).sum()

    # tags
    def clean_tags(tags):
        if not isinstance(tags, list):
            return []
        cleaned = []
        for t in tags:
            nt = normalize_text(t)
            if nt:
                cleaned.append(nt.lower())
        return sorted(set(cleaned))

    if "tags" in df.columns:
        df["tags"] = df["tags"].map(clean_tags)

    proto.log("1. Нормализация текста", before, len(df), changed,
              "NFKC, \\xa0/zero-width, collapse spaces, tags lower+unique")
    return df


def step2_business_key(df: pd.DataFrame, proto: Protocol) -> pd.DataFrame:
    before = len(df)
    df["business_key"] = [
        make_business_key(a, q) for a, q in zip(df.get("author"), df.get("quote"))
    ]
    # URL normalization (strip tracking params if any)
    if "source_page_url" in df.columns:
        df["source_page_url"] = df["source_page_url"].map(
            lambda u: re.sub(r"[?&](utm_|fbclid|gclid)[^&]*", "", str(u)) if u else u
        )
    proto.log("2. Бизнес-ключ", before, len(df),
              note="key = slug(author) + sha256(author|quote)[:16]; URL tracking stripped")
    return df


def step3_typing(df: pd.DataFrame, proto: Protocol) -> pd.DataFrame:
    before = len(df)
    # tags already list
    # collected_at already ISO
    # ensure nullable
    for col in ["author_birth_date", "author_birth_location", "author_bio", "author_url"]:
        if col in df.columns:
            df[col] = df[col].where(df[col].notna() & (df[col] != ""), None)
    # api_id to nullable Int64
    if "api_id" in df.columns:
        df["api_id"] = pd.to_numeric(df["api_id"], errors="coerce").astype("Int64")
    proto.log("3. Типизация", before, len(df),
              note="nullable strings, api_id→Int64, dates left as text (site format)")
    return df


def step4_missing(df: pd.DataFrame, proto: Protocol, rejects: list) -> pd.DataFrame:
    before = len(df)
    required = ["quote", "author", "business_key"]

    def is_missing(val):
        if val is None:
            return True
        try:
            if pd.isna(val):
                return True
        except (ValueError, TypeError):
            pass
        if isinstance(val, str) and not val.strip():
            return True
        return False

    mask_ok = pd.Series(True, index=df.index)
    for c in required:
        mask_ok &= ~df[c].map(is_missing)

    bad = df[~mask_ok]
    for _, row in bad.iterrows():
        reasons = []
        for c in required:
            if is_missing(row.get(c)):
                reasons.append(f"missing_required:{c}")
        rejects.append({
            "payload": row.to_dict(),
            "reason": "; ".join(reasons) or "missing_required",
            "step": "4. Пропуски",
        })
    df = df[mask_ok].copy()
    proto.log("4. Пропуски", before, len(df),
              note="обязательные quote/author/business_key → reject; optional → NULL")
    return df


def step5_duplicates(df: pd.DataFrame, proto: Protocol, rejects: list) -> pd.DataFrame:
    before = len(df)
    # sort by collected_at desc so newest first
    if "_collected_at" in df.columns:
        df = df.sort_values("_collected_at", ascending=False)
    # full + business_key
    dup_mask = df.duplicated(subset=["business_key"], keep="first")
    dups = df[dup_mask]
    for _, row in dups.iterrows():
        rejects.append({
            "payload": row.to_dict(),
            "reason": "duplicate_business_key",
            "step": "5. Дубликаты",
        })
    df = df[~dup_mask].copy()
    proto.log("5. Дубликаты", before, len(df),
              note="по business_key, keep newest by _collected_at")
    return df


def step6_business_rules(df: pd.DataFrame, proto: Protocol, rejects: list) -> pd.DataFrame:
    before = len(df)
    rules_broken = []

    def check(row) -> list[str]:
        reasons = []
        q = row.get("quote") or ""
        a = row.get("author") or ""
        # 1. quote length
        if len(q) < 10:
            reasons.append("quote_too_short")
        if len(q) > 2000:
            reasons.append("quote_too_long")
        # 2. author length
        if len(a) < 2:
            reasons.append("author_too_short")
        if len(a) > 200:
            reasons.append("author_too_long")
        # 3. contain letter
        if not re.search(r"[A-Za-zА-Яа-я]", q):
            reasons.append("quote_no_letters")
        # 4. tags non-empty strings
        tags = row.get("tags")
        if tags is not None and not isinstance(tags, list):
            reasons.append("tags_not_list")
        # 5. source must be known
        src = row.get("_source") or ""
        if src not in ("quotes.toscrape.com", "dummyjson.com/quotes"):
            reasons.append("unknown_source")
        # 6. business_key
        bk = row.get("business_key") or ""
        if not re.match(r"^[a-z0-9-]+_[0-9a-f]{16}$", bk):
            reasons.append("bad_business_key")
        # 7. no whitespace left
        if q.strip() != q or a.strip() != a:
            reasons.append("leading_trailing_space")
        return reasons

    keep_idx = []
    for idx, row in df.iterrows():
        rs = check(row)
        if rs:
            rejects.append({
                "payload": row.to_dict(),
                "reason": "; ".join(rs),
                "step": "6. Бизнес-правила",
            })
            rules_broken.append(rs)
        else:
            keep_idx.append(idx)

    df = df.loc[keep_idx].copy()
    proto.log("6. Бизнес-правила", before, len(df),
              note="≥5 rules: len(quote/author), letters, tags type, known source, key format")
    return df


# Main pipeline

def load_raw(raw_dir: Path) -> pd.DataFrame:
    records = []
    for fp in sorted(raw_dir.glob("*.jsonl")):
        with open(fp, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    records.append(json.loads(line))
    return pd.DataFrame(records)


def run_cleaning_pipeline(raw_dir: Path, clean_dir: Path) -> tuple[pd.DataFrame, Protocol, list]:
    proto = Protocol()
    rejects: list[dict] = []

    df = load_raw(raw_dir)
    print(f"Loaded raw: {len(df)} rows from {raw_dir}")

    df = step1_normalize(df, proto)
    df = step2_business_key(df, proto)
    df = step3_typing(df, proto)
    df = step4_missing(df, proto, rejects)
    df = step5_duplicates(df, proto, rejects)
    df = step6_business_rules(df, proto, rejects)

    keep_cols = [
        "business_key", "quote", "author", "tags",
        "author_birth_date", "author_birth_location", "author_bio", "author_url",
        "_source", "_source_url", "_collected_at", "_parser_version", "_status",
        "source_page_url", "api_id",
    ]
    keep_cols = [c for c in keep_cols if c in df.columns]
    df = df[keep_cols].reset_index(drop=True)

    clean_dir.mkdir(parents=True, exist_ok=True)
    out_parquet = clean_dir / "dataset.parquet"
    df.to_parquet(out_parquet, index=False)
    print(f"Saved clean: {out_parquet} ({len(df)} rows)")

    rejects_path = clean_dir / "rejects.jsonl"

    def _serialize(obj):
        if isinstance(obj, dict):
            return {k: _serialize(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_serialize(x) for x in obj]
        if isinstance(obj, float) and pd.isna(obj):
            return None
        try:
            if pd.isna(obj):
                return None
        except (ValueError, TypeError):
            pass
        if hasattr(obj, "item"):
            try:
                return obj.item()
            except Exception:
                return str(obj)
        return obj

    with open(rejects_path, "w", encoding="utf-8") as f:
        for r in rejects:
            r2 = _serialize(r)
            f.write(json.dumps(r2, ensure_ascii=False, default=str) + "\n")
    print(f"Saved rejects: {rejects_path} ({len(rejects)} rows)")

    proto_df = proto.to_df()
    proto_df.to_csv(clean_dir / "cleaning_protocol.csv", index=False)

    return df, proto, rejects


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    run_cleaning_pipeline(root / "raw", root / "clean")
