"""Сравнение фактических прогонов и построение графиков."""
import json
from paths import ROOT
import matplotlib.pyplot as plt


def main():
    reports = ROOT / 'reports'
    data = {mode: json.loads((reports / f'run_report_{mode}.json').read_text(encoding='utf-8'))
            for mode in 'ABC'}
    lines = ['| Метрика | A | B | C |', '|---|---:|---:|---:|']
    for key in ('requests', 'duration', 'traffic', 'error_rate', 'retries', 'not_modified',
                'activations', 'records', 'discarded', 'median_ms', 'p95_ms'):
        lines.append('| ' + key + ' | ' + ' | '.join(str(data[m][key]) for m in 'ABC') + ' |')
    lines.append(f"\nЦена вежливости B−A: {data['B']['duration']-data['A']['duration']:.3f} с.")
    if data['B']['traffic']:
        lines.append(f"Экономия трафика C относительно B: {100*(1-data['C']['traffic']/data['B']['traffic']):.2f}%.")
    (reports / 'comparison.md').write_text('\n'.join(lines), encoding='utf-8')
    for mode in 'ABC':
        rows = [json.loads(line) for line in (ROOT / 'logs' / f'run_{mode}.jsonl').read_text(encoding='utf-8').splitlines()]
        rows = [r for r in rows if r['event'] in ('request', 'robots')]
        plt.hist([r['ms'] for r in rows], alpha=0.5, label=mode)
    plt.xlabel('Latency, ms'); plt.ylabel('Requests'); plt.legend(); plt.savefig(reports / 'latency.png'); plt.close()
    for mode in 'ABC':
        rows = [json.loads(line) for line in (ROOT / 'logs' / f'run_{mode}.jsonl').read_text(encoding='utf-8').splitlines()]
        rows = [r for r in rows if r['event'] in ('request', 'robots')]
        if rows:
            plt.scatter([r['ts']-rows[0]['ts'] for r in rows], [r['status'] or 0 for r in rows], label=mode)
    plt.xlabel('Time, s'); plt.ylabel('HTTP status (0 = network error)'); plt.legend(); plt.savefig(reports / 'statuses.png'); plt.close()


if __name__ == '__main__':
    main()
