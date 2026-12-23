"""Restore Neo4j import CSV files from the distributed read-only SQLite snapshot."""
import argparse
import csv
import datetime
import json
import os
import sqlite3
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, default=Path(__file__).resolve().parent / 'bundle')
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    bundle = args.bundle.resolve()
    out = (args.output_dir or bundle).resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((bundle / 'manifest.json').read_text(encoding='utf-8'))
    logfile = out / 'export_csv_progress.log'

    def log(event, **fields):
        with logfile.open('a', encoding='utf-8') as f:
            f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds') + ' ' + event + ' ' + json.dumps(fields) + '\n')

    log('STARTED', stage='export base graph; model_api_calls=0')
    specs = [('nodes.csv', ['id', 'label', 'properties_json'],
              'SELECT id,label,props_json FROM nodes ORDER BY rowid', manifest['total_nodes']),
             ('relationships.csv', ['id', 'source', 'target', 'type', 'properties_json'],
              'SELECT id,source,target,type,props_json FROM edges ORDER BY rowid', manifest['total_relationships'])]
    try:
        with sqlite3.connect((bundle / 'graph.sqlite').as_uri() + '?mode=ro', uri=True) as con:
            for name, headers, query, total in specs:
                final = out / name
                if final.exists():
                    raise FileExistsError(f'{final} exists; choose another --output-dir to avoid overwriting')
                part = out / (name + '.part')
                completed = 0
                with part.open('w', encoding='utf-8', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    for row in con.execute(query):
                        writer.writerow(row)
                        completed += 1
                        if completed % 20000 == 0 or completed == total:
                            log('PROGRESS', stage=name, completed=completed, total=total,
                                percent=round(100 * completed / total, 2))
                assert completed == total, (name, completed, total)
                os.replace(part, final)
        log('FINISHED', exit_code=0, model_api_calls=0)
        print(json.dumps({'status': 'EXPORTED', 'output_dir': str(out), 'model_api_calls': 0}))
    except BaseException as exc:
        log('FAILED', exit_code=1, error=str(exc))
        raise


if __name__ == '__main__':
    main()
