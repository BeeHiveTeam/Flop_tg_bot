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


# https://docs.flop.network/testnet-validator-prep/#upgrade
DOCS = 'https://docs.flop.network/testnet-validator-prep/'
APPROVED_NODE = 'ghcr.io/flop-labs/flop-core/node-testnet:v0.1.925@sha256:55900c6b3d71320accf6abd0867783e4b4cb436da4fc8683ae0e636efa5dd944'
NODE = re.compile(r'ghcr\.io/flop-labs/flop-core/node-testnet:v(\d+\.\d+\.\d+)@sha256:[0-9a-f]{64}')


def number(ref):
    match = NODE.fullmatch(ref)
    if not match:
        raise ValueError('Unexpected validator image')
    return tuple(map(int, match[1].split('.')))


def parse_active(html):
    sections = re.split(r"""<h2\b[^>]*\bid=["']upgrade["'][^>]*>""", html, flags=re.I)
    if len(sections) != 2:
        raise ValueError('Missing or ambiguous upgrade section')
    section = re.split(r'<h[12]\b', sections[1], maxsplit=1, flags=re.I)[0]
    text = ' '.join(re.sub('<[^>]+>', ' ', section).split())
    refs = re.findall(r'\bnew=([^\s]+)', text)
    if len(refs) != 1 or not NODE.fullmatch(refs[0]):
        raise ValueError('Unclear active validator reference')
    version = NODE.fullmatch(refs[0])[1]
    if not re.search(r'Every active Testnet validator must run node v'+re.escape(version)+r'(?=\s|\.(?:\s|$)|$)', text):
        raise ValueError('Unconfirmed active validator release')
    return refs[0]


def active_image():
    request = urllib.request.Request(DOCS,headers={'User-Agent':'FLOP-VersionMonitor/1.0'})
    with urllib.request.urlopen(request,timeout=9) as response:
        body = response.read(500001)
        if response.url != DOCS or len(body)>500000:
            raise ValueError('Unexpected operator page')
        return parse_active(body.decode())


def recommended(active=None):
    # The new-install manifest does not authorize upgrades of existing DA services.
    return {'node':active or APPROVED_NODE}
