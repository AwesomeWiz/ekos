"""Derive public question cards from the existing aggregate receipts only.
No ACL inference, token, sync, raw content, account identity or credential access.
"""
from common import *
def cards(folder):
    def readfile(name):
        return json.loads((folder/(name+'.json')).read_bytes())
    gh={x['repository']:x for x in readfile('github')+readfile('click') if x.get('commits')}
    assert len(gh)==10
    out=[]
    for repo,x in sorted(gh.items()):
        e=x['example']
        assert e['url']=='https://github.com/'+repo+'/commit/'+e['sha']
        for key in ('authored_at','committed_at'):
            out.append(dict(question=f"What was {repo} commit {e['sha']} {key}?",value=e[key],url=e['url'],as_recorded=x['observed']))
        issue=x.get('issue_example')
        if issue:
            assert re.fullmatch('https://github.com/[A-Za-z0-9_./-]+',issue['url'])
            kind='pull request' if issue['is_pull_request'] else 'issue'
            out.append(dict(question=f"What was the recorded state of {repo} {kind} {issue['number']}?",
                     value=issue['state'],url=issue['url'],as_recorded=x['observed']))
    for x in readfile('apache'):
        if not x.get('issues'):continue
        e=x['example']
        assert e['url'].startswith('https://issues.apache.org/')
        out.append(dict(question=f"What status did Apache issue {e['key']} have?",
                    value=e['status'],url=e['url'],as_recorded=x['observed']))
    return dict(cards=out,commits=sum(x['commits'] for x in gh.values()),
                issues=sum(x.get('issues',0) for x in readfile('apache')),spaces=len(readfile('spaces')),
                documents=len(readfile('documents')))
if __name__=='__main__':
    save('public-cards',cards(Path(sys.argv[1])))

