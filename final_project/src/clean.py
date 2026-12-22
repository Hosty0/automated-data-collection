import re
from .contract import Team, Player
from .observability import append, now


def norm(s):
    return re.sub('[^a-z0-9]', '', s.lower())


def reject(run, kind, row, e):
    append(
        'clean/rejects.jsonl',
        dict(run_id=run.id, time=now(), kind=kind, row=row, reason=str(e)),
    )


def team_rows(raw, directory, cfg, run):
    out = []
    bad = dup = 0
    seen = set()
    for r in raw:
        try:
            y = int(r['year'])
            if not cfg['start_year'] <= y <= cfg['end_year']:
                continue
            cand = [x for x in directory if norm(x.get('fullName', '')) == norm(r['name'])]
            if norm(r['name']) == 'winnipegjets':
                cand = [x for x in directory if x.get('triCode') == ('WIN' if y < 2011 else 'WPG')]
            if len(cand) != 1:
                raise ValueError('unresolved team')
            t = cand[0]
            a = Team(
                team_id=t['id'],
                season_id=y * 10000 + y + 1,
                team_name=r['name'],
                abbrev=t['triCode'],
                wins=r['wins'],
                losses=r['losses'],
                ot_losses=r['ot-losses'] or None,
                win_pct=r['pct'],
                goals_for=r['gf'],
                goals_against=r['ga'],
                goal_difference=r['diff'],
            ).model_dump()
            k = (a['team_id'], a['season_id'])
            if k in seen:
                dup += 1
                continue
            seen.add(k)
            out.append(a)
        except Exception as e:
            bad += 1
            reject(run, 'team', r, e)
    return (out, bad, dup)


def player_rows(raw, t, run):
    out = []
    bad = dup = 0
    seen = set()
    for r in raw:
        try:
            a = Player(
                player_id=r['playerId'],
                team_id=t['team_id'],
                season_id=t['season_id'],
                position=r['positionCode'],
                games_played=r['gamesPlayed'],
                goals=r['goals'],
                assists=r['assists'],
                points=r['points'],
            ).model_dump()
            if a['player_id'] in seen:
                dup += 1
                continue
            seen.add(a['player_id'])
            out.append(a)
        except Exception as e:
            bad += 1
            reject(run, 'player', r, e)
    return (out, bad, dup)
