"""Потокобезопасный JSONL-журнал и агрегирование метрик."""
import json
import math
import statistics
import time
from collections import Counter
from threading import Lock
from paths import ROOT, prepare


class Log:
    def __init__(self, run, root=ROOT):
        prepare(root)
        self.root = root
        self.run = run
        self.rows = []
        self.start = time.monotonic()
        self.lock = Lock()
        self.path = root / 'logs' / f'run_{run}.jsonl'
        self.path.write_text('', encoding='utf-8')

    def emit(self, event, host='', url='', status=None, ms=0, attempt=0,
             bytes=0, error=None, **extra):
        row = dict(ts=time.time(), run_id=self.run, event=event, host=host,
                   url=url, status=status, ms=ms, attempt=attempt, bytes=bytes,
                   error=error, **extra)
        with self.lock:
            self.rows.append(row)
            with self.path.open('a', encoding='utf-8') as file:
                file.write(json.dumps(row, ensure_ascii=False) + '\n')

    def report(self, records, discarded, activations):
        rows = [r for r in self.rows if r['event'] in ('request', 'robots')]
        n = len(rows)
        lat = sorted(r['ms'] for r in rows)
        codes = Counter(str(r['status']) for r in rows)
        errors = sum(r['status'] is None or r['status'] >= 400 for r in rows)
        data = dict(requests=n, codes=dict(codes), error_rate=errors / max(n, 1),
                    rate_block=(codes['429'] + codes['403']) / max(n, 1),
                    retries=sum(r['attempt'] > 1 for r in rows),
                    median_ms=statistics.median(lat) if lat else 0,
                    p95_ms=lat[math.ceil(0.95 * n) - 1] if n else 0,
                    traffic=sum(r['bytes'] for r in rows), not_modified=codes['304'],
                    activations=activations, records=records, discarded=discarded,
                    duration=round(time.monotonic() - self.start, 3))
        history_path = self.root / 'state' / f'history_{self.run}.json'
        history = json.loads(history_path.read_text(encoding='utf-8')) if history_path.exists() else []
        data['mean_bytes'] = data['traffic'] / max(n, 1)
        checks = {'errors > 10%': data['error_rate'] > 0.1,
                  '429/403 > 0': data['rate_block'] > 0,
                  'p95 > 1000ms': data['p95_ms'] > 1000,
                  'breaker > 0': activations > 0,
                  'records < 30': records < 30,
                  'incident': any(r['event'] == 'incident' for r in self.rows)}
        for key, threshold in [('records', 0.2), ('mean_bytes', 0.3)]:
            if history:
                baseline = statistics.median(row[key] for row in history)
                checks[f'history {key}'] = abs(data[key] - baseline) > threshold * baseline
        history_path.write_text(json.dumps((history + [data])[-20:], indent=2), encoding='utf-8')
        data['alerts'] = [key for key, value in checks.items() if value]
        data['status'] = 'red' if data['alerts'] else 'green'
        (self.root / 'reports' / f'run_report_{self.run}.json').write_text(
            json.dumps(data, indent=2), encoding='utf-8')
        return data
