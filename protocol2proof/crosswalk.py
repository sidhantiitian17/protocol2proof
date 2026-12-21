"""Offline operator-pinned crosswalk validation. No patient data or authenticated sign-off."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from copy import deepcopy
from urllib.parse import quote

SCHEMA = "protocol2proof.crosswalk.v1"
KINDS = ("form_dictionary", "vendor_registry", "mapping_spec", "standards", "terminology")
SCOPE = ("activity_id","concept_id","encounter_id","concept","source","specimen","unit","test_code","domain","condition")
STATES = ("evidence_checked","documented_no_map","ambiguous","unresolved")


def _bytes(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def synthetic_crosswalk():
    """Entirely authored fixture metadata; no licensed standards content or sponsor sign-off."""
    from . import demo
    from .ingest import load_protocol
    ledger = load_protocol(demo.protocol())
    version = {"cdashig":"SYN-CDASH-1","sdtmig":"SYN-SDTM-1","ct_release":"SYN-CT-1"}
    package = {"schema":SCHEMA,"study_id":ledger["study_id"],"version":ledger["version"],
               "standards":version,"sources":{}}
    records = {k:[] for k in KINDS}
    records["standards"] = [
        {"id":"cdash-field","type":"cdash","variable":"QSORRES","version":version["cdashig"]},
        *[{"id":d,"type":"sdtm","domain":d,"variable":d+"ORRES","version":version["sdtmig"],
           "unit_codelist":"fixture-units"} for d in ("QS","LB")]]
    records["terminology"] = [{"id":"fixture-units","version":version["ct_release"],"terms":["points","u/L"]}]
    for ob in ledger["obligations"]:
        channel = "EDC" if ob["route"]=="EDC" else "vendor"
        scope = {k:ob[k] for k in SCOPE}
        suffix = ob["concept_id"]+"-"+ob["encounter_id"]
        component = {"id":"source-"+suffix,"scope":scope, "status":"released"}
        if channel=="EDC":
            component.update(type="form_item",form_oid="SYN.QS",field_oid="SYN.COMFORT",
                             question="Comfort score?",cdash_ref="cdash-field",cdash_variable="QSORRES")
            records["form_dictionary"].append(component)
        else:
            component.update(type="registered_assay",dta_id="SYN-DTA",vendor_code="SYN-"+suffix)
            records["vendor_registry"].append(component)
        mapping = dict(id="map-"+suffix,study_id=ledger["study_id"],version=ledger["version"],
                       protocol_canonical_sha256=ledger["protocol_canonical_sha256"],
                       obligation_id=ob["id"],obligation_sha256=_digest(_bytes(ob)),decision_id="decision-"+suffix,approver_role="Synthetic standards lead",
                       scope=scope,channel=channel,component_id=component["id"],status="released",
                       disposition="map",standard_ref=ob["domain"],target=ob["domain"]+"."+ob["domain"]+"ORRES",
                       origin="Synthetic form" if channel=="EDC" else "Synthetic transfer",method="Direct fixture mapping")
        if channel=="EDC" and ob["encounter_id"]=="follow":
            mapping.update(disposition="no_map",reason="Fixture collection-only use.",target=None,standard_ref=None)
        records["mapping_spec"].append(mapping)
        if ob["concept_id"]=="g":
            records["mapping_spec"].append(dict(mapping,id="alternate-"+suffix))
    registry = {}
    for kind in KINDS:
        source_id = "fixture-"+kind
        data=_bytes({"kind":kind,"records":records[kind]})
        pin=dict(authority="Synthetic "+kind,revision="fixture-v1",sha256=_digest(data))
        registry[source_id] = dict(pin,kind=kind,data=data,synthetic=True)
        package["sources"][kind] = dict(pin,id=source_id)
    return package, registry


def _registry(package, trusted):
    if package.get("schema")!=SCHEMA or set(package.get("sources",{}))!=set(KINDS):
        raise ValueError("Unsupported crosswalk schema or incomplete source set")
    versions=package.get("standards") or {}
    if set(versions)!={"cdashig","sdtmig","ct_release"} or not all(_text(v) for v in versions.values()):
        raise ValueError("Missing standards pins")
    docs,synthetic = {},False
    for kind in KINDS:
        pin=package["sources"][kind]
        entry=trusted.get(pin.get("id"),{})
        raw=entry.get("data")
        if (entry.get("kind")!=kind or type(entry.get("synthetic")) is not bool or
                not isinstance(raw,bytes) or len(raw)>4*1024*1024 or
                any(not _text(pin.get(k)) or pin[k]!=entry.get(k) for k in ("authority","revision","sha256")) or
                _digest(raw)!=pin["sha256"]):
            raise ValueError("Untrusted or mismatched source: "+kind)
        data=json.loads(raw,object_pairs_hook=_unique_keys)
        recs=data.get("records") if isinstance(data,dict) and data.get("kind")==kind else None
        if not isinstance(recs,list) or len(recs)>10000:
            raise ValueError("Invalid record collection: "+kind)
        index={}
        for r in recs:
            if not isinstance(r,dict) or not _text(r.get("id")) or r["id"] in index:
                raise ValueError("Invalid or duplicate source identity: "+kind)
            from .scope_schema import unsupported_applicability
            if any(unsupported_applicability(k) for k in r):
                raise ValueError("Unsupported applicability on pinned "+kind+" record")
            index[r["id"]]=r
        docs[kind]=index
        synthetic |= entry["synthetic"]
    return docs, synthetic


def _unique_keys(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise ValueError("Duplicate JSON key")
        out[k]=v
    return out


def _text(v):
    return isinstance(v,str) and bool(v.strip())


def _same_scope(scope, ob):
    return isinstance(scope,dict) and set(scope)==set(SCOPE) and all(scope[k]==ob.get(k) for k in SCOPE)


# This version recognizes only a wholly specified value-level test-code equality.
# Unknown record fields could further restrict applicability; never discard them.
_SDTM_RECORD_KEYS = {"id","type","domain","variable","version","unit_codelist","where"}
_WHERE_TEST = re.compile(r' *([A-Z][A-Z0-9]{0,7})TESTCD +(?:EQ|=) +"([A-Za-z0-9_]{1,64})" *')


def _target_scope_supported(record, obligation, component):
    if record.keys() - _SDTM_RECORD_KEYS:
        return False
    if "where" not in record:
        return True  # The legacy fixture explicitly defines an unqualified standard record.
    restriction = record["where"]
    if not isinstance(restriction,str) or len(restriction)>256:
        return False
    clause = _WHERE_TEST.fullmatch(restriction)
    return bool(clause and clause[1]==record.get("domain")==obligation.get("domain")
                and clause[2]==obligation.get("test_code")==component["scope"].get("test_code"))


def _evaluate(ob, channel, pkg, docs, mappings, graph=None):
    refs = []
    def take(kind, rid):
        r=docs[kind].get(rid) if _text(rid) else None
        if r:
            pin=pkg["sources"][kind]
            refs.append("crosswalk:"+pin["sha256"]+"#"+quote(rid,safe=""))
        return r or {}
    result={"obligation_id":ob["id"], "channel":channel,"component_id":None,"mapping_id":None,
            "source_evidence":list(ob.get("evidence") or []), "decision_id":None,
            "state":"unresolved","reason":"Missing a released, in-scope mapping","evidence":refs,"sme_accepted":False}
    if channel not in ("EDC","vendor") or not mappings or not isinstance(ob.get("evidence"),list) or not ob["evidence"] or not all(_text(e) for e in ob["evidence"]):
        return result,{}
    if len(mappings)!=1:
        for m in mappings:
            take("mapping_spec",m["id"])
        result.update(state="ambiguous",reason="Multiple mapping decisions in the same scope")
        return result,{}
    m=take("mapping_spec",mappings[0]["id"])
    if graph is not None:
        occurrence=graph.get("occurrences",{}).get(ob["id"],{})
        if (not occurrence or occurrence.get("unresolved_scope") or
                (occurrence.get("conditions") and "condition_id" not in occurrence.get("facts",{}))):
            result["reason"]="Unresolved protocol occurrence qualifier"
            return result,{}
        epoch=occurrence.get("facts",{}).get("epoch_id")
        predicate=m.get("usage",{}).get("occurrence_scope",{}) if isinstance(m.get("usage"),dict) else {}
        if epoch and not (isinstance(predicate,dict) and isinstance(predicate.get("equals"),dict)
                          and predicate["equals"].get("epoch_id")==epoch["id"]):
            result["reason"]="Explicit protocol epoch is not named by the usage source"
            return result,{}
    if m.get("obligation_sha256")!=_digest(_bytes(ob)):
        result["reason"]="Mapping references another normalized obligation revision"
        return result,{}
    if m.get("status")!="released" or not _text(m.get("decision_id")) or not _text(m.get("approver_role")):
        return result,{}
    ck="form_dictionary" if channel=="EDC" else "vendor_registry"
    c=take(ck,m.get("component_id"))
    # A normalized registration must not assert a conflicting scope elsewhere.
    if any(record[k]!=ob.get(k) for record in (m,c) for k in SCOPE if k in record):
        result["reason"]="Component or mapping qualifiers contradict the scoped source"
        return result,{}
    if c.get("status")!="released" or not _same_scope(c.get("scope"),ob):
        return result,{}
    pins=pkg["standards"]
    if channel=="EDC":
        cd=take("standards",c.get("cdash_ref"))
        if not (c.get("type")=="form_item" and all(_text(c.get(k)) for k in ("form_oid","field_oid","question","cdash_variable"))
                and cd.get("type")=="cdash" and cd.get("version")==pins["cdashig"] and cd.get("variable")==c["cdash_variable"]):
            return result,{}
    elif not (c.get("type")=="registered_assay" and _text(c.get("dta_id")) and _text(c.get("vendor_code"))):
        return result,{}
    result.update(component_id=c["id"],mapping_id=m["id"],decision_id=m["decision_id"],approver_role=m["approver_role"])
    usage_fields=None
    if "usage" in m:
        from .sponsor_usage import valid_usage
        if not valid_usage(m["usage"],ob,graph):
            result["reason"]="Unsupported or mismatched sponsor occurrence usage"
            return result,{}
        keys=("form_oid","field_oid","cdash_variable") if channel=="EDC" else ("dta_id","vendor_code")
        usage_fields={**deepcopy(m["usage"]),**{k:c[k] for k in keys}}
        if "occurrence_scope" in m["usage"]:
            facts=graph["occurrences"][ob["id"]]["facts"]
            usage_fields["occurrence_evidence"]={axis:deepcopy(facts[axis]["pointers"])
                for axis in m["usage"]["occurrence_scope"]["equals"]}
    if m.get("disposition")=="no_map" and _text(m.get("reason")) and m.get("target") is None and m.get("standard_ref") is None:
        result.update(state="documented_no_map",reason=m["reason"],target=None)
        if channel=="EDC" and usage_fields:
            result["usage_fields"]=usage_fields
        return result,{}
    sd=take("standards",m.get("standard_ref"))
    ct=take("terminology",sd.get("unit_codelist"))
    if not (m.get("disposition")=="map" and sd.get("type")=="sdtm" and sd.get("version")==pins["sdtmig"]
            and sd.get("domain")==ob.get("domain") and _text(sd.get("variable"))
            and m.get("target")==str(sd.get("domain"))+"."+sd["variable"]
            and all(_text(m.get(k)) for k in ("origin","method")) and ct.get("version")==pins["ct_release"]
            and isinstance(ct.get("terms"),list) and _text(ob.get("unit")) and ob["unit"] in ct["terms"]):
        result["reason"]="Target, origin, method, standards release or unit terminology is unsupported"
        return result,{}
    if not _target_scope_supported(sd, ob, c):
        result["reason"]="SDTM target predicate or extra restriction is unsupported for this obligation"
        return result,{}
    if usage_fields:
        result["usage_fields"]=dict(usage_fields,origin=m["origin"],method=m["method"],where=sd.get("where"))
        if "oak_metadata" in m:
            result["usage_fields"]["oak_metadata"] = deepcopy(m["oak_metadata"])
        if channel == "vendor":
            result["usage_fields"]["lab_metadata"] = {key:c["scope"].get(key) for key in ("test_code","specimen","unit")}
    common=dict(m["scope"],crosswalk_obligation_id=ob["id"],evidence=list(refs),route=ob["route"])
    family="collection" if channel=="EDC" else "vendor_tests"
    fields=("form_oid","field_oid","question","cdash_variable") if channel=="EDC" else ("vendor_code","dta_id")
    acquisition=dict(common,id=c["id"],**{f:c[f] for f in fields})
    mapping=dict(common,id=m["id"],approved=True,origin=m["origin"],method=m["method"],variable=sd["variable"])
    if "where" in sd:
        mapping["where"]=result["target_where"]=sd["where"]
    result.update(state="evidence_checked",reason="Two sourced links match pinned scope and metadata",target=m["target"])
    return result,{family:acquisition,"sdtm":mapping}


def _evaluate_set(ob, channels, pkg, docs, mappings, graph):
    """Parallel links must be explicitly enumerated, not merely co-located.

    A missing/stale member invalidates the entire set. Do not release any of
    these additive rows into the legacy single-target generation contract.
    """
    from .sponsor_usage import declared_members
    members=declared_members(mappings)
    if members and mappings[0]["link_set"].get("mode")=="mixed_channels" and set(channels)!={"vendor","EDC"}:
        members=None
    if members:
        result=[]; identities=set(); contexts=defaultdict(set)
        for m in mappings:
            channel=m["channel"]
            row,_=_evaluate(ob,channel,pkg,docs,[m],graph)
            u=row.get("usage_fields") or {}
            natural=u.get("field_oid" if channel=="EDC" else "vendor_code")
            key=(u.get("form_oid",u.get("dta_id")),natural,row.get("target"))
            expected=dict(mapping_id=m["id"],component_id=row.get("component_id"),
                          acquisition_id=natural,target=row.get("target"))
            if (not natural or row.get("state") not in {"evidence_checked","documented_no_map"}
                    or members[m["id"]]!=expected or (channel,key) in identities):
                break
            identities.add((channel,key))
            contexts[channel].add((key[0],_digest(_bytes(m["usage"]))))
            result.append(dict(row,link_set_id=m["link_set"]["id"],
                               link_set_members=sorted(members)))
        else:
            if set(contexts)==set(channels) and all(len(v)==1 for v in contexts.values()):
                return result
    return [dict(_evaluate(ob,channel,pkg,docs,[],graph)[0],state="ambiguous",
              reason="Incomplete, contradictory or unsupported declared field set",
              evidence=["crosswalk:"+pkg["sources"]["mapping_spec"]["sha256"]+"#"+quote(m["id"],safe="") for m in mappings])
            for channel in channels]


def evaluate_crosswalk(ledger, package, trusted_sources, *, occurrence_graph=None):
    """Validate a normalized ledger against separately operator-pinned authority records."""
    if occurrence_graph is None and ledger.get("requires_occurrence_graph"):
        raise ValueError("A source-derived occurrence graph is required for qualified records")
    if occurrence_graph is not None and (not isinstance(occurrence_graph,dict)
            or occurrence_graph.get("source_sha256")!=ledger.get("protocol_canonical_sha256")
            or any(occurrence_graph.get(k)!=ledger.get(k) for k in ("study_id","version"))):
        raise ValueError("Occurrence graph and protocol source identity disagree")
    docs,synthetic=_registry(package,trusted_sources)
    if any(not _text(package.get(k)) or package[k]!=ledger.get(k) for k in ("study_id","version")):
        raise ValueError("Crosswalk study or version mismatch")
    library={"collection":[],"vendor_tests":[],"sdtm":[]}
    rows=[]
    grouped=defaultdict(list)
    for m in docs["mapping_spec"].values():
        if m.get("study_id")==ledger["study_id"] and m.get("version")==ledger["version"] and isinstance(m.get("scope"),dict):
            grouped[m.get("obligation_id"),m.get("channel"),_digest(_bytes(m["scope"]))].append(m)
    for ob in ledger.get("obligations",[]):
        channels={"edc":["EDC"],"vendor":["vendor"],"both":["EDC","vendor"]}.get(str(ob.get("route")).casefold(),["unknown"])
        scope={k:ob.get(k) for k in SCOPE}
        by_channel={c:grouped.get((ob["id"],c,_digest(_bytes(scope))),[]) for c in channels}
        all_mappings=[m for values in by_channel.values() for m in values]
        mixed=any(isinstance(m.get("link_set"),dict) and m["link_set"].get("mode")=="mixed_channels" for m in all_mappings)
        groups=[(channels,all_mappings)] if mixed else [([c],ms) for c,ms in by_channel.items()]
        for group,mappings in groups:
            if mappings and any(not _text(ledger.get("protocol_canonical_sha256")) or
                                m.get("protocol_canonical_sha256")!=ledger["protocol_canonical_sha256"] for m in mappings):
                for channel in group:
                    failed,_=_evaluate(ob,channel,package,docs,[])
                    failed["reason"]="Missing or stale canonical protocol pin on mapping source"
                    rows.append(failed)
                continue
            if any("link_set" in m for m in mappings):
                rows.extend(_evaluate_set(ob,group,package,docs,mappings,occurrence_graph))
                continue
            rr,records=_evaluate(ob,group[0],package,docs,mappings,occurrence_graph)
            rows.append(rr)
            for family,value in records.items():
                library[family].append(value)
    counts=Counter(r["state"] for r in rows)
    return {"schema_version":SCHEMA,"study_id":ledger["study_id"],"version":ledger["version"],
            "standards":deepcopy(package["standards"]),"source_manifest":deepcopy(package["sources"]),
            "synthetic":synthetic,"counts":{k:counts[k] for k in STATES},"rows":rows,"library":library}
