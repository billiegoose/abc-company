"""Compare independent implementations, including the entire bitstream."""
import hashlib
import json
from pathlib import Path
import sys


def load(p):
    return json.loads(p.read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(left, right):
    result = {}
    def match(stage, name, *, canonical_json=False):
        a = (left[stage]/name).read_bytes()
        b = (right[stage]/name).read_bytes()
        raw_equal = a == b
        if canonical_json:
            a, b = (json.dumps(json.loads(x), sort_keys=True, separators=(',', ':')).encode() for x in (a,b))
        if a != b:
            raise ValueError(f'independent rebuild differs: {stage}/{name}: {sha(a)} vs {sha(b)}')
        result[f'{stage}/{name}'] = dict(sha256=sha(a), bytes=len(a), rawEqual=raw_equal, canonicalJson=canonical_json)
    match('elaborate', 'rtl-files.json')
    for name in load(left['elaborate']/'rtl-files.json'):
        match('elaborate', name)
    for stage in ('elaborate','map','route'):
        for name in ('pins.xdc','clocks.py','clocks.json'):
            match(stage,name)
    match('map','netlist.json',canonical_json=True)
    match('route','routed.json',canonical_json=True)
    match('route','top.fasm')
    match('pack','packed.fasm')
    match('pack','top.frames')
    a,b = (load(x['accept']/'acceptance.json') for x in (left,right))
    for key in ('device','recipe_sha256','seed','clocks','evidence','fasm_sha256'):
        if a[key] != b[key]:
            raise ValueError('independent acceptance differs: '+key)
    bits = [(x['pack']/'blink.bit').read_bytes() for x in (left,right)]
    payloads = []
    headers = []
    for data, paths in zip(bits,(left,right)):
        header,sync,payload = data.partition(bytes.fromhex('aa995566'))
        identity = load(paths['pack']/'bitstream-identity.json')
        if not sync or not payload or len(payload)%4 or identity['configurationSha256'] != sha(payload) or identity['bitstreamSha256'] != sha(data):
            raise ValueError('bitstream identity evidence mismatch')
        headers.append(dict(sha256=sha(header),hex=header.hex()))
        payloads.append(payload)
    if payloads[0] != payloads[1]:
        raise ValueError('independent configuration packet streams differ')
    if bits[0] != bits[1]:
        raise ValueError('independent full bitstreams differ')
    return dict(schema=1,status='passed',stages=[{k:str(v) for k,v in x.items()} for x in (left,right)],artifacts=result,configurationSha256=sha(payloads[0]),configurationBytes=len(payloads[0]),fullBitstreamSha256=[sha(x) for x in bits],fullBitstreamEqual=bits[0]==bits[1],headers=headers)


if __name__ == '__main__':
    stages = ('elaborate','map','route','accept','pack')
    out,*paths = map(Path,sys.argv[1:])
    if len(paths) != 10 or any(a == b for a,b in zip(paths[:5],paths[5:])):
        raise ValueError('expected five independently realized stage pairs')
    result=compare(dict(zip(stages,paths[:5])),dict(zip(stages,paths[5:])))
    out.mkdir()
    (out/'reproducibility.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
