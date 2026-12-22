import json
import time
import uuid
import statistics
import math
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter


def now():
    return datetime.now(timezone.utc).isoformat()


def append(p, o):
    with open(p, 'a', encoding='utf8') as f:
        f.write(json.dumps(o, ensure_ascii=False) + '\n')


def save(p, o):
    p = Path(p)
    t = p.with_suffix('.tmp')
    t.write_text(json.dumps(o, ensure_ascii=False, indent=2), encoding='utf8')
    t.replace(p)


def load(p, d):
    return json.loads(Path(p).read_text(encoding='utf8')) if Path(p).exists() else d


class Run:

    def __init__(self):
        self.id = uuid.uuid4().hex
        self.start = time.monotonic()
        self.events = []

    def log(self, event, **kw):
        e = dict(event=event, time=now(), run_id=self.id, **kw)
        self.events.append(e)
        append(f'logs/run_{self.id}.jsonl', e)

    def report(self, **kw):
        r = [e for e in self.events if e['event'] == 'request']
        n = len(r)
        ms = sorted((e['ms'] for e in r))
        c = Counter((str(e['status']) for e in r))
        return dict(
            run_id=self.id,
            requests=n,
            codes=dict(c),
            error_rate=sum((e['status'] not in (200, 304) for e in r)) / max(n, 1),
            retries=sum((e['attempt'] > 0 for e in r)),
            median_ms=statistics.median(ms) if n else 0,
            p95_ms=ms[math.ceil(0.95 * n) - 1] if n else 0,
            traffic=sum((e['bytes'] for e in r)),
            not_modified=c['304'],
            duration=time.monotonic() - self.start,
            **kw,
        )
