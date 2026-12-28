"""Read pinned Git objects and FI-2 files only. No checkout, network or index writes."""
import ast
import collections
import csv
import hashlib
import io
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
P = 'b588b68b3618c3c247ad9506e3a5b631cc409411'
pins = {
    'D': 'd23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2',
    'G': '4a45e1624f8b9f467373298aa8a5179b4220b4b2',
    'E': 'b53dda861addd69ba95ba8a9bae6f2188396bb72',
    'T': 'c9b6117af5ead71fd25396830b5bacd7dc4cea60',
    'A': '32b7b686864a2c889c3bd6d6a91c9eaa1511cb09',
    'O': '74378ffb45f91ba9e4a52a88b96526e906f4d46f',
}
TR = 'tide-research/'
release = TR+'tide/release.py'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def tree(ref):
    return {s.split('\t')[1]: s.split()[2] for s in git('ls-tree', '-r', ref).decode().splitlines()}


def read(ref, path):
    return git('show', pins.get(ref, ref)+':'+path)


def functions(data):
    return {n.name: n for n in ast.walk(ast.parse(data))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def args(fn):
    return [a.arg for a in fn.args.args+fn.args.kwonlyargs]


def contracts():
    research = 'a2535e4e18c0c251f2651a62499ced581d8dfd81'
    folder = TR + 'docs/a1-m0-r2-review/'
    entries = read('A', folder+'MANIFEST-r2.sha256').decode().splitlines()
    assert len(entries) == 10
    for entry in entries:
        digest, name = entry.split(' *')
        assert hashlib.sha256(read('A', folder+name)).hexdigest() == digest
    assert not git('diff', P, pins['O'], '--', 'tide-oracle')
    assert not git('diff', P, research, '--', 'tide-oracle', TR+'tests/fixtures', TR+'tide')
    protected = ['tide-oracle', TR+'tests/fixtures', TR+'benchmarks', TR+'tide',
                 TR+'docs/shared-contract-closure.md', TR+'tests/test_team_differential.py',
                 TR+'tests/test_maintenance_a2.py', TR+'intelligence', 'backend/auth',
                 'backend/services/source_access.py', 'backend/api/chat.py', 'backend/api/graph.py',
                 'backend/api/search.py', TR+'migrations']
    assert not git('diff', P, '--', *protected)
    extras = git('ls-files', '--others', '--exclude-standard', '--', *protected)
    assert set(extras.decode().splitlines()) <= {TR+'tide/coverage_registry.py'}
    assert (ROOT/TR/'tide/coverage_registry.py').read_bytes() == read('D', TR+'tide/coverage_registry.py')

    for path in (release, TR+'tide/guarded.py', TR+'intelligence/durable_fresh.py',
                 'backend/services/fresh_query_service.py'):
        assert read(P, path) == read('T', path) == (ROOT/path).read_bytes(), path
    p, d = (functions(read(r, release)) for r in (P, 'D'))
    assert '_bound' in p and '_bound' not in d
    assert 'recipient' in args(p['claim']) and 'recipient' not in args(d['claim'])
    assert 'binding' in args(p['seal']) and 'binding' not in args(d['seal'])
    for path, name in [('chat', 'chat'), ('graph', 'read_graph'), ('search', 'semantic_search')]:
        path = 'backend/api/'+path+'.py'
        current = functions((ROOT/path).read_bytes())[name]
        prior = functions(read('T', path))[name]
        assert 'http' in args(current) and [a for a in args(current) if a != 'http'] == args(prior)
        assert ast.dump(current.decorator_list[0].func) == ast.dump(prior.decorator_list[0].func)
        assert 'require_knowledge_read' in ast.unparse(current.args)
    for path in ('backend/schemas/chat.py', 'backend/schemas/graph.py'):
        assert read(P, path) == (ROOT/path).read_bytes()
    for path in ('backend/services/provider_acl_pilot.py', TR+'tide/controlled_acl_sync.py'):
        assert not (ROOT/path).exists()
    assert 'publication_predecessor' in functions(read('T', TR+'tide/certified_acl.py'))
    assert 'publication_predecessor' not in functions((ROOT/TR/'tide/certified_acl.py').read_bytes())
    assert 'publish_mapping' in functions(read('D', TR+'tide/maintenance.py'))
    assert 'publish_mapping' not in functions((ROOT/TR/'tide/maintenance.py').read_bytes())
    assert read(P, TR+'migrations/ledger/0006_release_binding.sql') == read('T', TR+'migrations/ledger/0006_release_binding.sql')
    assert git('diff', P, '--', 'tide-oracle', TR+'tests/fixtures', TR+'tide/guarded.py',
               TR+'tide/maintenance.py', TR+'tide/release.py', TR+'migrations', 'backend/auth') == b''


def disposition(tag, path, state, topic):
    if state == 'same':
        return 'identical', 'keep P'
    if topic and (ROOT/path).is_file() and state == 'topic only':
        b = (ROOT/path).read_bytes().replace(b'\r\n', b'\n')
        if hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest() == topic:
            return 'safe additive', 'included verbatim, no new route'
    if path.endswith('/test_coverage_registry.py'):
        return 'safe additive', 'included with strict Q-C1 expected failure'
    if path.endswith('/test_multi_source_temporal.py'):
        return 'blocked', 'needs publish_mapping, C-02 case adapted into test_fi2_identity'
    if path.endswith('test_enterprise_acl.py'):
        return 'blocked', 'projection cases only in test_fi2_projection, no provider pilot'
    if path == release:
        return 'blocked', 'retain P binding, _bound and recipient at claim'
    if path.endswith(('provider_acl_pilot.py', 'controlled_acl_sync.py')):
        return 'blocked', 'dedicated ledger only, missing publication_predecessor'
    if path.startswith('tide-oracle/'):
        return 'blocked', 'preserve independent tree'
    if state == 'parallel':
        return 'divergent', 'retain P pending API, authority and regression review'
    if tag == 'A' or path.endswith('.md'):
        return 'approval', 'reference only, decision or handover'
    if path.endswith(('.sql', '.py')) and ('tide/' in path or 'migrations/' in path):
        return 'approval', 'source identity, temporal and publication contract review'
    return 'deferred', 'no FI-2 import, inspect with parent feature'


def main():
    assert __debug__
    contracts()
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(('pin','merge_base','path','base_blob','product_blob','topic_blob','delta','decision','action'))
    product = tree(P)
    for tag, ref in pins.items():
        ancestor = git('merge-base', P, ref).decode().strip()
        base, topic = tree(ancestor), tree(ref)
        counts = collections.Counter()
        for path in sorted(set(base) | set(topic)):
            a, b, c = (t.get(path) for t in (base, product, topic))
            if a == c:
                continue
            state = 'same' if b == c else 'parallel' if a != b else 'topic only'
            decision, reason = disposition(tag, path, state, c)
            counts[decision] += 1
            writer.writerow((tag, ancestor, path, a, b, c, state, decision, reason))
        print(tag, sum(counts.values()), dict(counts))
    target = Path(__file__).with_name('ledger.csv')
    if sys.argv[1:] == ['--write']:
        target.write_bytes(out.getvalue().encode())
    else:
        assert out.getvalue() == target.read_text(encoding='utf8'), 'Reconcile the ledger against reviewed pins'
    print('Pinned interface and ledger checks passed')


if __name__ == '__main__':
    main()
