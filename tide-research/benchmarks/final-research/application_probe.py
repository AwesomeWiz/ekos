"""Isolated test process only. Uses existing disposable backend test fixtures."""
from common import *
from tests.conftest import client,db,isolated_knowledge_runtime
from tests.test_controlled_conversation import login
from config.settings import settings
from services import local_review
from sqlalchemy.orm import sessionmaker
from models.user import User

def test_endpoint(client,db,monkeypatch):
    headers=login(client)
    user=db.get(User,client.get('/api/profile',headers=headers).json()['id'])
    monkeypatch.setattr(settings,'AEKOS_KNOWLEDGE_V3',True)
    monkeypatch.setattr(local_review,'SessionLocal',sessionmaker(bind=db.bind))
    monkeypatch.setattr(client.app.state,'local_review',True,raising=False)
    monkeypatch.setattr(client.app.state,'knowledge_snapshot',None,raising=False)
    _,install=timed(lambda:local_review.install(client.app,principal_id=user.id,organization_id=user.organization_id))
    cases=[('Who built Relay?','Dana','a'),('Who authored Realy?','Dana','a'),
        ('Who committed Relay?','Kay','a'),('Who authored Audi?','Which component',None),
        ('Who authored API-123?','',None),('Who opened pull request 17?','Ira','p17')]
    rows=[]
    for i in range(20):
        for query,word,key in cases[i%6:]+cases[:i%6]:
            response,cost=timed(lambda:client.post('/api/chat',headers=headers,json=dict(message=query)))
            assert response.status_code==200
            data=response.json()
            refs=[r['locator'] for r in data['sources']]
            rows.append(dict(query=query,expected=[word,key],citations=refs,repeat=i,
                             correct=word in data['answer'] and refs==([key] if key else []),**cost))
    save('application',dict(install=install,rows=rows))

