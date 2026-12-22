"""Retrospective no-BC nomination compatibility. No clinical approval or strict exports."""
from collections import Counter
from html import unescape
import json
import math
import re

from .recall_dev import digest

ROLES = {"exposure", "accountability", "dose_modification", "cycle", "dosimetry", "adherence", "conmed"}
PREFIX = "https://nest3.0/usdm-ext/"
STOP = set("and the with for record assessment data review details event both arms trial study participant participants or of in to a an at on date was were is any".split())
GENERIC = STOP | {"result", "collection", "report", "event"}
SPELL = {"haem":"hem","randomis":"randomiz","tumour":"tumor","oestr":"estr","oedema":"edema",
         "trial intervention":"study treatment","trial disposition":"subject disposition",
         "women of childbearing":"wocbp","systemic anticancer":"anticancer"}
EXPANSION = {"sae ":"serious adverse event ","inclusion / exclusion criteria":"eligibility criteria",
             "trial disposition":"subject disposition","trial intervention":"study treatment"}
CITE = re.compile(r"(?:\bon the |\busing the |\()([A-Za-z][\w\s/&-]{2,70}?) (form|forms|log|pages)\b")
OWN = re.compile(r"(?:and |, |^)([\w\s-]{4,60}?) on its own form")
VERBS = {"exposure":r"infusion|administ|inject","accountability":"dispens","dose_modification":"dose modif","cycle":r"\bcycle"}


def load_routes(raw, pin):
    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("duplicate route key")
        return dict(pairs)
    if len(raw) > 65536 or digest(raw) != pin:
        raise ValueError("route size or digest mismatch")
    r = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(r, dict) or set(r) != {"schema","citation","roles","background_sections"}
        or r["schema"] != "diagnostic-routes/1" or not isinstance(r["roles"],dict) or set(r["roles"]) != ROLES
        or not isinstance(r["background_sections"], list) or
        not all(isinstance(s,str) and re.fullmatch(r"\d+(?:\.\d+)*",s) for s in r["background_sections"])
        or not all(isinstance(v,str) and v.strip() == v and v for v in [r["citation"],*r["roles"].values()])):
        raise ValueError("invalid diagnostic routes")
    return r


def tokens(text):
    s = (text or "").lower()
    for old,new in SPELL.items():
        s = s.replace(old,new)
    return [t[:-1] if t.endswith("s") and len(t)>4 and not t.endswith("ss") else t
            for t in re.findall(r"[a-z0-9]+",s) if len(t)>1 and t not in STOP]


def words(text):
    s = " "+(text or "").lower()+" "
    for old,new in EXPANSION.items():
        s = s.replace(old,new)
    return set(tokens(s))-GENERIC


def sources(doc):
    """Read current-version narrative only. Cite the original paragraph even for weak diagnostics."""
    study = doc["study"]
    versions=study["versions"]
    if len(versions)!=1:
        raise ValueError("ambiguous protocol version")
    sections={}
    for item in study.get("documentedBy",[]):
        for v in item.get("versions",[]):
            for c in v.get("contents",[]):
                key=c.get("contentItemId")
                if key and key in sections and sections[key] != c.get("sectionNumber"):
                    raise ValueError("contradictory narrative section")
                if key: sections[key]=c.get("sectionNumber")
    out=[]; seen=set()
    for ix,n in enumerate(versions[0].get("narrativeContentItems",[])):
        nid=n["id"]
        if nid in seen: raise ValueError("duplicate narrative item")
        seen.add(nid)
        text=unescape(re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",n.get("text",""))))
        for si,sentence in enumerate(re.split(r"(?<=[.;])\s",text)):
            s=sentence.strip()
            common=dict(section=sections.get(nid),text=s,item_id=nid,sentence=si,
                        pointer=f"/study/versions/0/narrativeContentItems/{ix}/text")
            for m in CITE.finditer(s):
                out.append(dict(common, phrase=re.split(r"\b(?:on|using) the ",m[1])[-1],kind=m[2],own=False))
            for m in OWN.finditer(s):
                out.append(dict(common, phrase=m[1].split(" and ")[-1],kind="form",own=True))
    return out


class Resolver:
    """Reported historical tiers; CITED and NAME are not qualified clinical evidence."""
    def __init__(self, forms, routes, citations):
        self.forms=forms; self.roles=routes["roles"]; self.sections=routes["background_sections"]; self.citations=citations
        if not forms or not set(self.roles.values())<=set(forms):
            raise ValueError("diagnostic route references unknown form")
        self.names={o:words(f["name"]) for o,f in forms.items()}
        vect={}
        for oid,f in forms.items():
            v=Counter()
            for key,w in (("name",3),("keywords",2),("description",1)):
                for t in tokens(f.get(key)): v[t]+=w
            vect[oid]=v
        df=Counter(t for v in vect.values() for t in v)
        self.idf={t:math.log(1+len(vect)/n) for t,n in df.items()}; self.v=vect
        self.norm={o:math.sqrt(sum((w*self.idf[t])**2 for t,w in v.items())) for o,v in vect.items()}

    def rank(self,query,oid):
        if not self.norm[oid]: return 0.
        return sum(self.v[oid][t]*self.idf[t]**2 for t in query if t in self.v[oid])/self.norm[oid]

    def by_name(self,w):
        active=[o for o,fw in self.names.items() if fw and fw<=w]
        max_size=max((len(self.names[o]) for o in active),default=0)
        return [o for o in active if len(self.names[o])==max_size]

    def resolve(self,a):
        x={}
        for e in a.get("extensionAttributes",[]):
            url=e.get("url","")
            if url.startswith(PREFIX):
                k=url[len(PREFIX):]
                if k in x: raise ValueError("duplicate protocol extension")
                x[k]=e.get("valueString") or ""
        sec=x.get("m11Section","");cat=x.get("category","").lower()
        name=a["name"]; n=name.lower(); base=re.sub(r"\([^)]*\)","",name)
        full=words(name); names=self.by_name(words(base))
        def result(tier,forms,why,alts=(),citation=None):
            return dict(tier=tier,forms=list(forms),why=why,alternatives=list(alts),citation=citation,
                        qualified=False, clinical_signoff=False)
        for c in self.citations:
            cw=words(c["phrase"])
            if not cw:continue
            lib=self.by_name(cw)
            if cw<=full:
                if c["own"] or not lib:
                    if names and not c["own"]:return result("CLASS",names[:1],"non-identical protocol and catalogue names",names[1:]+["NEW"],c)
                    return result("CITED",["NEW:"+a["id"]],"historical own/new form hypothesis",citation=c)
                if len(lib)==1:return result("CITED",lib,"historical protocol name overlap",citation=c)
            elif (sec and c["section"]==sec and "intervention" in cat and len(lib)==1 and
                  self.forms[lib[0]].get("domain")=="EX" and re.search(VERBS["exposure"],n)):
                return result("CITED",lib,"historical same-section exposure mention",citation=c)
        if "intervention" in cat and sum(bool(re.search(k,n)) for k in
                 (VERBS["exposure"],"dispens","dose modif",r"record cycle"))>1:
            names=[]
        if len(names)==1:
            extras=[]
            if self.roles.get("exposure") in names and re.search("adherence|tablet|pen-use",n):
                extras=[self.roles[k] for k in ("adherence","accountability") if k in self.roles]
            return result("NAME",names,"historical containment of form-name words",extras)
        if names:return result("PENDING",[],"several form names match",names)
        if "intervention" in cat:
            if any(sec==k or sec.startswith(k+".") for k in self.sections):
                return result("PENDING",[],"configured background section", [self.roles[k] for k in ("exposure","conmed") if k in self.roles])
            verbs={k:re.search(p,n) for k,p in VERBS.items()}
            if verbs["exposure"] and re.search("nuclear|radio",(x.get("dataSource","")+n).lower()):
                verbs["dosimetry"]=verbs.pop("exposure")
            hits=sorted((m.start(),self.roles[k]) for k,m in verbs.items() if m and k in self.roles)
            if hits:return result("CLASS",[hits[0][1]],"intervention verb proposal",[o for _,o in hits[1:]])
        q=set(tokens(base))
        proposal=[o for o,f in self.forms.items() if f.get("domain")=="PR" and q&set(tokens(f.get("keywords")))]
        if proposal:
            proposal.sort(key=lambda o:(not any(t[:4]==u[:4] for t in q for u in tokens(self.forms[o]["name"])),-self.rank(q,o)))
            return result("CLASS",proposal[:1],"procedure-keyword proposal (not automatic)",proposal[1:])
        return result("PENDING",[],"no decisive candidate",sorted(self.forms,key=lambda o:-self.rank(q,o))[:3])
