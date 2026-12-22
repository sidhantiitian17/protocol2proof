"""Open a protocol file for this session. It stays in memory and is checked before it is listed."""
from hashlib import sha256
import math
import json
import re

from .draft_document import DocumentRefused, kind_of, read_document
from .ingest import load_protocol

MAX_BYTES = 32 * 1024 * 1024
MAX_OPEN = 8
STUDY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{1,39}")
VERSION = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,4}){0,3}")


class IntakeRefused(ValueError):
    """The message is safe to show and says what to fix."""


def _no_constant(name):
    raise ValueError(f"{name} is not valid JSON")


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated JSON property.")
    return result


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Nonfinite JSON value.")
    return value


def read_protocol(raw):
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise IntakeRefused("Provide a nonempty protocol JSON within the upload size limit.")
    try:
        payload = json.loads(raw, parse_constant=_no_constant, parse_float=_finite, object_pairs_hook=_object)
    except (ValueError, RecursionError) as exc:
        raise IntakeRefused("This is not a valid JSON file.") from exc
    try:
        for key in ("usdmVersion", "schemaVersion"):
            if key in payload and not re.fullmatch(r"4(?:\.0){0,2}", str(payload[key])):
                raise ValueError("Only USDM version 4.0 is supported.")
        versions = payload["study"]["versions"]
        if len(versions) != 1 or len(versions[0]["studyDesigns"]) != 1:
            raise ValueError("Exactly one study version with one study design is required.")
        missing = _dangling(payload)
        found = load_protocol(payload)
        study, version = str(found["study_id"]), str(found["version"])
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        reason = f" ({str(exc)[:200]})" if type(exc) is ValueError else ""
        raise IntakeRefused(f"This is not a USDM v4 study with one version{reason}.") from exc
    if missing:
        raise IntakeRefused(f"The protocol references IDs not defined for the required entity type: {', '.join(missing[:5])}.")
    if not STUDY.fullmatch(study) or not VERSION.fullmatch(version):
        raise IntakeRefused("The study identifier needs letters, digits and hyphens, and the version needs a number such as 1.0.")
    return payload, study, version


def _dangling(payload):
    """A schedule entry that points nowhere would silently drop a visit from an activity."""
    missing = set()
    for design in payload["study"]["versions"][0].get("studyDesigns", []):
        activities = {x["id"] for x in design.get("activities", [])}
        concepts = {x["id"] for x in payload["study"]["versions"][0].get("biomedicalConcepts", [])}
        for activity in design.get("activities", []):
            refs = activity.get("biomedicalConceptIds", [])
            if not isinstance(refs, list) or not all(isinstance(i,str) and i for i in refs):
                raise ValueError("Expected biomedical concept IDs as a list of nonempty strings.")
            missing.update(set(refs) - concepts)
        encounters = {x["id"] for x in design.get("encounters", [])}
        for timeline in design.get("scheduleTimelines", []):
            for inst in timeline.get("instances", []):
                missing.update(i for i in inst.get("activityIds", []) if i and i not in activities)
                encounter = inst.get("encounterId")
                if encounter and encounter not in encounters:
                    missing.add(encounter)
    return sorted(missing)


def open_protocol(catalog, raw, check):
    """List the protocol only if ``check`` can draft it. The same file again changes nothing."""
    if not catalog._kit:
        raise IntakeRefused("Opening a protocol needs a participant library. Start the server with P2P_LOCAL_KIT.")
    report = None
    digest = sha256(raw).hexdigest()
    if kind_of(raw):
        if len(raw) > MAX_BYTES:
            raise IntakeRefused("The protocol file is over the upload size limit.")
        try:
            document, report = read_document(raw)
        except DocumentRefused as exc:
            raise IntakeRefused(str(exc)) from exc
        # From here a document follows the same checks as a supplied JSON file.
        raw = json.dumps(document, ensure_ascii=False).encode()
    payload, study, version = read_protocol(raw)
    extra = {"report": report} if report else {}
    with catalog.upload_lock:
        known = catalog.uploads.get((study, version))
        if known and known[1] == digest:
            return {"study": study, "version": version, "added": False, **extra}
        listed = {s["id"]: s["versions"] for s in catalog.list()["studies"]}
        if version in listed.get(study, ()) or study in ("lantern", "lantern-workbook", "orbit"):
            raise IntakeRefused(f"{study} version {version} is already open. Change the version in the file to compare them.")
        if len(catalog.uploads) >= MAX_OPEN:
            raise IntakeRefused(f"{MAX_OPEN} files are already open. Restart the server to clear them.")
        catalog._unchanged()
        from .service import StudyCatalog
        staged = StudyCatalog(catalog._kit, library_reader=catalog._library_reader, reconciler=catalog._reconcile)
        staged.register(study, version, payload, digest)
        try:
            check(staged, study, version)
        except Exception as exc:
            if not isinstance(exc, (ValueError, KeyError, TypeError, AttributeError, IndexError)):
                raise
            raise IntakeRefused("The file opened, but a study draft could not be built from it. Check that activities, "
                                "visits, timings and concepts refer to IDs that exist.") from exc
        catalog._unchanged()
        catalog.register(study, version, payload, digest)
    return {"study": study, "version": version, "added": True, **extra}
