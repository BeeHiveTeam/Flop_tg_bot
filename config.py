"""Local operator settings. Never store credentials in the source tree."""
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
home = Path(os.getenv('FLOP_HOME', Path.home()/'.config/flop-tg-bot')).resolve()
settings = home/'config.json'
if home.is_relative_to(ROOT):
    raise SystemExit('Keep FLOP_HOME outside the source checkout')
if home.exists() and (home.stat().st_uid != os.getuid() or home.stat().st_mode & 0o077):
    raise SystemExit('FLOP_HOME must be private to your account (mode 0700)')

def storage_key(address):
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    if not re.fullmatch('[1-9A-HJ-NP-Za-km-z]{48}', address):
        raise ValueError('Expected a public SS58 address (prefix 42)')
    number = 0
    for char in address:
        number = number*58 + alphabet.index(char)
    raw = number.to_bytes(35,'big')
    checksum = hashlib.blake2b(b'SS58PRE'+raw[:-2]).digest()[:2]
    if raw[0]!=42 or raw[-2:]!=checksum:
        raise ValueError('Invalid SS58 prefix or checksum')
    key = raw[1:-2]
    # Twox128(System) + Twox128(Account) + Blake2_128Concat(AccountId32)
    return ('0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9'
            + hashlib.blake2b(key,digest_size=16).hexdigest() + key.hex())

def validate(data):
    storage_key(data['address'])
    if not re.fullmatch('[a-z0-9][a-z0-9_-]*',data['project']):
        raise ValueError('Expected Docker Compose project name')
    if not Path(data['disk']).is_absolute() or not Path(data['disk']).is_dir():
        raise ValueError('Expected an existing absolute data directory')
    if not re.fullmatch(r'[^\r\n]{1,48}',data['name']) or int(data.get('min_sponsored',0))<0:
        raise ValueError('Invalid name or sponsored minimum')

if __name__ == '__main__':
    data = dict(address=input('Public validator SS58 address: ').strip(),
                project=input('Docker Compose project name: ').strip(),
                disk=input('Absolute path on validator data disk: ').strip(),
                name=input('Display name: ').strip(),
                min_sponsored=int(input('Minimum sponsored FLOP [0]: ') or 0))
    validate(data)
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
    with settings.open('x') as f:
        json.dump(data,f,indent=2)
    print('Saved',settings)
else:
    if not settings.is_file():
        raise SystemExit('Run python3 config.py first')
    data = json.loads(settings.read_text())
    validate(data)
    ADDRESS = data['address']
    ACCOUNT = storage_key(ADDRESS)
    os.environ['FLOP_VALIDATOR'] = ADDRESS
    project = data['project']+'-'
    name = data['name']
    disk = data['disk']
    minimum = int(data.get('min_sponsored',0))*10**18
    base = home/ADDRESS
    base.mkdir(mode=0o700,exist_ok=True)
    cfg = home/'telegram.json'
    binary = shutil.which('node') or 'node'
