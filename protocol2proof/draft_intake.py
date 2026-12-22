"""Open a protocol file for this session. It stays in memory and is checked before it is listed."""
from hashlib import sha256
import json
import re

from .ingest import load_protocol

MAX_BYTES = 32 * 1024 * 1024
MAX_OPEN = 8
STUDY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{1,39}")
VERSION = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,4}){0,3}")


class IntakeRefused(ValueError):
    """The message is safe to show and says what to fix."""


def _no_constant(name):
    raise ValueError(f"{name} is not valid JSON")


def read_protocol(raw):
    try:
        payload = json.loads(raw, parse_constant=_no_constant)
    except (ValueError, RecursionError) as exc:
        raise IntakeRefused("This is not a valid JSON file.") from exc
    try:
        found = load_protocol(payload)
        study, version = str(found["study_id"]), str(found["version"])
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        reason = f" ({str(exc)[:200]})" if type(exc) is ValueError else ""
        raise IntakeRefused(f"This is not a USDM v4 study with one version{reason}.") from exc
    missing = _dangling(payload)
    if missing:
        raise IntakeRefused(f"The schedule uses IDs that the file does not define: {', '.join(missing[:5])}.")
    if not STUDY.fullmatch(study) or not VERSION.fullmatch(version):
        raise IntakeRefused("The study identifier needs letters, digits and hyphens, and the version needs a number such as 1.0.")
    return payload, study, version


def _dangling(payload):
    """A schedule entry that points nowhere would silently drop a visit from an activity."""
    missing = set()
    for design in payload["study"]["versions"][0].get("studyDesigns", []):
        known = {x["id"] for k in ("activities", "encounters") for x in design.get(k, [])}
        for timeline in design.get("scheduleTimelines", []):
            for inst in timeline.get("instances", []):
                missing |= {i for i in [*inst.get("activityIds", []), inst.get("encounterId")] if i and i not in known}
    return sorted(missing)


def open_protocol(catalog, raw, check):
    """List the protocol only if ``check`` can draft it. The same file again changes nothing."""
    if not catalog._kit:
        raise IntakeRefused("Opening a protocol needs a participant library. Start the server with P2P_LOCAL_KIT.")
    payload, study, version = read_protocol(raw)
    digest = sha256(raw).hexdigest()
    with catalog.upload_lock:
        known = catalog.uploads.get((study, version))
        if known and known[1] == digest:
            return {"study": study, "version": version, "added": False}
        listed = {s["id"]: s["versions"] for s in catalog.list()["studies"]}
        if version in listed.get(study, ()) or study in ("lantern", "lantern-workbook", "orbit"):
            raise IntakeRefused(f"{study} version {version} is already open. Change the version in the file to compare them.")
        if len(catalog.uploads) - len(catalog.whatifs) >= MAX_OPEN:
            raise IntakeRefused(f"{MAX_OPEN} files are already open. Restart the server to clear them.")
        catalog.register(study, version, payload, digest)
        try:
            check(study, version)
        except Exception as exc:
            catalog.unregister(study, version)
            if not isinstance(exc, (ValueError, KeyError, TypeError, AttributeError, IndexError)):
                raise
            raise IntakeRefused("The file opened, but a study draft could not be built from it. Check that activities, "
                                "visits, timings and concepts refer to IDs that exist.") from exc
    return {"study": study, "version": version, "added": True}
