"""Fetch only hash-locked binary wheels from public PyPI. No build or import."""
from hashlib import sha256
import json,re,sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

LOCK='8609280ca16c67819272aeed7948dac5845cef43ac31a4307807c2617c6c1d6d'

def metadata(entries, digest):
    hits=[r for r in entries if r.get('packagetype')=='bdist_wheel' and r.get('yanked') is False and r.get('digests',{}).get('sha256')==digest]
    if len(hits)!=1: raise ValueError('missing or ambiguous locked wheel')
    r=hits[0]; url=urlsplit(r['url'])
    if (url.scheme!='https' or url.netloc!='files.pythonhosted.org' or url.query or url.fragment
            or not re.fullmatch(r'[A-Za-z0-9_.+!-]+\.whl',r['filename']) or url.path.split('/')[-1]!=r['filename']
            or type(r['size'])!=int or not 0<r['size']<=256<<20):
        raise ValueError('unexpected locked wheel metadata')
    return r

def main(dest):
    raw=Path('tools/core-sql-linux-py312.lock').read_bytes()
    if sha256(raw).hexdigest()!=LOCK: raise ValueError('wheel lock not the reviewed revision')
    total=0
    for line in raw.decode().splitlines():
        name,version,digest=re.fullmatch(r'([A-Za-z0-9._-]+)==([A-Za-z0-9._+-]+) --hash=sha256:([0-9a-f]{64})',line).groups()
        with urlopen(f'https://pypi.org/pypi/{name}/{version}/json',timeout=30) as f:
            info=json.loads(f.read((4<<20)+1))
        row=metadata(info['urls'],digest)
        total+=row['size']
        if total>2<<30: raise ValueError('wheelhouse bound exceeded')
        with urlopen(row['url'],timeout=60) as f:
            if f.geturl()!=row['url']: raise ValueError('redirected wheel')
            data=f.read(row['size']+1)
        if len(data)!=row['size'] or sha256(data).hexdigest()!=digest: raise ValueError('wheel mismatch')
        (dest/row['filename']).write_bytes(data)

if __name__=='__main__':
    main(Path(sys.argv[1]))
