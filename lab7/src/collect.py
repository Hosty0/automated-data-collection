"""Сбор HTML и API. По умолчанию используются только публичные HTTPS URL."""
import argparse
import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from breaker import Breaker
from detector import detect
from limiter import Limiter
from observability import Log
from paths import ROOT, prepare
from retry import classify, delay

SOURCES = {
    'html': 'https://quotes.toscrape.com',
    'api': 'https://openlibrary.org',
    'diagnostic': 'https://httpbin.org',
}


def load(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def parse_records(body, kind):
    if kind == 'api':
        return json.loads(body)['docs']
    soup = BeautifulSoup(body, 'html.parser')
    return [{'text': node.get_text(strip=True)} for node in soup.select('.quote .text')]


def fetch(session, url, headers, timeout):
    """Считаем байты тела до распаковки gzip; перенаправления не следуем."""
    with session.get(url, headers=headers, timeout=timeout, stream=True,
                     allow_redirects=False) as response:
        raw = response.raw.read(decode_content=False)
        body = gzip.decompress(raw) if response.headers.get('Content-Encoding') == 'gzip' else raw
        return response.status_code, response.headers.copy(), body.decode('utf-8', 'replace'), len(raw)


def worker(kind, base, mode, contact, cache, log, transport=fetch):
    """Один поток владеет лимитером и предохранителем своего домена."""
    host = urlsplit(base).netloc
    polite = mode != 'A'
    optimized = mode == 'C'
    limiter = Limiter(rate=0.5 if kind != 'api' else 1.0)
    breaker = Breaker(pause=15)
    records, updates = [], {}
    discarded = 0
    stopped = False
    ua = f'Lab7Educational/1.0 ({contact})'
    with requests.Session() as session:
        session.headers.update({'User-Agent': ua,
                                'Accept-Encoding': 'gzip' if optimized else 'identity'})
        # robots.txt проверяется даже в режиме A.
        robots_url = base + '/robots.txt'
        start = time.monotonic()
        try:
            status, _, body, size = transport(session, robots_url, {}, 5)
        except (requests.RequestException, OSError) as exc:
            log.emit('robots', host, robots_url, error=str(exc))
            return records, updates, 1, 0, True
        parser = RobotFileParser()
        parser.parse(body.splitlines() if status == 200 else [])
        limiter.crawl = parser.crawl_delay(ua) or 0
        rate = parser.request_rate(ua)
        if rate and rate.seconds and rate.requests:
            limiter.rate = min(limiter.rate, rate.requests / rate.seconds)
        log.emit('robots', host, robots_url, status, (time.monotonic()-start)*1000,
                 bytes=size, crawl_delay=limiter.crawl, request_rate=str(rate),
                 sitemaps=parser.site_maps())
        if status not in (200, 404):
            return records, updates, 1, 0, True
        limiter.last = time.monotonic()
        if kind == 'html':
            paths = [f'/page/{i}/' for i in range(1, 5)]
        elif kind == 'api':
            paths = [f'/search.json?q=subject%3Afantasy&page={i}&limit=10&fields=key,title'
                     for i in range(1, 5)]
        else:
            # Реальные HTTP-ответы тренировочного сервиса.
            paths = ['/etag/lab7-v3', '/status/404', '/status/500',
                     '/status/500?case=2', '/gzip']

        # Инкрементальный обход только по опубликованному lastmod.
        lastmods = {}
        if kind != 'diagnostic':
            for sitemap in (parser.site_maps() or [])[:1]:
                if urlsplit(sitemap).netloc != host or not parser.can_fetch(ua, sitemap):
                    continue
                if not limiter.acquire(time.monotonic() + 30):
                    continue
                started = time.monotonic()
                try:
                    code, _, xml, size = transport(session, sitemap, {}, 5)
                    log.emit('request', host, sitemap, code,
                             (time.monotonic() - started) * 1000, 1, size)
                    if code == 200:
                        for entry in ET.fromstring(xml).findall('{*}url'):
                            loc = entry.findtext('{*}loc')
                            modified = entry.findtext('{*}lastmod')
                            if loc and modified:
                                lastmods[loc] = modified
                    if code in (401, 403, 429):
                        return records, updates, discarded, breaker.activations, True
                except (requests.RequestException, OSError, ET.ParseError) as exc:
                    log.emit('sitemap_error', host, sitemap, error=str(exc))

        for path in paths:
            url = base + path
            allowed = parser.can_fetch(ua, url)
            log.emit('policy', host, url, allowed=allowed)
            if not allowed:
                discarded += 1
                continue
            if polite and not breaker.allow():
                log.emit('breaker_skip', host, url)
                if path != '/gzip' or kind != 'diagnostic':
                    discarded += 1
                    continue
                time.sleep(max(0, breaker.until - time.monotonic()))
                breaker.allow()
            if breaker.state == 'half-open':
                log.emit('breaker_transition', host, url, state='half-open')
            deadline = time.monotonic() + 30
            old = cache.get(url, {})
            if optimized and lastmods.get(url) and old.get('lastmod') == lastmods[url]:
                records.extend(old.get('records', []))
                log.emit('incremental_skip', host, url)
                continue
            headers = {}
            if optimized and old.get('etag'):
                headers['If-None-Match'] = old['etag']
            elif optimized and old.get('modified'):
                headers['If-Modified-Since'] = old['modified']
            for attempt in range(1, 4 if polite else 2):
                # Даже A соблюдает явно опубликованные ограничения robots.
                if polite or limiter.crawl or rate or kind == 'api':
                    if not limiter.acquire(deadline):
                        discarded += 1
                        break
                started = time.monotonic()
                status, response_headers, body, size = None, {}, '', 0
                try:
                    status, response_headers, body, size = transport(
                        session, url, headers, min(5, max(0.1, deadline-started)))
                except (requests.RequestException, OSError) as exc:
                    log.emit('transport_error', host, url, error=str(exc))
                ms = (time.monotonic() - started) * 1000
                limiter.observe(ms / 1000, status)
                error, retry = classify(status)
                verdict = detect(status, body, kind)
                wait, source = delay(attempt, response_headers.get('Retry-After')) if retry else (0, 'none')
                before = breaker.state
                if polite:
                    breaker.observe(retry)
                log.emit('request', host, url, status, ms, attempt, size, error,
                         delay=wait, delay_source=source, verdict=verdict)
                if before != breaker.state:
                    log.emit('breaker_transition', host, url, state=breaker.state)
                if verdict != 'ok':
                    incident = log.root / 'logs/incidents' / f'{mode}_{kind}_{time.time_ns()}.json'
                    save(incident, {'url': url, 'headers': dict(response_headers), 'body': body, 'verdict': verdict})
                    log.emit('incident', host, url, status, error=verdict)
                if verdict == 'block' or status == 401:
                    discarded += 1
                    stopped = True
                    break
                if status == 304 and old:
                    records.extend(old.get('records', []))
                    break
                if status == 200 and verdict == 'ok':
                    parsed = parse_records(body, kind) if kind != 'diagnostic' else []
                    records.extend(parsed)
                    updates[url] = {'etag': response_headers.get('ETag'),
                                    'modified': response_headers.get('Last-Modified'), 'records': parsed, 'lastmod': lastmods.get(url)}
                    break
                if (not polite or not retry or breaker.state == 'open' or attempt == 3
                        or time.monotonic() + wait >= deadline):
                    discarded += 1
                    # Не отправляем следующие URL при ограничении скорости.
                    if status == 429:
                        stopped = True
                    break
                time.sleep(wait)
            if stopped:
                break
    return records, updates, discarded, breaker.activations, stopped


def run(mode, contact, root=ROOT, transport=fetch):
    prepare(root)
    log = Log(mode, root)
    state = root / 'state/etags.json'
    cache = load(state)
    records = []
    discarded = activations = 0
    stopped = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(worker, kind, base, mode, contact, cache, log, transport)
                for kind, base in SOURCES.items()]
        for job in jobs:
            rows, updates, lost, acts, blocked = job.result()
            records.extend(rows)
            cache.update(updates)
            discarded += lost
            activations += acts
            stopped |= blocked
    save(state, cache)
    save(root / "state/watermark.json", {url: row["lastmod"] for url, row in cache.items()
                                         if row.get("lastmod")})
    save(root / 'reports' / f'records_{mode}.json', records)
    report = log.report(len(records), discarded, activations)
    print(mode, json.dumps(report, ensure_ascii=False))
    return stopped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['A', 'B', 'C'], default='B')
    args = parser.parse_args()
    contact = 'student@example.com'  # Укажите свою электронную почту
    return 2 if run(args.mode, contact) else 0


if __name__ == '__main__':
    raise SystemExit(main())
