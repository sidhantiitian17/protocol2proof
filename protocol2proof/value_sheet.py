"""Local scalar value worksheet. A staged entry is neither review nor clinical signoff."""
from collections import OrderedDict
from hashlib import sha256
from io import BytesIO
import re
from zipfile import ZipFile,BadZipFile
from xml.etree.ElementTree import iterparse,ParseError
from threading import Lock
from secrets import token_urlsafe
from fastapi import Request, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook,load_workbook
from .blind_worksheet import _check_zip
from .recall_dev import canonical,digest
from .draft_values import check_values,ValueRefused

MIME="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEADER=["Key","Basis","Item","Field","Enter text"]
LIMIT=2000

def snapshot(v):
    return digest(canonical([v["value_scope"],v["value_revision"],[h["id"] for h in v["history"]],
                             [(g["key"],g["basis"]) for g in v["gaps"]]]))

def template(v):
    if len(v["gaps"])>LIMIT:raise ValueError("Too many worksheet rows.")
    b=Workbook();s=b.active;s.title="Local values"
    s.append(["Local rehearsal only",snapshot(v)]);s.append(HEADER)
    for g in v["gaps"]:
        s.append([g["key"],g["basis"],g["label"],g["field"],None])
        for cell in s[s.max_row][:4]:cell.data_type="s"
    buf=BytesIO();b.save(buf);return buf.getvalue()

def read(raw,v):
    _check_zip(raw)
    # Inspect actual cell coordinates, not just the worksheet dimension hint.
    allowed={"[Content_Types].xml","_rels/.rels","docProps/app.xml","docProps/core.xml",
             "xl/workbook.xml","xl/_rels/workbook.xml.rels","xl/styles.xml","xl/theme/theme1.xml",
             "xl/sharedStrings.xml","xl/worksheets/sheet1.xml"}
    with ZipFile(BytesIO(raw)) as z:
        if set(z.namelist())-allowed:raise ValueError("Unexpected workbook component.")
        seen=set()
        with z.open("xl/worksheets/sheet1.xml") as part:
            for _,el in iterparse(part,events=("end",)):
                tag=el.tag.rsplit("}",1)[-1]
                if tag=="f":raise ValueError("Formulas are not permitted.")
                if tag in ("row","c"):
                    coord=el.get("r","")
                    match=re.fullmatch(r"(?:[A-E])?([1-9][0-9]{0,4})" if tag=="row" else r"[A-E]([1-9][0-9]{0,4})",coord)
                    if not match or int(match[1])>min(len(v["gaps"]),LIMIT)+2 or (tag,coord) in seen:
                        raise ValueError("Invalid or duplicate physical location.")
                    seen.add((tag,coord))
                el.clear()
    b=load_workbook(BytesIO(raw),read_only=True,data_only=False)
    try:
        if b.sheetnames!=["Local values"]:raise ValueError("Unexpected sheets.")
        s=b.active
        if s.max_row!=2+len(v["gaps"]) or s.max_row>LIMIT+2 or s.max_column!=5:raise ValueError("Changed worksheet shape.")
        rows=iter(s.rows);head=next(rows)
        if [c.value for c in head]!=["Local rehearsal only",snapshot(v),None,None,None]:raise ValueError("Stale or different worksheet.")
        if [c.value for c in next(rows)]!=HEADER:raise ValueError("Unknown columns.")
        known={g["key"]:g for g in v["gaps"]};seen=set();out=[]
        for row in rows:
            if any(c.data_type in ("f","e") for c in row):raise ValueError("Enter plain text only.")
            key,basis,label,field,val=(c.value for c in row);g=known.get(key)
            if key in seen or g is None or (basis,label,field)!=(g["basis"],g["label"],g["field"]):raise ValueError("Unknown, duplicate or altered row.")
            seen.add(key)
            if val is not None:
                if not isinstance(val,str) or not val.strip():raise ValueError("Only explicit nonempty text values are supported.")
                out.append(dict(key=key,basis=basis,value=val))
        if not out:raise ValueError("No values entered.")
        return out
    finally:b.close()

def attach_sheet(app,desk,read_json,read_body):
    stages=OrderedDict();lock=Lock();prefix="/api/study-draft/value-sheet"
    @app.get(prefix+".xlsx")
    def download(study:str,version:str):
        return Response(template(desk.view(study,version)),media_type=MIME,headers={"Content-Disposition":'attachment; filename="local-values.xlsx"'})
    @app.post(prefix+"/preview")
    async def preview(request:Request,study:str,version:str):
        raw=await read_body(request,8*1024*1024,"Worksheet",types=(MIME,))
        v=desk.view(study,version)
        try:
            entries=read(raw,v)
            check_values(dict(reviewer="local preview",values=entries),v["gaps"],[],scope=v["value_scope"])
        except (ValueError,BadZipFile,KeyError,ParseError,TypeError,OSError) as ex:raise HTTPException(400,"Invalid, stale or unsupported worksheet.") from ex
        token=token_urlsafe(32);gaps={g["key"]:g for g in v["gaps"]}
        with lock:
            if len(stages)>=16:stages.popitem(last=False)
            stages[token]=(study,version,snapshot(v),sha256(raw).hexdigest(),entries)
        return {"stage":token,"local_only":True,"rows":[{**e,"label":gaps[e["key"]]["label"],"field":gaps[e["key"]]["field"]} for e in entries]}
    @app.post(prefix+"/save")
    async def save(request:Request,study:str,version:str):
        body=await read_json(request)
        if not isinstance(body,dict) or set(body)!={"stage","selected","reviewer","confirm_local"}:
            raise HTTPException(400,"Expected only preview, row selection, local reviewer and confirmation.")
        token=body["stage"];keys=body["selected"]
        if not isinstance(token,str) or body.get("confirm_local") is not True or not isinstance(keys,list) or not keys or not all(isinstance(k,str) for k in keys) or len(keys)!=len(set(keys)):raise HTTPException(400,"Choose specific rows.")
        with lock:
            record=stages.get(token)
            if record is None or record[:2]!=(study,version):raise HTTPException(409,"Preview no longer available.")
            v=desk.view(study,version)
            if snapshot(v)!=record[2]:raise HTTPException(409,"Review changed. Preview again.")
            known={e["key"]:e for e in record[4]}
            if not set(keys)<=known.keys():raise HTTPException(400,"Unknown selection.")
            try:
                who,entries=check_values(dict(reviewer=body.get("reviewer"),values=[known[k] for k in keys]),v["gaps"],[],scope=v["value_scope"])
                with desk.store._lock:
                    current=desk.store._db.execute("SELECT COALESCE(MAX(id),0) FROM mapping_decisions WHERE study=? AND version=?",(study,version)).fetchone()[0]
                    if current!=max((h["id"] for h in v["history"]),default=0):raise HTTPException(409,"Mappings changed.")
                    desk.values.add(study,version,who,entries,expected_revision=v["value_revision"])
            except ValueRefused as ex:raise HTTPException(409,str(ex)) from ex
            del stages[token]
        return {"recorded":len(entries),"clinical_signoff":False,"local_only":True}
