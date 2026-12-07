"""
Загрузка clean → SQLite с UPSERT, демонстрация идемпотентности и SCD2 истории.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
# use /tmp to avoid occasional overlayfs I/O quirks in the sandbox; copy to db/ at end
DB_PATH = Path("/tmp/lab6_warehouse.db")
FINAL_DB = ROOT / "db" / "warehouse.db"
SCHEMA = ROOT / "db" / "schema.sql"
CLEAN = ROOT / "clean" / "dataset.parquet"
REJECTS = ROOT / "clean" / "rejects.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    conn.commit()


def load_rejects(conn: sqlite3.Connection) -> int:
    if not REJECTS.exists():
        return 0
    rows = []
    with open(REJECTS, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            rows.append((
                json.dumps(r.get("payload"), ensure_ascii=False, default=str),
                r.get("reason", ""),
                r.get("step", ""),
            ))
    if not rows:
        return 0
    conn.executemany(
        "INSERT INTO rejects (payload_json, reason, step) VALUES (?, ?, ?)",
        rows,
    )
    conn.commit()
    return len(rows)


def upsert_quotes(conn: sqlite3.Connection, df: pd.DataFrame) -> dict:
    """
    UPSERT по business_key.
    Обновляем только если изменились значимые поля; updated_at меняется только тогда.
    Пишем историю SCD2.
    """
    stats = {"inserted": 0, "updated": 0, "unchanged": 0, "history_rows": 0}
    ts = now_iso()

    for _, row in df.iterrows():
        bk = row["business_key"]
        quote = row["quote"]
        author = row["author"]
        _tags = row.get("tags")
        if _tags is None:
            _tags = []
        elif hasattr(_tags, "tolist"):
            _tags = _tags.tolist()
        tags_json = json.dumps(list(_tags) if _tags is not None else [], ensure_ascii=False)
        source = row.get("_source") or ""
        source_url = row.get("_source_url")
        parser_version = row.get("_parser_version")
        collected_at = row.get("_collected_at") or ts
        author_birth_date = row.get("author_birth_date")
        author_birth_location = row.get("author_birth_location")
        author_bio = row.get("author_bio")
        author_url = row.get("author_url")
        api_id = row.get("api_id")
        if pd.isna(api_id):
            api_id = None
        else:
            api_id = int(api_id)

        cur = conn.execute(
            "SELECT quote, author, tags_json, updated_at FROM quotes WHERE business_key = ?",
            (bk,),
        )
        existing = cur.fetchone()

        if existing is None:
            # INSERT
            conn.execute(
                """
                INSERT INTO quotes (
                    business_key, quote, author, tags_json,
                    author_birth_date, author_birth_location, author_bio, author_url,
                    source, source_url, parser_version, collected_at, updated_at, api_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    bk, quote, author, tags_json,
                    author_birth_date, author_birth_location, author_bio, author_url,
                    source, source_url, parser_version, collected_at, ts, api_id,
                ),
            )
            # history current
            conn.execute(
                """
                INSERT INTO quotes_history (
                    business_key, quote, author, tags_json, source, collected_at,
                    valid_from, valid_to, is_current
                ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 1)
                """,
                (bk, quote, author, tags_json, source, collected_at, ts),
            )
            stats["inserted"] += 1
            stats["history_rows"] += 1
        else:
            old_quote, old_author, old_tags, old_updated = existing
            changed = (old_quote != quote) or (old_author != author) or (old_tags != tags_json)
            if changed:
                # close previous history
                conn.execute(
                    """
                    UPDATE quotes_history
                    SET valid_to = ?, is_current = 0
                    WHERE business_key = ? AND is_current = 1
                    """,
                    (ts, bk),
                )
                # new history row
                conn.execute(
                    """
                    INSERT INTO quotes_history (
                        business_key, quote, author, tags_json, source, collected_at,
                        valid_from, valid_to, is_current
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 1)
                    """,
                    (bk, quote, author, tags_json, source, collected_at, ts),
                )
                # update main
                conn.execute(
                    """
                    UPDATE quotes SET
                        quote = ?, author = ?, tags_json = ?,
                        author_birth_date = ?, author_birth_location = ?,
                        author_bio = ?, author_url = ?,
                        source = ?, source_url = ?, parser_version = ?,
                        collected_at = ?, updated_at = ?, api_id = ?
                    WHERE business_key = ?
                    """,
                    (
                        quote, author, tags_json,
                        author_birth_date, author_birth_location, author_bio, author_url,
                        source, source_url, parser_version, collected_at, ts, api_id,
                        bk,
                    ),
                )
                stats["updated"] += 1
                stats["history_rows"] += 1
            else:
                stats["unchanged"] += 1

        # tags normalization
        tags = row.get("tags")
        if tags is None:
            tags = []
        elif hasattr(tags, "tolist"):
            tags = tags.tolist()
        for tag in (tags or []):
            conn.execute("INSERT OR IGNORE INTO tags (tag) VALUES (?)", (tag,))
            tid = conn.execute("SELECT tag_id FROM tags WHERE tag = ?", (tag,)).fetchone()[0]
            conn.execute(
                "INSERT OR IGNORE INTO quote_tags (business_key, tag_id) VALUES (?, ?)",
                (bk, tid),
            )

    conn.commit()
    return stats


def count_rows(conn: sqlite3.Connection) -> dict:
    return {
        "quotes": conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0],
        "history": conn.execute("SELECT COUNT(*) FROM quotes_history").fetchone()[0],
        "rejects": conn.execute("SELECT COUNT(*) FROM rejects").fetchone()[0],
        "tags": conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0],
    }


def demo_constraints(conn: sqlite3.Connection) -> list[str]:
    """Попытки нарушить CHECK и UNIQUE — должны быть отвергнуты."""
    results = []
    # 1. too short quote
    try:
        conn.execute(
            """
            INSERT INTO quotes (business_key, quote, author, tags_json, source, collected_at, updated_at)
            VALUES ('badkey_0000000000000001', 'short', 'A', '[]', 'test', ?, ?)
            """,
            (now_iso(), now_iso()),
        )
        conn.commit()
        results.append("CHECK length(quote) — UNEXPECTEDLY ACCEPTED")
    except sqlite3.IntegrityError as e:
        results.append(f"CHECK length(quote) — rejected: {e}")
        conn.rollback()

    # 2. duplicate PK
    try:
        # take any existing key
        row = conn.execute("SELECT business_key FROM quotes LIMIT 1").fetchone()
        if row:
            conn.execute(
                """
                INSERT INTO quotes (business_key, quote, author, tags_json, source, collected_at, updated_at)
                VALUES (?, 'Another quote that is long enough', 'Someone', '[]', 'test', ?, ?)
                """,
                (row[0], now_iso(), now_iso()),
            )
            conn.commit()
            results.append("UNIQUE/PK business_key — UNEXPECTEDLY ACCEPTED")
        else:
            results.append("UNIQUE/PK — skipped (empty table)")
    except sqlite3.IntegrityError as e:
        results.append(f"UNIQUE/PK business_key — rejected: {e}")
        conn.rollback()

    return results


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=int, default=1, help="run number for demo (1/2/3)")
    parser.add_argument("--mutate", action="store_true", help="mutate 2 records before load (for run 3)")
    args = parser.parse_args()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    df = pd.read_parquet(CLEAN)
    print(f"Loaded clean parquet: {len(df)} rows")

    if args.mutate:
        # change 2 quotes to demonstrate history
        idxs = df.index[:2]
        for i in idxs:
            df.at[i, "quote"] = df.at[i, "quote"] + " [UPDATED IN RUN 3]"
        print("Mutated 2 records for history demo")

    # clear rejects only on first run to avoid accumulation in demo
    if args.run == 1:
        conn.execute("DELETE FROM rejects")
        conn.commit()

    rej_n = load_rejects(conn)
    print(f"Loaded rejects: {rej_n}")

    before = count_rows(conn)
    stats = upsert_quotes(conn, df)
    after = count_rows(conn)

    print(f"\n=== Run {args.run} stats ===")
    print(f"UPSERT: inserted={stats['inserted']}, updated={stats['updated']}, unchanged={stats['unchanged']}")
    print(f"History rows added: {stats['history_rows']}")
    print(f"Counts before: {before}")
    print(f"Counts after:  {after}")

    if args.run == 1:
        print("\n=== Constraint demos ===")
        for r in demo_constraints(conn):
            print(" ", r)

    conn.close()
    # persist to project tree
    import shutil
    FINAL_DB.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DB_PATH, FINAL_DB)
    print(f"Copied DB to {FINAL_DB}")


if __name__ == "__main__":
    main()
