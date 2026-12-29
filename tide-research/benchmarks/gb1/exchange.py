"""Label-free input boundary. Only the bundled controlled feeds can execute."""
from dataclasses import asdict
from typing import Protocol
from workload import events,cases,Version,Request,fingerprint

class Feed(Protocol):
    def read(self) -> dict: ...

def synthetic(n):
    return dict(scope='controlled',tenant='gb1',source='registry',principal='reader',n=n,
        batches=[dict(epoch=i,kind=kind,close=list(close),rows=[dict(**asdict(row),resource=row.resource)
            for row in rows]) for i,(kind,close,rows) in enumerate(events(n),1)],
        requests=[asdict(q) for q in cases(n)])

def unpack(feed: Feed):
    # Equality with the controlled generator prevents this port being used for
    # enterprise records. A user supplied label, hash or 'authorized' flag is insufficient.
    payload=feed.read()
    n=payload.get('n')
    if type(n)!=int or n not in (1000,10000,100000) or fingerprint(payload)!=fingerprint(synthetic(n)):
        raise PermissionError('No authorized external feed')
    def stream():
        for batch in payload['batches']:
            rows=[Version(**{k:v for k,v in row.items() if k!='resource'}) for row in batch['rows']]
            yield batch['kind'],tuple(batch['close']),rows
    return stream(),[Request(**q) for q in payload['requests']]

def import_metadata(rows):
    from metadata import scene,adapt
    if len(rows)!=32 or fingerprint(rows)!=fingerprint(scene(32)):
        raise PermissionError('No authorized external metadata')
    return adapt(rows)

def test_round_trip():
    class Example:
        data=synthetic(1000)
        def read(self):return self.data
    stream,requests=unpack(Example())
    assert list(stream)==list(events(1000)) and requests==cases(1000)
    for field in ('gold','provider','tenant'):
        x=Example()
        x.data=dict(x.data,**{field:'foreign'})
        try:unpack(x)
        except PermissionError:pass
        else:raise AssertionError(field)
    from metadata import scene
    records=scene(32)
    assert len(import_metadata(records))==32
    records[0]['author']='altered'
    try:import_metadata(records)
    except PermissionError:pass
    else:raise AssertionError('external record')

if __name__=='__main__':
    test_round_trip()
    print('Controlled round trip and external refusal passed')
