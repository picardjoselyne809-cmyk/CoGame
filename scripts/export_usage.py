"""Filesystem-only project-owner export; no ordinary user has this API."""
import argparse
import json
from pathlib import Path
import sqlite3
from contextlib import closing


def export(db):
    db=Path(db).resolve();result={'users':[],'usage':[],'research':[],'feedback':[]}
    with closing(sqlite3.connect(f'file:{db.as_posix()}?mode=ro',uri=True)) as registry:
        users=registry.execute('SELECT id,username,created_at,legacy_db FROM users').fetchall()
        for uid,name,created,legacy in users:
            result['users'].append(dict(id=uid,username=name,createdAt=created))
            workspace=db if legacy else db.parent/'users'/(uid+'.sqlite')
            if not workspace.exists():continue
            with closing(sqlite3.connect(f'file:{workspace.as_posix()}?mode=ro',uri=True)) as c:
                tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'research_runs' in tables:
                    for (body,) in c.execute('SELECT body FROM research_runs'):
                        result['research'].append(dict(userId=uid,username=name,record=json.loads(body)))
                if 'research_feedback' in tables:
                    for run,at,body in c.execute('SELECT run,created_at,body FROM research_feedback'):
                        result['feedback'].append(dict(userId=uid,username=name,run=run,createdAt=at,**json.loads(body)))
        for uid,name,at,body in registry.execute('SELECT user_id,username,at,body FROM usage_events ORDER BY id'):
            result['usage'].append(dict(userId=uid,username=name,at=at,**json.loads(body)))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--db',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();Path(args.output).write_text(json.dumps(export(args.db),ensure_ascii=False,indent=2),encoding='utf8')
