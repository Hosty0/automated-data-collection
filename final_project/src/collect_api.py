import json
from urllib.parse import urlencode



def teams(client, cfg):
    """Read the team directory using offset pagination."""
    rows = []
    seen_ids = set()
    start = 0
    limit = cfg.get('api_page_size', 100)

    for _ in range(cfg.get('max_api_pages', 100)):
        query = urlencode({'start': start, 'limit': limit})
        payload = json.loads(client.get(f"{cfg['api']}?{query}"))
        page = payload['data']
        total = payload.get('total')

        if not page:
            if total is not None and start < int(total):
                raise RuntimeError('API returned an empty page before total')
            return rows

        for team in page:
            team_id = team['id']
            if team_id in seen_ids:
                raise RuntimeError(f'Repeated API team ID: {team_id}')
            seen_ids.add(team_id)
            rows.append(team)

        start += len(page)
        if total is not None and start >= int(total):
            return rows
        if total is None and len(page) < limit:
            return rows

    raise RuntimeError('API pagination limit exceeded')



def players(client, cfg, team):
    """Club stats returns a complete roster for one regular season."""
    url = f"{cfg['club']}/{team['abbrev']}/{team['season_id']}/2"
    return json.loads(client.get(url))['skaters']
