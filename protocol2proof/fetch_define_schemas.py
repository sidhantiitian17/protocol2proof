"""Optional fetch of unchanged CDISC schema files into a NEW local directory. No study data sent."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.request import urlopen
from .define_delivery import PINS,XSD_REV
from .sponsor_delivery import digest

BASE="https://raw.githubusercontent.com/cdisc-org/data-definition-engine/"+XSD_REV+"/"
def fetch(out):
    if out.exists():raise ValueError("Choose an unused destination; refusing to overwrite")
    pins=json.loads(PINS.read_bytes())
    def one(entry):
        name,sha=entry
        with urlopen(BASE+name,timeout=30) as response:
            data=response.read(512*1024+1)
        if len(data)>512*1024 or digest(data)!=sha:raise ValueError("CDISC schema digest mismatch: "+name)
        return name,data
    with ThreadPoolExecutor(max_workers=3) as pool:
        schemas=dict(pool.map(one,pins.items()))
    out.mkdir(mode=0o700)
    for name,data in schemas.items():
        p=out/name;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("xb") as dst:dst.write(data)
    return len(schemas)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--out",required=True,type=Path)
    a=parser.parse_args()
    try:print(f"{fetch(a.out)} pinned schema files verified ({XSD_REV})")
    except (ValueError,OSError) as e:parser.exit(2,f"Refused: {e}\n")
if __name__=="__main__":main()
