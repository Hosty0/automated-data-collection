import sqlite3
from pathlib import Path
import pandas as pd
from .observability import now


def init():
    db = sqlite3.connect('db/warehouse.db')
    db.executescript(Path('db/schema.sql').read_text())
    return db


def store(teams, players, publish):
    db = init()
    for table, rows, keys, source in [
        ('team_seasons', teams, ['team_id', 'season_id'], 'Scrape This Site'),
        ('player_seasons', players, ['player_id', 'team_id', 'season_id'], 'NHL'),
    ]:
        if not rows:
            continue
        enriched = [dict(
            r,
            source=source,
            collected_at=now(),
            updated_at=now(),
            parser_version='1.0',
        ) for r in rows]
        pd.DataFrame(enriched).to_parquet('clean/' + table + '.parquet', index=False)
        if publish:
            cols = list(enriched[0])
            updates = [c for c in cols if c not in keys and c != 'collected_at']
            sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join(('?' for c in cols))}) ON CONFLICT ({','.join(keys)}) DO UPDATE SET " + ','.join((f'{c}=excluded.{c}' for c in updates))
            db.executemany(sql, [[r[c] for c in cols] for r in enriched])
    if publish:
        db.commit()
        pd.read_sql_query('SELECT * FROM team_analysis', db).to_parquet('mart/team_analysis.parquet', index=False)
    counts = {t: db.execute('SELECT COUNT(*) FROM ' + t).fetchone()[0] for t in ['team_seasons', 'player_seasons']}
    db.close()
    return counts
