import argparse
import json
import yaml
import sys
from .observability import *
from .http_client import Client
from . import collect_html, collect_api, clean, quality, storage


def main(mode='incremental', fail=False):
    cfg = yaml.safe_load(Path('config.yaml').read_text())
    run = Run()
    teams = []
    players = []
    bad = dup = 0
    alerts = []
    metrics = {}
    counts = {}
    run.log('start', mode=mode)
    try:
        c = Client(cfg, run, mode)
        if fail:
            c.get('https://httpbin.org/status/503')
        raw = collect_html.collect(c, cfg)
        directory = collect_api.teams(c, cfg)
        teams, bad, dup = clean.team_rows(raw, directory, cfg, run)
        for t in teams:
            try:
                p, b, d = clean.player_rows(collect_api.players(c, cfg, t), t, run)
                players += p
                bad += b
                dup += d
            except Exception as e:
                run.log('source_failure', team=t['abbrev'], season=t['season_id'], reason=str(e))
        previous = load('state/watermark.json', {})
        metrics, alerts = quality.evaluate(
            cfg,
            teams,
            players,
            bad,
            dup,
            run.report(),
            previous.get('volume'),
        )
        if any((e['event'] == 'source_failure' for e in run.events)):
            alerts.append('source_failure')
        counts = storage.store(teams, players, not alerts)
        if not alerts:
            save(
                'state/watermark.json',
                dict(last_season=max((t['season_id'] for t in teams)), volume=len(teams) + len(players) + bad + dup),
            )
    except Exception as e:
        alerts.append(str(e))
        run.log('incident', reason=str(e))
    status = 'red' if alerts else 'green'
    run.log('finish', status=status)
    report = run.report(
        status=status,
        alerts=alerts,
        records=len(teams) + len(players),
        discarded=bad,
        duplicates=dup,
        quality=metrics,
        db_counts=counts,
    )
    save(f'reports/run_report_{run.id}.json', report)
    print(json.dumps(report, ensure_ascii=False))
    return report
if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--mode', choices=['incremental', 'refresh'], default='incremental')
    p.add_argument('--fail', action='store_true')
    a = p.parse_args()
    sys.exit(0 if main(a.mode, a.fail)['status'] == 'green' else 1)
