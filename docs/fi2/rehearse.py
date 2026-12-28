"""Run only on newly generated FI-2 SQLite ledgers. Never opens application stores."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TR = ROOT / 'tide-research'
sys.path[:0] = [str(TR), str(TR / 'tests')]
from test_maintenance_a2 import World, P, draft
from tide.store import apply_migrations, LedgerError, MIGRATIONS

ARNOLD = 'd23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2'
NAME = '0008_source_observation_and_freshness.sql'


def snapshot(c):
    assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not c.execute('PRAGMA foreign_key_check').fetchall()
    tables = sorted(t for t, in c.execute("SELECT name FROM sqlite_master WHERE type='table'"))
    return {t: sorted(c.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr) for t in tables}


def backup(src, path):
    with closing(sqlite3.connect(path)) as target:
        src.backup(target)


def main():
    assert __debug__
    with TemporaryDirectory(prefix='fi2-ledger-') as tmp:
        folder = Path(tmp)
        pending = folder / 'pending'
        pending.mkdir()
        sql = subprocess.check_output(['git', 'show', ARNOLD+':tide-research/migrations/ledger/'+NAME], cwd=ROOT)
        candidate = pending / NAME
        print(NAME, hashlib.sha256(sql).hexdigest())
        for p in sorted(MIGRATIONS.glob('*.sql')):
            (pending / p.name).write_bytes(p.read_bytes())
            print(p.name, hashlib.sha256(p.read_text(encoding='utf8').encode()).hexdigest())
        path = folder / 'sample.db'
        world = World(path)
        try:
            world.upsert(draft(1, 1, P))
        finally:
            world.ledger.close()
        with closing(sqlite3.connect(path, isolation_level=None)) as db:
            db.execute('PRAGMA foreign_keys=ON')
            before = snapshot(db)
            assert before['change_events'] and before['fact_versions']
            assert len(before['schema_migrations']) == 8
            backup(db, folder / 'before.db')
            candidate.write_bytes(sql + b'\nSELECT * FROM missing_fi2_table;\n')
            try:
                apply_migrations(db, pending)
            except sqlite3.OperationalError as err:
                assert 'missing_fi2_table' in str(err)
            else:
                raise AssertionError('fault failed to trigger')
            assert snapshot(db) == before
            candidate.write_bytes(sql)
            assert apply_migrations(db, pending) == [candidate.stem]
            assert apply_migrations(db, pending) == []
            after = snapshot(db)
            for name, rows in before.items():
                if name == 'source_scopes':
                    assert after[name] == [row+(None,) for row in rows]
                elif name != 'schema_migrations':
                    assert after[name] == rows, name
            assert 'authorization_binding' in [r[1] for r in db.execute('PRAGMA table_info(releases)')]
            assert 'source_observation_tickets' in after
            candidate.write_bytes(sql + b'\n-- changed\n')
            try:
                apply_migrations(db, pending)
            except LedgerError as err:
                assert 'changed' in str(err)
            else:
                raise AssertionError('checksum drift allowed')
            candidate.write_bytes(sql)
            with closing(sqlite3.connect(':memory:', isolation_level=None)) as fresh:
                fresh.execute('PRAGMA foreign_keys=ON')
                assert len(apply_migrations(fresh, pending)) == 9
                def schema(c):
                    return sorted(c.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL"))
                assert schema(fresh) == schema(db)
            with closing(sqlite3.connect(folder / 'before.db')) as saved:
                saved.backup(db)
                assert schema(db) == schema(saved)
            assert snapshot(db) == before and apply_migrations(db) == []
            print('PASS: rollback on fault, upgrade, replay, preserved rows, checksum rejection, clean schema, restore')
            print('tables', len(before), 'to', len(after), 'added', sorted(set(after)-set(before)))


if __name__ == '__main__':
    main()
