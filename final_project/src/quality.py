def evaluate(cfg, teams, players, bad, dup, report, previous):
    coverage = len({(p['team_id'], p['season_id']) for p in players}) / max(len(teams), 1)
    total = len(teams) + len(players) + bad + dup
    metrics = {
        'teams': len(teams),
        'players': len(players),
        'coverage': coverage,
        'reject_rate': bad / max(total, 1),
        'duplicate_rate': dup / max(total, 1),
        'error_rate': report['error_rate'],
        'volume_drop': max(0, 1 - total / max(previous or total, 1)),
    }
    rules = {
        'teams': metrics['teams'] >= cfg['min_teams'],
        'players': metrics['players'] >= cfg['min_players'],
        'coverage': coverage >= cfg['min_coverage'],
        'reject_rate': metrics['reject_rate'] <= cfg['max_reject_rate'],
        'duplicate_rate': metrics['duplicate_rate'] <= cfg['max_duplicates'],
        'error_rate': metrics['error_rate'] <= cfg['max_error_rate'],
        'volume_drop': metrics['volume_drop'] <= cfg['max_volume_drop'],
    }
    return (metrics, [k for k, v in rules.items() if not v])
