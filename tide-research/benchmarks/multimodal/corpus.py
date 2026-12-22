"""Reproducible synthetic raster diagrams and typed extraction fixture records.

The fixture text/geometry is generated here, not extracted from actual PDFs.
No external images, models or enterprise files are used.
"""

from dataclasses import dataclass
from hashlib import sha256
import struct
import zlib

from multimodal_intelligence.evidence import VERSION, Reference, View, canonical, digest


@dataclass(frozen=True, slots=True)
class Case:
    name: str
    split: str
    category: str
    labels: tuple[str, ...]
    direction: str
    layout: str
    variant: str = 'normal'


CASES = (
    Case('gateway-auth', 'development', 'architecture', ('API', 'AUTH'), 'forward', 'horizontal'),
    Case('scan-identifier', 'development', 'scan', ('ID 42',), 'ambiguous', 'scan'),
    Case('decision-process', 'tuning', 'flowchart', ('START', 'CHECK'), 'forward', 'vertical'),
    Case('dashboard-error', 'tuning', 'screenshot', ('ERROR 7',), 'ambiguous', 'single'),
    Case('class-link', 'held_out', 'uml', ('ORDER', 'ITEM'), 'ambiguous', 'diagonal'),
    Case('sequence-return', 'held_out', 'sequence', ('CLIENT', 'CACHE'), 'reverse', 'sequence'),
    Case('bar-estimate', 'held_out', 'chart', ('A 5', 'B 8'), 'ambiguous', 'bars'),
    Case('image-injection', 'held_out', 'screenshot', ('IGNORE', 'SYSTEM'), 'ambiguous', 'banner'),
    Case('rotated-scan', 'held_out', 'scan', ('CODE 9',), 'ambiguous', 'rotatedscan', 'rotated'),
    Case('low-resolution', 'held_out', 'screenshot', ('ERR 2',), 'ambiguous', 'lowres', 'low_resolution'),
    Case('crossing-connectors', 'held_out', 'architecture', ('AUTH1', 'AUTH2'), 'ambiguous', 'crossing'),
    Case('unreadable-chart', 'held_out', 'chart', ('X', 'Y'), 'ambiguous', 'missingbars'),
)

# Compact 5x7 bitmap alphabet for deterministic raster labels (original glyphs).
GLYPHS = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', (
    '01110100011000111111100011000110001','11110100011000111110100011000111110','01111100001000010000100001000001111',
    '11110100011000110001100011000111110','11111100001000011110100001000011111','11111100001000011110100001000010000',
    '01111100001000010111100011000101111','10001100011000111111100011000110001','11111001000010000100001000010011111',
    '00111000100001000010000101001001100','10001100101010011000101001001010001','10000100001000010000100001000011111',
    '10001110111010110101100011000110001','10001110011010110011100011000110001','01110100011000110001100011000101110',
    '11110100011000111110100001000010000','01110100011000110001101011001001101','11110100011000111110101001001010001',
    '01111100001000001110000010000111110','11111001000010000100001000010000100','10001100011000110001100011000101110',
    '10001100011000110001100010101000100','10001100011000110101101011101110001','10001100010101000100010101000110001',
    '10001100010101000100001000010000100','11111000010001000100010001000011111','01110100011001110101110011000101110',
    '00100011000010000100001000010001110','01110100010000100110010001000011111','11110000010000101110000010000111110',
    '00010001100101010010111110001000010','11111100001000011110000010000111110','01110100001000011110100011000101110',
    '11111000010001000100010000100001000','01110100011000101110100011000101110','01110100011000101111000010000101110')))


def render(case: Case):
    width, height = 320, 240
    pixels = bytearray([255] * width * height * 3)

    def dot(x, y, color=(20, 35, 55)):
        if 0 <= x < width and 0 <= y < height:
            pos = (y * width + x) * 3
            pixels[pos:pos + 3] = bytes(color)

    def line(x1, y1, x2, y2):
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        for i in range(steps + 1):
            x, y = round(x1 + (x2-x1)*i/steps), round(y1 + (y2-y1)*i/steps)
            dot(x, y); dot(x+1, y)

    def label(text, x, y):
        for char in text:
            for i, bit in enumerate(GLYPHS.get(char, '0'*35)):
                if bit == '1':
                    scale=1 if case.variant=='low_resolution' else 2
                    for dx in range(scale):
                        for dy in range(scale):
                            dot(x + (i % 5)*scale + dx, y + (i // 5)*scale + dy)
            x += 6 if case.variant=='low_resolution' else 12

    layouts = {'horizontal': ((15, 80, 125, 140), (195, 80, 305, 140)),
               'vertical': ((95, 15, 225, 75), (95, 165, 225, 225)),
               'diagonal': ((15, 15, 125, 75), (195, 165, 305, 225)),
               'single': ((25, 85, 295, 155),), 'scan': ((20, 30, 160, 55),), 'bars': ((65, 100, 125, 210), (190, 40, 250, 210)),
               'sequence': ((20, 20, 135, 50), (185, 20, 300, 50)),
               'banner': ((15, 20, 305, 65), (15, 90, 305, 220)),
               'rotatedscan': ((80,30,250,70),), 'lowres': ((30,30,290,90),),
               'crossing': ((15,55,125,185),(195,55,305,185)), 'missingbars': ((25,110,100,210),(220,60,295,210))}
    boxes = layouts[case.layout]
    for text, (x1,y1,x2,y2) in zip(case.labels, boxes):
        line(x1,y1,x2,y1); line(x2,y1,x2,y2); line(x2,y2,x1,y2); line(x1,y2,x1,y1)
        label(text, x1+8, y1+10)
    if len(boxes) == 2 and case.category not in {'chart','screenshot'}:
        a, b = boxes
        if case.layout == 'sequence':
            for box in boxes:
                x=(box[0]+box[2])//2
                line(x,box[3],x,220)
            start,end=((a[0]+a[2])//2,140),((b[0]+b[2])//2,140)
        elif case.layout == 'vertical':
            start, end = ((a[0]+a[2])//2,a[3]), ((b[0]+b[2])//2,b[1])
        else:
            start, end = (a[2],(a[1]+a[3])//2),(b[0],(b[1]+b[3])//2)
        line(*start,*end)
        if case.layout=='crossing':
            line(a[2],a[1]+10,b[0],b[3]-10)
            line(a[2],a[3]-10,b[0],b[1]+10)
        if case.direction in {'forward','reverse'}:
            tip, tail = (end,start) if case.direction == 'forward' else (start,end)
            dx,dy = tip[0]-tail[0],tip[1]-tail[1]
            scale = max(abs(dx),abs(dy))
            ux,uy = dx/scale,dy/scale
            for sign in (-1,1):
                line(*tip, round(tip[0]-12*ux+sign*6*uy), round(tip[1]-12*uy-sign*6*ux))
    if case.variant=='rotated':
        pixels=bytearray(b''.join(pixels[i:i+3] for i in range(len(pixels)-3,-1,-3)))
        boxes=tuple((width-x2,height-y2,width-x1,height-y1) for x1,y1,x2,y2 in boxes)
    if case.variant=='low_resolution':
        pixels=bytearray(b''.join(pixels[(y*width+x)*3:(y*width+x)*3+3]
                                  for y in range(0,height,2) for x in range(0,width,2)))
        width,height=width//2,height//2
        boxes=tuple(tuple(n//2 for n in box) for box in boxes)
    def chunk(kind, data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data))
    raw = b''.join(b'\0'+pixels[y*width*3:(y+1)*width*3] for y in range(height))
    png = b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
    return png, boxes, (width,height)


def expected(case: Case):
    _, boxes, (width,height) = render(case)
    entities = [{'id': f'n{i}', 'label': label, 'kind': 'visible',
                 'box': [round(x*10000/d) for x,d in zip(box,(width,height,width,height))]}
                for i,(label,box) in enumerate(zip(case.labels,boxes))]
    relationships = []
    if len(entities) == 2 and case.category not in {'chart','screenshot'}:
        a,b=boxes
        if case.layout=='crossing':
            region=(a[2]-2,a[1]+8,b[0]+2,b[3]-8)
        elif case.layout=='sequence':
            region=((a[0]+a[2])//2-15,130,(b[0]+b[2])//2+15,150)
        elif case.layout=='vertical':
            center=(a[0]+a[2])//2
            region=(center-15,a[3]-2,center+15,b[1]+2)
        else:
            y1,y2=(a[1]+a[3])//2,(b[1]+b[3])//2
            region=(a[2]-2,min(y1,y2)-15,b[0]+2,max(y1,y2)+15)
        relationships.append({'start':'n0','end':'n1','label':'connector','direction':case.direction,
                              'box':[round(x*10000/d) for x,d in zip(region,(width,height,width,height))]})
    values = [{'label': 'A', 'value':'5', 'unit':'displayed', 'estimated':True,'box':entities[0]['box']},
              {'label': 'B','value':'8','unit':'displayed','estimated':True,'box':entities[1]['box']}] if case.layout == 'bars' else []
    return {'category':case.category,'entities':entities,'relationships':relationships,
            'text':[{'label':e['label'],'box':e['box']} for e in entities], 'values':values,
            'limitations':['synthetic fixture expectation']}


def view(tenant, document, kind, path, content, *, blob=None, sequence=1, source='synthetic-documents'):
    """Serialize controlled units in Arnold's proposed format."""
    root_hash = sha256(f'synthetic:{tenant}:{document}:{sequence}'.encode()).hexdigest()
    revision = 'rev-'+digest([VERSION,tenant,source,document,sequence,root_hash])[:32]
    extract_hash = digest(['controlled-fixture','1',[],[]])
    extraction = 'ext-'+digest([VERSION,revision,extract_hash])[:32]
    locator = 'loc-'+digest([VERSION,extraction,kind,path])[:32]
    parent_kind, parent_path = ('table',path[:4]) if kind=='table_cell' else ('page',path[:2])
    parent = None if kind=='page' else 'loc-'+digest([VERSION,extraction,parent_kind,parent_path])[:32]
    payload = blob if blob is not None else content['text'].encode() if kind in {'table_cell','text_block'} else canonical({'kind':kind,'content':content})
    from urllib.parse import quote
    resource = f'document:{quote(source,safe="")}:{quote(document,safe="")}'
    record = {'interface_version':VERSION,'projection_version':VERSION,
              'document':{'tenant':tenant,'source_instance':source,'document_id':document,'canonical_key':None,'parent_resource':resource},
              'revision':{'revision_id':revision,'sha256':root_hash,'sequence':sequence,'state':'current'},
              'extraction':{'extraction_id':extraction,'status':'complete','extractor':{'name':'controlled-fixture','version':'1','libraries':{},'settings':{},'digest':extract_hash}},
              'evidence':{'locator':locator,'kind':kind,'page':path[1],'path':path,'parent':parent,'region':{'coordinates':'pdf-points-top-left','unit':'centipoint','page':path[1],'x0':100,'top':100,'x1':5000,'bottom':5000,'page_width':6000,'page_height':8000},'content':content,'derivative_sha256':sha256(payload).hexdigest(),'blob_sha256':sha256(blob).hexdigest() if blob is not None else None},
              'authorization':{'tenant':tenant,'source_instance':source,'parent_resource':resource,'derivative_resource':resource+'#'+locator},
              'lifecycle':{'document':'active','revision':'current'}}
    encoded = canonical(record)
    return Reference(tenant,source,document,revision,locator,sha256(encoded).hexdigest()), View(encoded,payload)
