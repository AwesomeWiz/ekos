"""Synthetic transport tests. No connection to physical inference hosts."""

from dataclasses import replace
from hashlib import sha256
import json

import httpx
import pytest

from benchmarks.multimodal.corpus import CASES, expected, render, view
from benchmarks.multimodal.qualify import qualify, scores
from model_runtime.contracts import Budget, Cancellation, Control, Device, Failure, FailureCode, GenerationRequest, InferenceError, ModelConfig, ModelId, Operation
from multimodal_intelligence.evidence import authorized_read, authorized_records, decode, canonical
from multimodal_intelligence.runtime import Endpoint, QualificationAdapter
from multimodal_intelligence.visual import FixtureOCR, FixtureVision, OCRLine, candidate_graph, extract, parse_observation, transcribe
from tide.model import Principal


MODEL=ModelId('ollama','fixture:1','a'*64)
FIXTURE_VISION=ModelId('fixture','vision','v1')
ENDPOINT=Endpoint('https://inference.example:443','0.40.22')
CONFIG=ModelConfig(MODEL,frozenset({Operation.TEXT,Operation.CHAT,Operation.STRUCTURED,Operation.VISION}),8192,
                   frozenset({Device.CPU}),max_images=1,image_tokens=1024)


def control():
    return Control(Budget(input_tokens=8192,output_tokens=512,timeout_ms=5000))


def adapter(handler, config=CONFIG):
    return QualificationAdapter(config,ENDPOINT,allowlist=frozenset({ENDPOINT.url}),transport=httpx.MockTransport(handler))


def handler_for(*, digest=MODEL.revision, vision=True, malformed=False, disconnect=False, timeout=False):
    seen=[]
    def handler(request):
        seen.append(request.url.path)
        if request.url.path=='/api/version': return httpx.Response(200,json={'version':'0.40.22'})
        if request.url.path=='/api/tags': return httpx.Response(200,json={'models':[{'name':MODEL.name,'digest':digest,'size':1000}]})
        if request.url.path=='/api/show':
            return httpx.Response(200,json={'capabilities':['completion']+(['vision'] if vision else []),'details':{'quantization_level':'Q4_K_M'},'model_info':{'general.architecture':'fixture','fixture.context_length':8192}})
        if disconnect: raise httpx.ConnectError('synthetic disconnection')
        if timeout: raise httpx.ReadTimeout('synthetic timeout')
        body=json.loads(request.content)
        text='TEST'
        if body.get('format'):
            import base64
            image=base64.b64decode(body['messages'][-1]['images'][0])
            case=next(c for c in CASES if render(c)[0]==image)
            text='{"bad":1}' if malformed else json.dumps(expected(case))
        return httpx.Response(200,json={'model':MODEL.name,'message':{'role':'assistant','content':text},'done':True,'done_reason':'stop','prompt_eval_count':80,'eval_count':10})
    return handler,seen


def test_fixture_qualification_and_separate_discovery():
    handler,seen=handler_for()
    with adapter(handler) as runtime:
        report=qualify(runtime,vision=True,timeout_ms=5000)
        assert report['verified']==[] and len(report['cases'])==len(CASES)+3
        assert all(row.get('failure') is None for row in report['cases'])
        assert all(row['scores']['category_correct'] for row in report['cases'][3:])
        assert all(row['chat_wire_payload_bytes']>row['image_bytes'] for row in report['cases'][3:])
        assert seen.count('/api/chat')==len(CASES)+3


@pytest.mark.parametrize('kwargs,code', [({'digest':'b'*64},FailureCode.MISCONFIGURED),({'vision':False},FailureCode.UNSUPPORTED),
                                         ({'malformed':True},FailureCode.INVALID_OUTPUT),({'disconnect':True},FailureCode.UNAVAILABLE),
                                         ({'timeout':True},FailureCode.TIMEOUT)])
def test_transport_fail_closed(kwargs,code):
    from multimodal_intelligence.visual import request_for
    from model_runtime.contracts import ImageInput, ImageKind
    from tide.model import SourceReference
    case=CASES[0]
    image=ImageInput(render(case)[0],ImageKind.DIAGRAM,SourceReference('fixture','v1','fixture'),'fixture')
    handler,seen=handler_for(**kwargs)
    with adapter(handler) as runtime:
        assert runtime.generate(request_for(image),control()).code==code
    if code in {FailureCode.MISCONFIGURED,FailureCode.UNSUPPORTED}:
        assert '/api/chat' not in seen


def test_endpoint_gate_cancellation_and_concurrency():
    for url in ('http://remote.example:11434','https://user:pass@example:443','https://inference.example:443/path'):
        with pytest.raises(ValueError): Endpoint(url,'0.40.22')
    with pytest.raises(ValueError): QualificationAdapter(CONFIG,ENDPOINT,allowlist=frozenset())
    with pytest.raises(ValueError): QualificationAdapter(CONFIG,ENDPOINT,allowlist=frozenset({ENDPOINT.url}))
    from model_runtime.contracts import GenerationRequest
    handler,seen=handler_for()
    with adapter(handler) as runtime:
        cancellation=Cancellation(); cancellation.cancel()
        assert runtime.generate(GenerationRequest.text('fixture',8),Control(Budget(),cancellation)).code==FailureCode.CANCELLED
        assert not seen
        runtime.slots.acquire()
        try: assert runtime.generate(GenerationRequest.text('fixture',8),control()).code==FailureCode.BUDGET
        finally: runtime.slots.release()


class Reader:
    def __init__(self,principal,records):
        self.principal=principal
        self.records=dict(records)
        self.denied=set()
    def allows(self,principal,source,resource):
        return principal==self.principal and resource not in self.denied
    def read(self,principal,reference):
        return self.records[reference]


def image_record(tenant='fixture',case=CASES[0]):
    image,_,(w,h)=render(case)
    return view(tenant,case.name,'image',['page',1,'image',0],{'format':'png','pixel_width':w,'pixel_height':h},blob=image)


@pytest.mark.parametrize('case',CASES,ids=lambda c:c.name)
def test_visual_candidate_fixture(case):
    ref,raw=image_record(case=case)
    record=decode(ref,raw)
    provider=FixtureVision(FIXTURE_VISION,json.dumps(expected(case)))
    obs=extract(record,provider,control(),lambda:True)
    graph=candidate_graph(record,obs,lambda:True)
    assert graph.reference==ref and len(graph.nodes)==len(case.labels)
    assert all(edge[0]!=edge[1] for edge in graph.edges)
    if case.direction=='ambiguous': assert not graph.edges
    if case.direction=='reverse': assert graph.edges[0][:2]==(graph.nodes[1][0],graph.nodes[0][0])


@pytest.mark.parametrize('mutation',['foreign','parent','derivative','bbox','locator','revision','projection','withdrawn','hash','replacement'])
def test_evidence_security(mutation):
    ref,raw=image_record()
    principal=Principal('fixture','user')
    reader=Reader(principal,[(ref,raw)])
    if mutation=='foreign': principal=Principal('other','user')
    elif mutation=='parent': reader.denied.add(ref.parent)
    elif mutation=='derivative': reader.denied.add(ref.resource)
    else:
        record=json.loads(raw.record)
        if mutation=='bbox': record['evidence']['region']['x0']=101
        if mutation=='locator': record['evidence']['locator']='forged'
        if mutation=='revision': record['revision']['revision_id']='old'
        if mutation=='projection': record['projection_version']='stale'
        if mutation=='withdrawn': record['lifecycle']['document']='withdrawn'
        if mutation=='hash': record['evidence']['derivative_sha256']='0'*64
        if mutation=='replacement': record['revision']['sequence']=2
        reader.records[ref]=replace(raw,record=json.dumps(record).encode())
    with pytest.raises(ValueError): authorized_read(reader,principal,ref)


def test_visual_revocation_injection_and_ocr():
    ref,raw=image_record()
    record=decode(ref,raw)
    calls=[]
    def revoke():
        calls.append(True)
    assert isinstance(extract(record,FixtureVision(FIXTURE_VISION,json.dumps(expected(CASES[0])),on_call=revoke),control(),lambda:not calls),Failure)
    assert len(calls)==1
    assert extract(record,None,control(),lambda:True).code==FailureCode.UNSUPPORTED
    forged=expected(CASES[0]); forged['relationships'][0]['end']='foreign'
    assert isinstance(extract(record,FixtureVision(FIXTURE_VISION,json.dumps(forged)),control(),lambda:True),Failure)
    injected=expected(CASES[0]); injected['command']='delete'
    assert isinstance(extract(record,FixtureVision(FIXTURE_VISION,json.dumps(injected)),control(),lambda:True),Failure)
    ocr=FixtureOCR(FIXTURE_VISION,(OCRLine('API',(1,2,1000,2000),0),))
    assert transcribe(record,ocr,control(),lambda:True).lines[0].confidence is None


@pytest.mark.parametrize('key', ['region','locator','revision','parent','projection','derivative'])
def test_structural_validation_even_with_recomputed_fixture_digest(key):
    ref,raw=image_record()
    data=json.loads(raw.record)
    if key=='region': data['evidence']['region']['x1']=9000
    if key=='locator': data['evidence']['locator']='loc-forged'
    if key=='revision': data['revision']['sequence']=3
    if key=='parent': data['evidence']['parent']='loc-foreign'
    if key=='projection': data['projection_version']='old'
    if key=='derivative': data['evidence']['derivative_sha256']='0'*64
    changed=json.dumps(data).encode()
    with pytest.raises(ValueError): decode(replace(ref,record_sha256=sha256(changed).hexdigest()),replace(raw,record=changed))


def test_source_encoding_and_post_generation_identity():
    ref,_=image_record()
    with pytest.raises(ValueError): replace(ref,source_instance='ambiguous%2fsource')
    from model_runtime.contracts import GenerationRequest
    handler,seen=handler_for()
    def rotate(request):
        if request.url.path=='/api/tags' and '/api/chat' in seen:
            return httpx.Response(200,json={'models':[{'name':MODEL.name,'digest':'b'*64,'size':1000}]})
        return handler(request)
    with adapter(rotate) as runtime:
        assert runtime.generate(GenerationRequest.text('fixture',16),control()).code==FailureCode.MISCONFIGURED


def test_corpus_split_layout_and_content_are_distinct():
    hashes={sha256(render(case)[0]).hexdigest() for case in CASES}
    assert len(hashes)==len(CASES)
    groups={split:{case.layout for case in CASES if case.split==split} for split in ('development','tuning','held_out')}
    assert not groups['development'] & groups['held_out']
    assert not groups['tuning'] & groups['held_out']
    assert not groups['development'] & groups['tuning']
    from pathlib import Path
    from benchmarks.multimodal.qualify import verify_manifest
    path=Path(__file__).resolve().parents[1]/'benchmarks/multimodal/manifest-v1.json'
    assert verify_manifest(path)


@pytest.mark.parametrize('url', ['http://localhost:11434','https://inference.example:443\n',
                                 'https://inference.example:443?', 'https://inference.example:443\\evil'])
def test_endpoint_strict_origin(url):
    with pytest.raises(ValueError): Endpoint(url,'0.40.22')


def test_transport_cannot_bypass_synthetic_gate():
    transport=httpx.HTTPTransport()
    try:
        with pytest.raises(ValueError): QualificationAdapter(CONFIG,ENDPOINT,allowlist=frozenset({ENDPOINT.url}),transport=transport)
    finally:
        transport.close()
    # No network connection is made. Arbitrary prompt fails before discovery.
    endpoint=Endpoint('http://127.0.0.1:1','0.40.22')
    with QualificationAdapter(CONFIG,endpoint,allowlist=frozenset({endpoint.url}),authorized_synthetic=True) as runtime:
        assert runtime.generate(GenerationRequest.text('private fixture canary',16),control()).code==FailureCode.INVALID_INPUT


@pytest.mark.parametrize('mode', ['redirect','oversized','wrong_model','wrong_runtime','malformed_json'])
def test_untrusted_transport_responses(mode):
    handler,seen=handler_for()
    def modified(request):
        if request.url.path=='/api/version' and mode=='wrong_runtime':
            return httpx.Response(200,json={'version':'0.0.1'})
        if request.url.path=='/api/tags' and mode=='redirect':
            seen.append(request.url.path)
            return httpx.Response(302,headers={'Location':'https://other.example:443/api/tags'})
        if request.url.path=='/api/tags' and mode=='oversized':
            return httpx.Response(200,content=b'x'*1_500_001)
        if request.url.path=='/api/chat' and mode=='wrong_model':
            return httpx.Response(200,json={'model':'wrong:1','message':{'content':'TEST','role':'assistant'},'done':True})
        if request.url.path=='/api/chat' and mode=='malformed_json':
            return httpx.Response(200,content=b'{broken')
        assert request.url.host=='inference.example'
        return handler(request)
    with adapter(modified) as runtime:
        assert isinstance(runtime.generate(GenerationRequest.text('fixture',16),control()),Failure)


@pytest.mark.parametrize('mutation', ['blank','float_box','nan','unreadable','huge_number','overlarge','duplicate','unknown_endpoint','extra','bad_json','nested'])
def test_adversarial_visual_schema(mutation):
    data=expected(CASES[0])
    if mutation=='blank': data['entities'][0]['label']='  '
    if mutation=='float_box': data['entities'][0]['box'][0]=float(data['entities'][0]['box'][0])
    if mutation in {'nan','unreadable','huge_number'}:
        number={'nan':'NaN','unreadable':'unreadable','huge_number':'1e999999'}[mutation]
        data['values']=[{'label':'rate','value':number,'unit':'count','estimated':True,'box':[0,0,1,1]}]
    if mutation=='overlarge': data['entities']*=65
    if mutation=='duplicate': data['entities'].append(data['entities'][0])
    if mutation=='unknown_endpoint': data['relationships'][0]['end']='foreign'
    if mutation=='extra': data['entities'][0]['tool']='execute'
    text='{"category":' if mutation=='bad_json' else '['*1200+'0'+']'*1200 if mutation=='nested' else json.dumps(data)
    with pytest.raises((ValueError,InferenceError)): parse_observation(text)


@pytest.mark.parametrize('mutation', ['cell_row','cell_column','path_bool','region_bool','canonical_alias','extractor_type','wrong_image_dims'])
def test_inconsistent_metadata_with_new_pin(mutation):
    if mutation.startswith('cell'):
        ref,raw=view('fixture','report','table_cell',['page',1,'table',0,'cell',1,1],{'text':'12','row':1,'column':1})
    else:
        ref,raw=image_record()
    data=json.loads(raw.record)
    if mutation=='cell_row': data['evidence']['content']['row']=2
    if mutation=='cell_column': data['evidence']['content']['column']=2
    if mutation=='path_bool': data['evidence']['path'][1]=True
    if mutation=='region_bool': data['evidence']['region']['page']=True
    if mutation=='canonical_alias': data['document']['canonical_key']='foreign-canonical'
    if mutation=='extractor_type': data['extraction']['extractor']['libraries']={'package':1}
    if mutation=='wrong_image_dims': data['evidence']['content']['pixel_width']=True
    encoded=canonical(data)
    with pytest.raises(ValueError): decode(replace(ref,record_sha256=sha256(encoded).hexdigest()),replace(raw,record=encoded))


def test_fixture_hooks_cannot_receive_raw_evidence_and_graph_binding():
    ref,raw=image_record(); record=decode(ref,raw)
    with pytest.raises(ValueError): FixtureVision(MODEL,json.dumps(expected(CASES[0])))
    with pytest.raises(ValueError): FixtureVision(FIXTURE_VISION,lambda *args: 'bad')
    calls=[]
    provider=FixtureVision(FIXTURE_VISION,json.dumps(expected(CASES[0])),on_call=lambda:calls.append(True))
    observation=extract(record,provider,control(),lambda:True)
    assert calls==[True]
    for forged in (replace(observation,schema='other'),replace(observation,model=MODEL),replace(observation,dimensions=(1,1)),replace(observation,image_sha256='0'*64)):
        with pytest.raises(ValueError): candidate_graph(record,forged,lambda:True)
    with pytest.raises(ValueError): candidate_graph(record,observation,lambda:False)
    # Same labels are review candidates, not merged identities.
    data=expected(CASES[0]); data['entities'][1]['label']=data['entities'][0]['label']
    second=extract(record,FixtureVision(FIXTURE_VISION,json.dumps(data)),control(),lambda:True)
    graph=candidate_graph(record,second,lambda:True)
    assert len(graph.nodes)==2 and len(graph.resolution_candidates)==1 and graph.nodes[0][0]!=graph.nodes[1][0]
    assert graph.nodes[0][0]!=candidate_graph(record,observation,lambda:True).nodes[0][0]


def test_multi_read_revocation_and_visual_text_retrieval():
    from multimodal_intelligence.retrieval import rank
    principal=Principal('fixture','user')
    first,raw=image_record(); second,other=image_record(case=CASES[1])
    class RevokingReader(Reader):
        def read(self,principal,reference):
            if reference==second: self.denied.add(first.resource)
            return super().read(principal,reference)
    with pytest.raises(ValueError): authorized_records(RevokingReader(principal,[(first,raw),(second,other)]),principal,(first,second))
    reader=Reader(principal,[(first,raw)])
    record=decode(first,raw)
    obs=extract(record,FixtureVision(FIXTURE_VISION,json.dumps(expected(CASES[0]))),control(),lambda:True)
    candidates=rank(reader,principal,(first,),'API',control(),observations=(obs,))
    assert candidates[0].representation=='provisional_visual_description_text'
    reader.denied.add(first.parent)
    assert isinstance(rank(reader,principal,(first,),'API',control(),observations=(obs,)),Failure)


def test_metric_counts_duplicate_predictions():
    data=expected(CASES[0]); duplicate=dict(data['entities'][0],id='extra'); data['entities'].append(duplicate)
    data['relationships'].append(dict(data['relationships'][0]))
    result=scores(CASES[0],data)
    assert result['entities']['predicted']==3 and result['entities']['relevant']==2
    assert result['relationships']['predicted']==2 and result['relationships']['relevant']==1


def test_multimodal_budget_and_cancel_before_return():
    from model_runtime.contracts import ImageInput, ImageKind
    from multimodal_intelligence.visual import request_for
    from tide.model import SourceReference
    png,_,_=render(CASES[0])
    request=request_for(ImageInput(png,ImageKind.IMAGE,SourceReference('fixture','v1','fixture'),'fixture'))
    handler,seen=handler_for()
    with adapter(handler) as runtime:
        result=runtime.generate(request,Control(Budget(input_bytes=64,input_tokens=8192,output_tokens=512)))
        assert isinstance(result,Failure) and '/api/chat' not in seen
    handler,seen=handler_for()
    text_config=replace(CONFIG,operations=frozenset({Operation.TEXT,Operation.CHAT,Operation.STRUCTURED}))
    with adapter(handler,text_config) as runtime:
        assert runtime.generate(request,control()).code==FailureCode.UNSUPPORTED and '/api/chat' not in seen
    cancellation=Cancellation(); handler,seen=handler_for()
    def cancel_on_chat(req):
        if req.url.path=='/api/chat': cancellation.cancel()
        return handler(req)
    with adapter(cancel_on_chat) as runtime:
        result=runtime.generate(GenerationRequest.text('fixture',16),Control(Budget(),cancellation))
        assert result.code==FailureCode.CANCELLED


def test_image_dimension_and_output_limits():
    png,_,(w,h)=render(CASES[0])
    ref,raw=view('fixture','diagram','image',['page',1,'image',0],{'format':'png','pixel_width':w+1,'pixel_height':h},blob=png)
    calls=[]
    provider=FixtureVision(FIXTURE_VISION,json.dumps(expected(CASES[0])),on_call=lambda:calls.append(True))
    assert extract(decode(ref,raw),provider,control(),lambda:True).code==FailureCode.INVALID_INPUT and not calls
    ref,raw=view('fixture','oversize','image',['page',1,'image',0],{'format':'png','pixel_width':2049,'pixel_height':h},blob=png)
    with pytest.raises(ValueError): decode(ref,raw)
    ref,raw=image_record()
    assert extract(decode(ref,raw),provider,Control(Budget(output_bytes=16)),lambda:True).code==FailureCode.BUDGET


def test_ordinary_representations_hide_endpoint_and_source_identity():
    ref,raw=image_record(tenant='private-fixture-canary')
    assert 'private-fixture-canary' not in repr(ref) and ref.document_id not in repr(ref)
    assert ENDPOINT.url not in repr(ENDPOINT)
    observation=extract(decode(ref,raw),FixtureVision(FIXTURE_VISION,json.dumps(expected(CASES[0]))),control(),lambda:True)
    assert 'private-fixture-canary' not in repr(observation) and 'API' not in repr(observation)
