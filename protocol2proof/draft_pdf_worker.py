"""Bounded child process for literal PDF tables. No OCR, actions, or table joining."""
import io
import json
import re
import sys

MAX_BYTES, MAX_PAGES, MAX_CELLS, MAX_CHARS = 8 << 20, 100, 10_000, 500_000


def main():
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(768 << 20,768 << 20))
        resource.setrlimit(resource.RLIMIT_CPU,(15,15))
        import pdfplumber
        data=sys.stdin.buffer.read(MAX_BYTES+1)
        if not 0<len(data)<=MAX_BYTES:return 2
        tables=[];texts=[];chars=cells=0
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not 0<len(pdf.pages)<=MAX_PAGES:return 2
            for page in pdf.pages:
                if page.annots:return 2
                chars+=len(page.chars)
                if chars>MAX_CHARS:return 2
                # A line-wrapped cell remains one cell, not a continuation
                # row; unrelated page tables are never joined.
                found=page.find_tables()
                boxes=[table.bbox for table in found]
                for table in found:
                    rows=table.extract()
                    if any(v is None for row in rows for v in row):return 2
                    cells+=sum(map(len,rows))
                    if cells>MAX_CELLS:return 2
                    tables.append([[" ".join(v.split()) for v in row] for row in rows])
                def outside(obj):
                    if obj["object_type"]!="char":return True
                    x,y=(obj["x0"]+obj["x1"])/2,(obj["top"]+obj["bottom"])/2
                    return not any(a<=x<=b and c<=y<=d for a,c,b,d in boxes)
                txt=page.filter(outside).extract_text() or ""
                texts.extend(re.split(r"[\r\n]+",txt))
                page.close()
        if not tables:return 2
        payload=json.dumps([tables,texts],ensure_ascii=True).encode()
        if len(payload)>2 << 20:return 2
        sys.stdout.buffer.write(payload)
        return 0
    except ImportError:
        return 3
    except Exception:
        return 2


if __name__=="__main__":
    raise SystemExit(main())
