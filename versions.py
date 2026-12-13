import hashlib, io, json, re, tarfile, urllib.request

def latest():
    url='https://api.github.com/repos/flop-labs/network/releases/tags/testnet%2Fv0.1.0-early.1'
    with urllib.request.urlopen(url,timeout=12) as r:
        assets=json.load(r)['assets']
    candidates={}
    for asset in assets:
        match=re.fullmatch(r'validator-public-testnet-(\d+)\.(\d+)\.(\d+)-testnet\.(\d+)\.tar\.gz',asset['name'])
        if match:
            candidates[tuple(map(int,match.groups()))]=asset
    asset=candidates[max(candidates)]
    link=asset['browser_download_url']
    if not link.startswith('https://github.com/flop-labs/network/releases/download/'):
        raise ValueError('Unexpected release URL')
    with urllib.request.urlopen(link,timeout=15) as r:
        data=r.read(16000001)
    if len(data)>16000000 or 'sha256:'+hashlib.sha256(data).hexdigest()!=asset['digest']:
        raise ValueError('Bundle verification failed')
    with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
        member,=[m for m in archive if m.isfile() and m.name.split('/')[-1]=='manifest.json' and m.size<200000]
        images=json.load(archive.extractfile(member))['images']
    result={}
    for key,image in [('node','node-testnet'),('daValidator','da-validator')]:
        ref=images[key]['ref']
        if not re.fullmatch(r'ghcr\.io/flop-labs/flop-core/'+image+r':v[0-9.]+@sha256:[a-f0-9]{64}',ref):
            raise ValueError('Unexpected image name')
        result[key]=ref
    return result

# Active-seat upgrade published separately from the installer by sv:
# https://github.com/flop-labs/network/issues/2826#issuecomment-7665429664
APPROVED_NODE='ghcr.io/flop-labs/flop-core/node-testnet:v0.1.713@sha256:cc97df2023ae4b340bbbe02a1fd99e0153e509edeae7ab6f51a7b661c3c82b18'

def recommended(bundle):
    def number(ref):
        return tuple(map(int,ref.split(':v')[1].split('@')[0].split('.')))
    refs=bundle.copy()
    if number(bundle['node'])<number(APPROVED_NODE):
        refs['node']=APPROVED_NODE
    return refs
