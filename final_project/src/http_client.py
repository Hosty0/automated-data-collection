import os
import time
import random
import hashlib
import requests
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from email.utils import parsedate_to_datetime
from .observability import *


class Client:

    def __init__(self, cfg, run, mode):
        self.cfg = cfg
        self.run = run
        self.mode = mode
        self.s = requests.Session()
        self.last = {}
        self.robots = {}
        self.fail = {}
        self.cache = load('state/etags.json', {})
        Path('state/cache').mkdir(exist_ok=True)
        contact = os.getenv('PIPELINE_CONTACT', '')
        if '@' not in contact:
            raise ValueError('Set PIPELINE_CONTACT to real email')
        self.ua = f'NHLStudy/1.0 (+mailto:{contact})'
        self.s.headers.update({'User-Agent': self.ua, 'Accept-Encoding': 'gzip, deflate'})

    def request(self, url, headers=None, delay=0):
        host = urlsplit(url).netloc
        if self.fail.get(host, 0) >= 3:
            raise RuntimeError('Circuit open: ' + host)
        for attempt in range(self.cfg['retries'] + 1):
            time.sleep(max(0, max(delay, self.cfg['delay']) + random.random() * 0.3 - (time.monotonic() - self.last.get(host, 0))))
            t = time.monotonic()
            r = None
            try:
                r = self.s.get(url, headers=headers, timeout=30, allow_redirects=False)
                status = r.status_code
            except requests.RequestException:
                status = 0
            self.last[host] = time.monotonic()
            self.run.log('request', url=url, status=status, attempt=attempt, ms=(time.monotonic() - t) * 1000, bytes=len(r.content) if r is not None else 0)
            if status in (200, 304, 404):
                self.fail[host] = 0
                return r
            if status not in (0, 408, 429, 500, 502, 503, 504):
                raise RuntimeError(f'HTTP {status}: {url}')
            self.fail[host] = self.fail.get(host, 0) + 1
            if attempt == self.cfg['retries'] or self.fail[host] >= 3:
                break
            wait = 2 ** attempt + random.random()
            ra = r.headers.get('Retry-After') if r is not None else None
            if ra:
                try:
                    wait = max(wait, float(ra))
                except ValueError:
                    wait = max(wait, parsedate_to_datetime(ra).timestamp() - time.time())
            if wait > 120:
                raise RuntimeError('Retry-After exceeds budget; defer')
            time.sleep(wait)
        raise RuntimeError('Temporary failure: ' + url)

    def get(self, url):
        host = urlsplit(url).netloc
        key = hashlib.sha256(url.encode()).hexdigest()
        p = Path('state/cache') / key
        if host not in self.robots:
            r = self.request('https://' + host + '/robots.txt')
            rp = RobotFileParser()
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            self.robots[host] = rp
        rp = self.robots[host]
        if not rp.can_fetch(self.ua, url):
            raise RuntimeError('robots disallows ' + url)
        if self.mode == 'incremental' and p.exists():
            self.run.log('cache_hit', url=url)
            return p.read_text(encoding='utf8')
        old = self.cache.get(key, {})
        h = {k: v for k, v in [('If-None-Match', old.get('etag')), ('If-Modified-Since', old.get('modified'))] if v and p.exists()}
        r = self.request(url, h, rp.crawl_delay(self.ua) or rp.crawl_delay('*') or 0)
        if r.status_code == 404:
            raise RuntimeError('Not found ' + url)
        if r.status_code == 304:
            return p.read_text(encoding='utf8')
        append('raw/responses.jsonl', dict(url=url, source=host, collected_at=now(), run_id=self.run.id, body=r.text, parser_version='1.0'))
        p.write_text(r.text, encoding='utf8')
        self.cache[key] = dict(etag=r.headers.get('ETag'), modified=r.headers.get('Last-Modified'))
        save('state/etags.json', self.cache)
        return r.text
