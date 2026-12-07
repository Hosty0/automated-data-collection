"""
Слой mart: аналитические представления, партиции по дате, графики.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "clean" / "dataset.parquet"
MART = ROOT / "mart"
VIEWS = MART / "views"
SNAP = MART / "snapshots"


def build_views(df: pd.DataFrame) -> None:
    VIEWS.mkdir(parents=True, exist_ok=True)

    by_author = (
        df.groupby("author", as_index=False)
        .agg(quotes_count=("business_key", "count"), n_sources=("_source", "nunique"))
        .sort_values("quotes_count", ascending=False)
    )
    by_author.to_parquet(VIEWS / "by_author.parquet", index=False)

    tags_exploded = df.explode("tags").dropna(subset=["tags"])
    by_tag = (
        tags_exploded.groupby("tags", as_index=False)
        .agg(usage_count=("business_key", "count"))
        .sort_values("usage_count", ascending=False)
    )
    by_tag.to_parquet(VIEWS / "by_tag.parquet", index=False)

    tmp = df.copy()
    tmp["quote_len"] = tmp["quote"].str.len()
    by_source = tmp.groupby("_source", as_index=False).agg(
        n=("business_key", "count"),
        avg_len=("quote_len", "mean"),
        median_len=("quote_len", "median"),
    )
    by_source.to_parquet(VIEWS / "by_source.parquet", index=False)
    print(f"views: by_author={len(by_author)}, by_tag={len(by_tag)}, by_source={len(by_source)}")


def build_snapshots(df: pd.DataFrame) -> None:
    SNAP.mkdir(parents=True, exist_ok=True)
    tmp = df.copy()
    tmp["_dt"] = pd.to_datetime(tmp["_collected_at"], utc=True).dt.strftime("%Y-%m-%d")
    for dt, g in tmp.groupby("_dt"):
        part = SNAP / f"dt={dt}"
        part.mkdir(parents=True, exist_ok=True)
        g.drop(columns=["_dt"], errors="ignore").to_parquet(part / "part.parquet", index=False)
        print(f"snapshot dt={dt}: {len(g)} rows")


def build_charts(df: pd.DataFrame) -> None:
    MART.mkdir(parents=True, exist_ok=True)
    by_author = pd.read_parquet(VIEWS / "by_author.parquet").head(15)
    by_tag = pd.read_parquet(VIEWS / "by_tag.parquet").head(15)
    by_source = pd.read_parquet(VIEWS / "by_source.parquet")

    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    axes[0].barh(by_author["author"][::-1], by_author["quotes_count"][::-1], color="steelblue")
    axes[0].set_title("Top-15 authors by quote count")
    axes[0].set_xlabel("Quotes")
    axes[1].barh(by_tag["tags"][::-1], by_tag["usage_count"][::-1], color="seagreen")
    axes[1].set_title("Top-15 tags")
    axes[1].set_xlabel("Usage")
    plt.tight_layout()
    fig.savefig(MART / "top_authors_tags.png", dpi=120)
    plt.close(fig)

    fig2, ax = plt.subplots(figsize=(6, 4))
    ax.bar(by_source["_source"].astype(str), by_source["n"], color=["#4c72b0", "#dd8452"])
    ax.set_title("Records by source")
    ax.set_ylabel("Count")
    plt.xticks(rotation=15, ha="right")
    plt.tight_layout()
    fig2.savefig(MART / "by_source.png", dpi=120)
    plt.close(fig2)

    fig3, ax = plt.subplots(figsize=(7, 4))
    tmp = df.copy()
    tmp["quote_len"] = tmp["quote"].str.len()
    for src, g in tmp.groupby("_source"):
        ax.hist(g["quote_len"], bins=20, alpha=0.6, label=str(src))
    ax.set_title("Quote length distribution by source")
    ax.set_xlabel("Length")
    ax.legend()
    plt.tight_layout()
    fig3.savefig(MART / "quote_length_dist.png", dpi=120)
    plt.close(fig3)
    print("charts saved: top_authors_tags.png, by_source.png, quote_length_dist.png")


def main() -> None:
    if not CLEAN.exists():
        raise SystemExit(f"Нет {CLEAN}. Сначала: python src/clean.py")
    df = pd.read_parquet(CLEAN)
    print(f"clean rows: {len(df)}")
    build_views(df)
    build_snapshots(df)
    build_charts(df)
    print("mart готов.")


if __name__ == "__main__":
    main()
