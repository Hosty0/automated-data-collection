from collections import deque
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

FIELDS = ['name', 'year', 'wins', 'losses', 'ot-losses', 'pct', 'gf', 'ga', 'diff']



def parse(body):
    """Extract team rows and retain the page for pagination discovery."""
    soup = BeautifulSoup(body, 'html.parser')
    rows = []

    for tr in soup.select('tr.team'):
        row = {}
        for field in FIELDS:
            cell = tr.select_one('.' + field)
            row[field] = cell.get_text(strip=True) if cell else ''
        rows.append(row)

    if not rows:
        raise ValueError('No HTML rows')
    return rows, soup



def canonical_url(url):
    parts = urlsplit(url)
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    if params.get('page_num') == '1':
        params.pop('page_num')
    return urlunsplit((parts.scheme, parts.netloc, parts.path,
                       urlencode(sorted(params.items())), ''))



def collect(client, cfg):
    """Follow pagination links once, without leaving the configured listing."""
    base = urlsplit(cfg['html'])
    first = canonical_url(cfg['html'])
    queue = deque([first])
    scheduled = {first}
    rows = []
    page_signatures = set()

    while queue:
        url = queue.popleft()
        part, soup = parse(client.get(url))
        signature = tuple(tuple(row[field] for field in FIELDS) for row in part)
        if signature in page_signatures:
            raise RuntimeError(f'Repeated HTML page: {url}')
        page_signatures.add(signature)
        rows.extend(part)

        for link in soup.select('ul.pagination a[href]'):
            candidate = canonical_url(urljoin(url, link['href']))
            target = urlsplit(candidate)
            if (target.scheme, target.netloc, target.path) != (
                base.scheme, base.netloc, base.path
            ):
                continue
            if candidate in scheduled:
                continue
            if len(scheduled) >= cfg.get('max_html_pages', 100):
                raise RuntimeError('HTML pagination limit exceeded')
            scheduled.add(candidate)
            queue.append(candidate)

    return rows
