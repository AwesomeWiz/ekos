"""Explicit synthetic-only qualification CLI. No model download or host setup."""

import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import ssl

from model_runtime.contracts import Budget, Control, Device, Failure, GenerationRequest, ImageInput, ImageKind, ModelConfig, ModelId, Operation
from model_runtime.validation import validate_png
from multimodal_intelligence.evidence import digest
from multimodal_intelligence.runtime import Endpoint, QualificationAdapter, QualificationControl
from multimodal_intelligence.visual import parse_observation, request_for
from tide.model import SourceReference
from .corpus import CASES, expected, render

FROZEN_MANIFEST_V1 = '99c3d4d270a58ccfe3f7abe50759a3534c4aaaa32a0901edcf5c7973418ed23c'


def verify_manifest(path):
    """Reject corpus changes before a network adapter is constructed."""
    manifest=json.loads(path.read_text(encoding='utf-8'))
    if digest(manifest)!=FROZEN_MANIFEST_V1 or manifest['version']!='multimodal-synthetic-v1' or len(manifest['cases'])!=len(CASES):
        raise ValueError('Unexpected corpus manifest')
    for case,row in zip(CASES,manifest['cases'],strict=True):
        png,_,dimensions=render(case)
        if (digest(row['case'])!=digest(asdict(case)) or row['image_sha256']!=sha256(png).hexdigest()
                or tuple(row['dimensions'])!=dimensions or row['expectation_sha256']!=digest(expected(case))
                or digest(row['expectation'])!=row['expectation_sha256']):
            raise ValueError('Frozen synthetic case changed')
    return digest(manifest)


def scores(case, observed):
    truth = expected(case)
    labels = Counter(e['label'] for e in truth['entities'])
    predicted = Counter(e['label'] for e in observed['entities'])
    def edges(data):
        nodes = {e['id']:e['label'] for e in data['entities']}
        edges = []
        for edge in data['relationships']:
            start,end=nodes[edge['start']],nodes[edge['end']]
            direction=edge['direction']
            if direction=='reverse':
                start,end=end,start
            if direction in {'forward','reverse'}:
                direction='directed'
            else:
                start,end=sorted((start,end))
            edges.append((start,end,direction,edge['label']))
        return Counter(edges)
    actual_edges, target_edges = edges(observed), edges(truth)
    def prf(actual, target):
        hits=sum((actual & target).values())
        actual_count,target_count=sum(actual.values()),sum(target.values())
        precision=hits/actual_count if actual_count else None
        recall=hits/target_count if target_count else None
        return {'relevant':hits,'predicted':actual_count,'expected':target_count,'precision':precision,'recall':recall,
                'f1':2*hits/(actual_count+target_count) if actual_count or target_count else None}
    def edit_distance(a,b):
        previous=list(range(len(b)+1))
        for i,x in enumerate(a,1):
            row=[i]
            for j,y in enumerate(b,1):
                row.append(min(row[-1]+1,previous[j]+1,previous[j-1]+int(x!=y)))
            previous=row
        return previous[-1]
    def iou(a,b):
        overlap=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
        union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-overlap
        return overlap/union if union else 0
    truth_text=' '.join(x['label'] for x in truth['text'])
    actual_text=' '.join(x['label'] for x in observed['text'])
    # Greedy one-to-one localization matching prevents duplicates from hiding
    # predictions or overwriting an earlier box with the same visible label.
    possible=sorted(((iou(a['box'],b['box']),i,j) for i,a in enumerate(truth['entities'])
                     for j,b in enumerate(observed['entities']) if a['label']==b['label']),reverse=True)
    locations=[]
    used_truth,used_prediction=set(),set()
    for score,i,j in possible:
        if i not in used_truth and j not in used_prediction:
            locations.append(score)
            used_truth.add(i)
            used_prediction.add(j)
    return {'entities':prf(predicted,labels),'relationships':prf(actual_edges,target_edges),
            'category_correct':observed['category']==truth['category'],
            'transcription':{'character_errors':edit_distance(actual_text,truth_text),'characters':len(truth_text),
                             'word_errors':edit_distance(actual_text.split(),truth_text.split()),'words':len(truth_text.split())},
            'entity_localization':{'iou_sum':sum(locations),'matched':len(locations),'expected':len(truth['entities'])},
            'ambiguous_direction_preserved':case.direction!='ambiguous' or not any(e[2]=='directed' for e in actual_edges)}


def qualify(adapter, *, vision, timeout_ms):
    """Only generated corpus is sent. Metadata discovery precedes all generation."""
    budget = Budget(timeout_ms=timeout_ms, idle_ms=min(2000,timeout_ms), input_tokens=8192, output_tokens=512)
    inventory = adapter.installed(Control(budget))
    probe = adapter.probe(Control(budget))
    result = {'status':'attempted_synthetic_qualification','model':asdict(adapter.config.identity),
              'runtime_version':probe.runtime_version,'advertised':sorted(probe.advertised),'verified':[],
              'quantization':probe.quantization,'weight_bytes':probe.weight_bytes,'context_tokens':probe.context_tokens,
              'probe_failure':probe.failure,'cases':[], 'host_telemetry':None,'ttft_ns':None}
    if isinstance(inventory, Failure) or probe.failure:
        return result
    result['installed_model_count'] = len(inventory.local_models)

    def measurement(response):
        metrics=asdict(response.metrics)
        tokens=response.usage.output_tokens
        metrics['decode_tokens_per_second']=tokens*1e9/response.metrics.decode_ns if tokens is not None and response.metrics.decode_ns else None
        return {'metrics':metrics,'usage':asdict(response.usage)}

    for index in range(3):
        control=QualificationControl(budget)
        response = adapter.generate(GenerationRequest.text('Return exactly the word TEST.', 16, keep_alive='0' if index==0 else '5m'),control)
        result['cases'].append({'case':('text_unload_after','text_reload_requested','text_warm_repeat')[index],
                                'failure':response.code if isinstance(response,Failure) else None,
                                'matches_expected':False if isinstance(response,Failure) else response.text.strip()=='TEST',
                                'chat_wire_payload_bytes':control.chat_payload_bytes,
                                **({'metrics':None,'usage':None} if isinstance(response,Failure) else measurement(response))})
    if vision:
        for case in CASES:
            png, _, dimensions = render(case)
            image = ImageInput(png,ImageKind.IMAGE,SourceReference(case.name,'synthetic-v1',case.name),case.name)
            validate_png(image,budget.input_bytes)
            control=QualificationControl(budget)
            response = adapter.generate(request_for(image),control)
            row = {'case':case.name,'split':case.split,'dimensions':dimensions,'image_bytes':len(png),
                   'chat_wire_payload_bytes':control.chat_payload_bytes,'image_sha256':sha256(png).hexdigest()}
            if isinstance(response,Failure):
                row['failure']=response.code
            else:
                row.update(measurement(response))
                try:
                    row['scores']=scores(case,parse_observation(response.text))
                except Exception:
                    row['failure']='invalid_observation'
            result['cases'].append(row)
    # Qualification requires separate operator review of capability, data and measured results.
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--endpoint',required=True)
    parser.add_argument('--allow-endpoint',required=True)
    parser.add_argument('--runtime-version',required=True)
    parser.add_argument('--model',required=True)
    parser.add_argument('--digest',required=True)
    parser.add_argument('--context',required=True,type=int)
    parser.add_argument('--quantization',required=True)
    parser.add_argument('--timeout-ms',required=True,type=int)
    parser.add_argument('--gpu-layers',type=int,default=0)
    parser.add_argument('--vision',action='store_true')
    parser.add_argument('--ca-file')
    parser.add_argument('--client-cert')
    parser.add_argument('--client-key')
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--authorized-synthetic',action='store_true')
    args=parser.parse_args()
    endpoint=Endpoint(args.endpoint,args.runtime_version,gpu_layers=args.gpu_layers)
    if not args.authorized_synthetic or args.endpoint!=args.allow_endpoint or not 1<=args.timeout_ms<=60000:
        parser.error('Explicit synthetic qualification authorization and bounded timeout required')
    if args.output.exists():
        parser.error('Choose a new result path')
    manifest_digest=verify_manifest(args.manifest)
    tls=None
    if not endpoint.loopback:
        if not all((args.ca_file,args.client_cert,args.client_key)):
            parser.error('Private CA and approved client certificate required for remote qualification')
        tls=ssl.create_default_context(cafile=args.ca_file)
        tls.load_cert_chain(args.client_cert,args.client_key)
    ops={Operation.TEXT,Operation.CHAT,Operation.STRUCTURED}
    if args.vision: ops.add(Operation.VISION)
    config=ModelConfig(ModelId('ollama',args.model,args.digest),frozenset(ops),args.context,frozenset({Device.CPU}),
                       max_images=1 if args.vision else 0,image_tokens=2048 if args.vision else 0,
                       quantizations=frozenset({args.quantization}))
    with QualificationAdapter(config,endpoint,allowlist=frozenset({args.allow_endpoint}),tls=tls,authorized_synthetic=True) as adapter:
        result=qualify(adapter,vision=args.vision,timeout_ms=args.timeout_ms)
    result['manifest_digest']=manifest_digest
    with args.output.open('x',encoding='utf-8') as output:
        json.dump(result,output,indent=2,default=str)


if __name__=='__main__':
    main()
