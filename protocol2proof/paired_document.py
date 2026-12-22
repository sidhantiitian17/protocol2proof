"""Recognize a registered private Word companion; never provision or approve mappings."""
from collections import Counter
import json
from zipfile import ZipFile

from .ingest import load_protocol
from .recall_dev import canonical, digest
from .reconcile import _entries, _norm, _open, _tables, compare_docx
from .service import _MAX_MEMBER, _PREFIX, _SOURCE


def _read(archive, name, counts):
    if counts[name]!=1:
        raise ValueError("registered source path is ambiguous or absent")
    info=archive.getinfo(name)
    if info.flag_bits&1 or info.file_size>_MAX_MEMBER:
        raise ValueError("unsupported registered source")
    with archive.open(info) as stream:
        raw=stream.read(_MAX_MEMBER+1)
    if len(raw)>_MAX_MEMBER:
        raise ValueError("registered source size exceeded")
    return raw


def _unique(pairs):
    result=dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("duplicate structured source field")
    return result


def preview_pair(catalog, raw, *, study=None, version=None):
    """Return a receipt only for exact bytes in one authorized registered pair."""
    if (study is None)!=(version is None) or not isinstance(raw,bytes) or len(raw)>_MAX_MEMBER:
        raise ValueError("invalid companion preview input")
    if catalog._kit is None:
        return None
    catalog._unchanged()
    registration=dict(catalog._members)
    pin=digest(raw)
    found=[]
    with ZipFile(catalog._kit) as archive:
        counts=Counter(archive.namelist())
        for scope,(usdm,docx) in registration.items():
            if not usdm or not docx:
                continue
            match=_SOURCE.fullmatch(usdm.removeprefix(_PREFIX)) if usdm.startswith(_PREFIX) else None
            if not match or match.groups()[:2]!=scope or docx!=(
                f"{_PREFIX}{scope[0]}_Protocol_V{scope[1]}{match[3] or ''}_ICH-M11.docx"
            ) or counts[usdm]!=1 or counts[docx]!=1:
                raise ValueError("invalid catalogued companion binding")
            if archive.getinfo(docx).file_size!=len(raw):
                continue
            candidate=_read(archive,docx,counts)
            if digest(candidate)==pin and candidate==raw:
                found.append((scope,usdm))
        if not found:
            catalog._unchanged()
            return None
        if len(found)!=1 or (study is not None and found[0][0]!=(study,version)):
            raise ValueError("companion does not uniquely bind the selected study version")
        selected,usdm=found[0]
        source=_read(archive,usdm,counts)
    ledger=load_protocol(json.loads(source,object_pairs_hook=_unique))
    if (ledger["study_id"],ledger["version"])!=selected:
        raise ValueError("registered structured identity disagrees")
    # The reconciler exits on the first missing cover field. Check both
    # independently so an absent study field cannot mask a conflicting version.
    cover,_=_open(raw)
    _,_,identity=_entries(_tables(cover))
    cover_verified=True
    for label,expected in zip(("sponsor protocol identifier","version number"),selected):
        declared={v for v in identity.get(label,()) if v}
        if declared and declared!={_norm(expected)}:
            raise ValueError("Word cover conflicts with registered study identity")
        cover_verified=cover_verified and bool(declared)
    reconciliation=compare_docx(raw,ledger)
    catalog._unchanged()
    if catalog._members.get(selected)!=registration[selected]:
        raise ValueError("catalogued study changed")
    result=dict(schema="paired-document-receipt/1",provenance="registered_kit_companion_with_USDM",
                study=selected[0],version=selected[1],protocol_sha256=digest(source),companion_sha256=pin,
                reconciliation_sha256=digest(canonical(reconciliation)),
                reconciliation=dict(scope=reconciliation["scope"],readiness=reconciliation["readiness"],
                    counts=reconciliation["counts"],issues_by_code=dict(Counter(i["code"] for i in reconciliation["issues"]))),
                cover_identity_verified=cover_verified,
                identity_scope="registered_bytes_with_matching_cover" if cover_verified else "registered_bytes_only",
                standalone_word_reconstruction=False,clinical_approval=False,review_state_changed=False)
    return {**result,"receipt_sha256":digest(canonical(result))}


def confirm_pair(catalog, raw, *, study, version, receipt_sha256):
    """Recheck pinned identity; the caller owns authenticated session attestation."""
    if not study or not version:
        raise ValueError("explicit study and version required")
    current=preview_pair(catalog,raw,study=study,version=version)
    if current is None or current["receipt_sha256"]!=receipt_sha256:
        raise ValueError("companion receipt changed")
    return {**current,"confirmed":True,"scope":current["identity_scope"]}
