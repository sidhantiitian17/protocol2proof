"""Evidence inside an M11 document; a matching time window alone is not a visit."""
from collections import defaultdict
import re


class ScheduleEvidence:
    def __init__(self, tables, normalize):
        self.normalize = normalize
        self.glossary = defaultdict(lambda: defaultdict(list))
        self.windows = defaultdict(list)
        for ti, rows in enumerate(tables, 1):
            if not rows:
                continue
            headers = [normalize(c) for c in rows[0]]
            for ri, cells in enumerate(rows[1:], 2):
                if headers == ["abbreviation", "definition"] and len(cells) == 2:
                    key, definition = map(normalize, cells)
                    if re.fullmatch(r"[a-z]{2,12}", key) and definition:
                        self.glossary[key][definition].append(f"table:{ti}/row:{ri}/col:2")
                elif headers[:2] == ["usdm encounter id", "visit"] and "window" in headers:
                    ci = headers.index("window")
                    if len(cells) > ci:
                        self.windows[cells[0]].append((normalize(cells[ci]), f"table:{ti}/row:{ri}/col:{ci+1}"))

    def expand(self, text):
        refs = []
        def token(match):
            definitions = self.glossary.get(match[0], {})
            if len(definitions) != 1:
                return match[0]
            definition, locations = next(iter(definitions.items()))
            refs.extend(locations)
            return definition
        return re.sub(r"\b[a-z]{2,12}\b", token, self.normalize(text)), refs

    def corroborate(self, grid_refs, eid):
        """Return physical references on agreement or flag contradictory explicit bands."""
        appendix = self.windows.get(eid, [])
        aw = {window for window, _ in appendix if window}
        gw = {self.normalize(window) for window, _ in grid_refs if window}
        if not aw or not gw:
            return False, []
        if len(aw) != 1 or aw != gw:
            return True, []
        return False, [ref for window, ref in [*grid_refs, *appendix] if window]

    def aligned_candidate(self, grid_refs, heading, visits, visit_key, header_ref):
        values = {self.normalize(w) for w, _ in grid_refs if w}
        if len(values) != 1 or not re.search(r"\bday\s+[+−-]?\d+\b", next(iter(values))):
            return None
        matches = {eid for eid in self.windows if self.corroborate(grid_refs, eid)[1]}
        key = visit_key(heading)
        if len(matches) != 1 or not key:
            return None
        eid = next(iter(matches))
        labels = {label for vid, label in visits if vid == eid}
        if len(labels) != 1:
            return None
        appendix_key = visit_key(next(iter(labels)))
        if not appendix_key or appendix_key[0] != key[0]:
            return None
        return {"candidate_encounter_id": eid, "refs": [header_ref, *self.corroborate(grid_refs, eid)[1]],
                "status": "coordinate_aligned_qualifier_unverified"}
