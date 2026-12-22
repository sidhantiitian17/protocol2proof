"""Literal, table-bound Word/PDF intake to draft source, never clinical approval."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile, ZipFile, ZIP_STORED, ZIP_DEFLATED

from lxml import etree
from .narrative import _xml, _para, WORD, CT, MAIN_TYPE, NarrativeError

LIMIT=8 << 20
EXT="https://nest3.0/usdm-ext/"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,60}")
CONDITION = re.compile(r"\b(?:if|unless|only|conditional(?:ly)?|when|except|either|optional|as needed|as indicated|if applicable)\b",re.I)
FOOTNOTE = re.compile(r"\s*\([a-z0-9]{1,2}\)$|[*†‡]$")
DAY = re.compile(r"Day (-?\d{1,4})(?:\s*±\s*(\d{1,3})\s+days?)?",re.I)
STRUCTURAL = {"ins","del","moveFrom","moveTo","footnoteReference","endnoteReference","gridSpan","vMerge",
              "altChunk","object","fldSimple","instrText","fldChar","subDoc","sdt","vanish","webHidden","specVanish"}


class DocumentRefused(ValueError):
    """Unsupported or ambiguous structured protocol document."""


def kind_of(raw):
    if not isinstance(raw,(bytes,bytearray)):return None
    return {b"PK\x03\x04":"Word",b"%PDF":"PDF"}.get(bytes(raw[:4]))


def _inert_toc(paragraph):
    # Ignore a top-level, ordinary Word table-of-contents field only. Never
    # evaluate the instruction, read cached text as evidence, or ignore an
    # arbitrary paragraph that happens to contain a TOC instruction.
    if paragraph.tag != WORD+"p":
        return False
    if any(c.tag not in {WORD+"pPr",WORD+"r"} for c in paragraph):
        return False
    content=[]
    for run in paragraph.findall(WORD+"r"):
        for child in run:
            if child.tag != WORD+"rPr":
                content.append(child)
    if len(content)<4:
        return False
    def field(el, name):
        return el.tag==WORD+"fldChar" and el.get(WORD+"fldCharType")==name and len(el)==0
    instr=content[1]
    return (field(content[0],"begin") and instr.tag==WORD+"instrText" and len(instr)==0 and
            ' '.join((instr.text or '').split()) in {'TOC',r'TOC \o "1-2" \h \z \u'} and
            field(content[2],"separate") and field(content[-1],"end") and
            all(el.tag==WORD+"t" and len(el)==0 for el in content[3:-1]) and
            not any(etree.QName(el).localname in STRUCTURAL-{"fldChar","instrText"}
                    for el in paragraph.iter() if isinstance(el.tag,str)))


def _word(raw, *, inventory=False):
    try:
        with ZipFile(BytesIO(raw)) as z:
            info=z.infolist(); names=[i.filename for i in info]
            if len(info)>1024 or len(names)!=len(set(names)) or sum(i.file_size for i in info)>24<<20:
                raise DocumentRefused("DOCX archive resource limit")
            if any(i.flag_bits & 1 or i.compress_type not in (ZIP_STORED,ZIP_DEFLATED) or
                   i.file_size>LIMIT or any(x in i.filename.lower() for x in ("vba","activex","embeddings/")) for i in info):
                raise DocumentRefused("Active, protected, or oversized DOCX parts are unsupported")
            for name in names:
                if name.endswith(".rels"):
                    xml=_xml(z.read(name))
                    if any(el.get("TargetMode","").casefold()=="external" for el in xml.iter()):
                        raise DocumentRefused("External DOCX relationships are unsupported")
            cts=_xml(z.read("[Content_Types].xml"))
            if [el.get("ContentType") for el in cts.findall(CT+"Override")
                if el.get("PartName")=="/word/document.xml"]!=[MAIN_TYPE]:
                raise DocumentRefused("Not a standard DOCX document")
            xml=_xml(z.read("word/document.xml"))
    except (OSError,RuntimeError,KeyError,BadZipFile,etree.XMLSyntaxError,NarrativeError) as exc:
        raise DocumentRefused("Unreadable or unsafe DOCX") from exc
    body=xml.find(WORD+"body")
    if xml.tag!=WORD+"document" or body is None:
        raise DocumentRefused("Invalid DOCX body")
    tables=[]; texts=[]; cells=0; sections=[]; section=None; ignored_fields=0
    for child in body:
        if inventory and _inert_toc(child):
            ignored_fields+=1
            continue
        if any(etree.QName(el).localname in STRUCTURAL for el in child.iter() if isinstance(el.tag,str)):
            raise DocumentRefused("Unresolved changes, notes, hidden or merged layout in DOCX")
        if child.tag==WORD+"p":
            text,kind=_para(child)
            if kind=="complex":raise DocumentRefused("Unsupported DOCX paragraph layout")
            texts.append(text)
            style=child.find(WORD+"pPr/"+WORD+"pStyle")
            if style is not None and re.fullmatch(r"Heading[1-9]",style.get(WORD+"val",""),re.I):
                section=text if 0<len(text)<=256 else None
        elif child.tag==WORD+"tbl":
            if len(list(child.iter(WORD+"tbl")))!=1:raise DocumentRefused("Nested DOCX tables are unsupported")
            rows=[]
            for row in child.findall(WORD+"tr"):
                values=[]
                for cell in row.findall(WORD+"tc"):
                    parts=[_para(p) for p in cell.findall(WORD+"p")]
                    if any(kind=="complex" for _,kind in parts):raise DocumentRefused("Unsupported DOCX cell layout")
                    values.append(" ".join(" ".join(t for t,_ in parts).split()))
                cells+=len(values)
                if cells>10_000:raise DocumentRefused("DOCX table cell limit")
                rows.append(values)
            tables.append(rows)
            sections.append(section)
        elif inventory and child.tag in {WORD+"bookmarkStart",WORD+"bookmarkEnd"} and not len(child) and not (child.text or "").strip():
            continue
        elif child.tag!=WORD+"sectPr":
            raise DocumentRefused("Unsupported DOCX body structure")
    if inventory:
        return tables, sections, sum(bool(t) for t in texts), ignored_fields
    return tables,texts


def _pdf(raw):
    worker=Path(__file__).with_name("draft_pdf_worker.py")
    try:
        out=subprocess.run([sys.executable,"-I",str(worker)],input=raw,stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL,timeout=25)
        if out.returncode==3:
            raise DocumentRefused("Structured PDF parser is unavailable; use DOCX or USDM JSON")
        if out.returncode or len(out.stdout)>2<<20:
            raise DocumentRefused("PDF is out of bounds, annotated, malformed, or lacks ruled tables")
        return json.loads(out.stdout)
    except (OSError,subprocess.TimeoutExpired,json.JSONDecodeError) as exc:
        raise DocumentRefused("PDF could not be read within limits") from exc


def _norm(text):
    return " ".join(text.casefold().split())


def _one(tables, headers, *, exact=True, optional=False):
    found=[(i,t) for i,t in enumerate(tables,1) if t and
           tuple(map(_norm,t[0]))[:len(headers)]==tuple(map(_norm,headers))]
    if optional and not found:return None,[]
    if len(found)!=1:
        raise DocumentRefused("Expected exactly one unique table: "+headers[0])
    i, table=found[0]
    if (exact and len(table[0])!=len(headers)) or any(len(row)!=len(table[0]) for row in table):
        raise DocumentRefused("Unexpected columns or missing table cells: "+headers[0])
    return i,table


def _unique(rows, columns, desc):
    for col in columns:
        data=[_norm(row[col]) for row in rows]
        if not data or "" in data or len(set(data))!=len(data):
            raise DocumentRefused("Missing or duplicate "+desc)


def _attrs(**values):
    return [dict(url=EXT+k,valueString=str(v)) for k,v in values.items() if v not in (None,"")]


def _compile(tables,texts,source,digest):
    front_index, front=_one(tables,("Item","Entry"))
    _unique(front[1:],(0,),"cover fields")
    title={_norm(k):v for k,v in front[1:]}
    study,version=title.get("sponsor protocol identifier"),title.get("version number")
    if not (study and ID.fullmatch(study) and version and re.fullmatch(r"[0-9]+\.[0-9]+",version)):
        raise DocumentRefused("Cover must name an exact study identifier and numeric version")
    visit_idx, vt=_one(tables,("USDM Encounter ID","Visit","Window"))
    act_idx, at=_one(tables,("USDM Activity ID","Activity","Biomedical concept(s)"),exact=False)
    lab_idx, lt=_one(tables,("Panel","Parameter","Specimen","Reporting unit"),exact=False,optional=True)
    soa_idx, soa=_one(tables,("Activity",),exact=False)
    ancillary = ("objective id","endpoint id","endpoint")
    supported = {front_index, visit_idx, act_idx, lab_idx, soa_idx}
    for i,table in enumerate(tables,1):
        if i in supported:
            continue
        if (not table or tuple(map(_norm,table[0]))!=ancillary
                or any(len(row)!=3 for row in table)):
            raise DocumentRefused("Unrecognized table could qualify schedule applicability")
    # This narrow grammar does not claim to interpret document narrative.
    # Only recognized headings and separately scoped, never-applied
    # endpoint/criterion quotations may accompany the schedule.
    heading = re.compile(r"\d+(?:\.\d+)*\.? (?:schedule of activities|objectives(?: and endpoints)?|eligibility criteria|inclusion(?: criteria)?|exclusion(?: criteria)?|identifiers)",re.I)
    statement = re.compile(r"(?:Objective|Endpoint) \([A-Z]+-\d+\): .+|(?:IN|EX)-\d+ .+")
    for text in texts:
        text=" ".join(text.split())
        if text and not (heading.fullmatch(text) or statement.fullmatch(text)):
            raise DocumentRefused("Unbound document prose could qualify the schedule; use structured source")
    allowed_extra=lambda t,n:len(t[0])==n or (len(t[0])==n+1 and _norm(t[0][-1])=="data source")
    if not allowed_extra(at,3) or (lt and not allowed_extra(lt,4)):
        raise DocumentRefused("Unsupported activity or laboratory columns")
    vn, ar=vt[1:],at[1:]
    _unique(vn,(0,1),"visit IDs or labels"); _unique(ar,(0,1),"activity IDs or labels")
    if len(soa)<4 or len(soa[0])<2:
        raise DocumentRefused("Empty schedule")
    tail=1 if _norm(soa[0][-1])=="section" else 0
    width=len(soa[0])-tail
    if (([_norm(c) for c in soa[0][1:width]]!=[_norm(r[1]) for r in vn]) or
        _norm(soa[1][0])!="epoch" or _norm(soa[2][0]) not in {"day / window","day/window"} or
        [_norm(c) for c in soa[2][1:width]]!=[_norm(r[2]) for r in vn]):
        raise DocumentRefused("Schedule visit names or windows disagree with explicit visit identifiers")
    body=soa[3:]
    _unique(body,(0,),"schedule activity rows")
    if {_norm(r[0]) for r in body}!={_norm(r[1]) for r in ar}:
        raise DocumentRefused("Schedule and activity appendix rows do not agree exactly")
    if any(re.match(r"\s*(?:notes?|footnotes?)\s*:",t,re.I) for t in texts):
        raise DocumentRefused("Schedule scope may depend on document notes; use structured source")
    if any(CONDITION.search(name) or FOOTNOTE.search(name) for _,name,*_ in ar+vn):
        raise DocumentRefused("Qualified activities or visits need structured source")
    for row in body:
        if any(_norm(mark) not in {"","x","-","–","—"} for mark in row[1:width]):
            raise DocumentRefused("Nonliteral or qualified schedule cell")
        if not any(_norm(mark)=="x" for mark in row[1:width]):
            raise DocumentRefused("Activity has no positive literal occurrence")
    if any(not ID.fullmatch(r[0]) for r in ar+vn):
        raise DocumentRefused("Unsupported or missing identifier")
    labs={}
    for r in lt[1:]:
        _,name,specimen,unit,*route=r
        if not all((name,specimen,unit)):
            raise DocumentRefused("Incomplete laboratory specimen or unit")
        key=(_norm(name),specimen,unit,_norm(route[0]) if route else "")
        if key in labs:raise DocumentRefused("Duplicate laboratory identity")
        labs[key]=(r,route)
    activities=[]; concepts={}; observations=[]; pending=[]
    marks={_norm(r[0]):r for r in body}
    for ix,(id_,name,names,*route) in enumerate(ar,2):
        route=route[0] if route else ""
        if not route:pending.append({"activity_id":id_,"reason":"data_source_unverified"})
        if CONDITION.search(route):raise DocumentRefused("Qualified acquisition route")
        keys=[]; wanted=[n.strip() for n in names.split(";") if n.strip()]
        if len(set(map(_norm,wanted)))!=len(wanted):raise DocumentRefused("Duplicate concept on an activity")
        for n in wanted:
            matching=[key for key in labs if key[0]==_norm(n) and (not key[3] or key[3]==_norm(route))]
            if len(matching)>1 or (not matching and any(key[0]==_norm(n) for key in labs)):
                raise DocumentRefused("Laboratory concept has ambiguous specimen, unit or route")
            identity=(*matching[0][:3],_norm(route)) if matching else (_norm(n),"","",_norm(route))
            if identity not in concepts:
                concepts[identity]=dict(id=f"DOC-BC-{len(concepts)+1}",name=n,properties=[],
                                        extensionAttributes=_attrs(specimen=identity[1],protocolUnit=identity[2]))
            keys.append(concepts[identity]["id"])
        raw=marks[_norm(name)];section=raw[-1] if tail else None
        if section and not re.fullmatch(r"\d+(?:\.\d+)*",section):
            raise DocumentRefused("Unrecognized schedule section or note")
        activities.append(dict(id=id_,name=name,biomedicalConceptIds=keys,
                               extensionAttributes=_attrs(dataSource=route,m11Section=section)))
        observations.append({"activity_id":id_,"source_row":f"document:table:{act_idx}:row:{ix}"})
    encounters=[];timings=[];instances=[]
    for ix,(id_,name,window) in enumerate(vn,1):
        if CONDITION.search(window):raise DocumentRefused("Conditional visit timing")
        m=DAY.fullmatch(window)
        enc=dict(id=id_,name=name,label=name,description=window)
        if m:
            enc["scheduledAtId"]="TIM-"+id_
            enc["extensionAttributes"]=_attrs(nominalStudyDay=m[1])
            timings.append(dict(id=enc["scheduledAtId"],windowLower=f"P{m[2]}D" if m[2] else None,
                                windowUpper=f"P{m[2]}D" if m[2] else None))
        else:pending.append({"encounter_id":id_,"reason":"nominal_day_unverified"})
        encounters.append(enc)
        instances.append(dict(id="I-"+id_,encounterId=id_,
                          activityIds=[a["id"] for a in activities if _norm(marks[_norm(a["name"])][ix])=="x"]))
    design=dict(id="DESIGN-DOC",encounters=encounters,activities=activities,
                scheduleTimelines=[dict(id="TL-DOC",instances=instances,timings=timings)])
    protocol={"study":{"id":study,"name":study,"versions":[dict(id="V-DOC",versionIdentifier=version,
        studyIdentifiers=[dict(id="ID-DOC",text=study)],studyDesigns=[design],biomedicalConcepts=list(concepts.values()),
        extensionAttributes=_attrs(readFromDocument=source,documentSha256=digest))]}}
    report=dict(source=source,source_sha256=digest,clinical_signoff=False,authority="source-derived draft only",
                schedule_table=f"document:table:{soa_idx}",observations=observations,pending=pending,
                notes=["Only literal schedule, identity, and laboratory metadata tables were interpreted.",
                       "Unparsed narrative, endpoints, cohort scope, trial design and sponsor mappings are not inferred."])
    return protocol,report


def read_document(raw):
    if type(raw) is not bytes or not 0<len(raw)<=LIMIT:
        raise DocumentRefused("Missing document or document exceeds the 8 MiB limit")
    source=kind_of(raw)
    if source is None:raise DocumentRefused("Expected DOCX or ruled-table PDF")
    tables,texts=_word(raw) if source=="Word" else _pdf(raw)
    return _compile(tables,texts,source,sha256(raw).hexdigest())


def inspect_partial_document(raw):
    """Quote bounded DOCX identity tables; never construct a protocol or schedule."""
    if type(raw) is not bytes or not 0<len(raw)<=LIMIT or kind_of(raw)!="Word":
        raise DocumentRefused("Expected a DOCX document within the 8 MiB limit")
    tables,sections,paragraph_count,ignored_fields=_word(raw,inventory=True)
    cover_idx,cover=_one(tables,("Item","Entry"))
    # Recognize a trailing label colon (not an alternate name or fuzzy lookup).
    cover_keys=[_norm(row[0]).removesuffix(":").rstrip() for row in cover[1:]]
    if not all(cover_keys) or len(set(cover_keys))!=len(cover_keys):
        raise DocumentRefused("Missing or duplicate cover fields")
    title=dict(zip(cover_keys,(row[1] for row in cover[1:])))
    study,version=title.get("sponsor protocol identifier"),title.get("version number")
    if not (study and ID.fullmatch(study) and version and re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}",version)):
        raise DocumentRefused("Cover must uniquely identify a study and numeric version")
    vi,visit=_one(tables,("USDM Encounter ID","Visit","Window"))
    ai,activity=_one(tables,("USDM Activity ID","Activity","Biomedical concept(s)"),exact=False)
    if len(activity[0]) not in {3,4} or (len(activity[0])==4 and _norm(activity[0][3])!="data source"):
        raise DocumentRefused("Unexpected columns in the activity identity appendix")
    observations=[]
    for kind,idx,table in (("visit",vi,visit),("activity",ai,activity)):
        rows=table[1:]
        _unique(rows,(0,),"appendix IDs")
        for row_index,row in enumerate(rows,2):
            id_,name,metadata,*rest=row
            if not ID.fullmatch(id_) or not name or any(len(x)>1000 for x in row):
                raise DocumentRefused("Unsupported or missing appendix identity")
            observation={"kind":kind,"id":id_,"label":name,"section":sections[idx-1],
                         "source_row":f"document:table:{idx}:row:{row_index}"}
            if kind=="visit":
                observation["stated_window"]=metadata
            else:
                observation["stated_biomedical_concepts"]=metadata
                if rest:observation["stated_data_source"]=rest[0]
            observations.append(observation)
    candidate_tables=[(idx,t) for idx,t in enumerate(tables,1)
                      if idx not in {cover_idx,vi,ai} and t and t[0] and _norm(t[0][0])=="activity"]
    literal_cells,shape=_schedule_inventory(candidate_tables,observations,sections)
    return dict(study=study,version=version,source="Word",source_sha256=sha256(raw).hexdigest(),
                clinical_signoff=False,confirmable=False,authority="source inventory only; schedule not reconstructed",
                observations=observations,
                coverage=dict(visits=len(visit)-1,activities=len(activity)-1,tables=len(tables),
                              schedule_tables_uninterpreted=len(candidate_tables),schedule_occurrences=0),
                literal_schedule_cells=literal_cells,schedule_shape=shape,
                pending=["Schedule marks, timing applicability, footnotes and all narrative need independent review; no absence or eligibility is inferred.",
                         "No form, sponsor mapping, model, reviewer approval or workflow was created."],
                ignored_table_of_contents_fields=ignored_fields,uninterpreted_paragraphs=paragraph_count)


def _schedule_inventory(tables, observations, sections):
    from collections import Counter, defaultdict
    lookup=defaultdict(set)
    for row in observations:
        for key in (row["id"],row["label"]):
            lookup[(row["kind"],_norm(key))].add(row["id"])
    def unique(kind,value,counts):
        choices=lookup[(kind,_norm(value))]
        return next(iter(choices)) if len(choices)==1 and counts[_norm(value)]==1 else None
    cells=[]; malformed=oversized=parsed=unlinked=nonliteral=0
    for index,t in tables:
        h=t[0]
        if (len(t)<4 or len(h)<2 or any(len(row)!=len(h) for row in t) or
            _norm(t[1][0])!="epoch" or _norm(t[2][0]) not in {"day / window","day/window"}):
            malformed+=1
            continue
        parsed+=1
        limit=len(h)-int(_norm(h[-1])=="section")
        visits=Counter(map(_norm,h[1:limit]))
        rows=Counter(_norm(row[0]) for row in t[3:])
        for j,row in enumerate(t[3:],4):
            for col,mark in enumerate(row[1:limit],2):
                if _norm(mark) in {"","-","–","—"}:
                    continue # no observations of absence from a blank/typographic placeholder
                if max(len(mark),len(row[0]),len(h[col-1]))>256:
                    oversized+=1
                    continue
                aid=unique("activity",row[0],rows)
                eid=unique("visit",h[col-1],visits)
                unlinked+=aid is None or eid is None
                nonliteral+=_norm(mark)!="x"
                cells.append(dict(source_cell=f"document:table:{index}:row:{j}:col:{col}",
                                  section=sections[index-1],activity_label=row[0],visit_label=h[col-1],
                                  activity_id=aid,encounter_id=eid,raw_mark=mark,state="observed_only"))
    return cells,dict(unmerged_additional_tables=max(0,len(tables)-1),bounded_rectangular_tables=parsed,
                      unparsed_table_shapes=malformed,oversized_cells_withheld=oversized,
                      partial_or_unlinked_cells=unlinked,non_literal_x_markers=nonliteral)
