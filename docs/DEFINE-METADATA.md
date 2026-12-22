# Define-XML metadata graph, not visit/form ground truth

`python -m protocol2proof.define_metadata PATH --sha256 EXPECTED --study-oid STUDY --metadata-oid MD --summary`
reads a single local pinned metadata file. Without `--summary` it emits keyed graph JSON to stdout.
Never give this command subject-level files. The separate attestation workbook and
clinical validation pipelines do not accept this graph as a reviewer decision.

* Scope: ODM 1.2 / Define 1.0, or ODM 1.3 / Define 2.0 or 2.1. Select one study and one metadata
  version explicitly. The projector is **not** an XSD validator or an implementation
  of every element of these specifications.
* Edges are explicit OIDs, never guessed from variable names: dataset→item,
  item→codelist/measurement unit/value list, value-level member→where clause,
  range check→item. A structured origin document can be checked against the explicit
  annotated-CRF leaf IDs; a CRF origin alone doesn't identify a visit or form.
  Legacy origin text is separate, never converted to a structured PDF link.
* A leaf href is inert metadata, not a download instruction. No XSLT, PDF retrieval,
  external dictionaries, entities, custom expressions, clinical rows, or term
  translation. Missing refs and unsupported formal predicates fail the selected
  projection rather than becoming unconditional. Source narrative/binary semantics
  not represented in this schema stay unverified.
* The returned visit/form occurrence list and independent clinical signoff remain
  empty/false. Reference graph counts are not clinical mapping precision or recall.

## Source attribution

Metadata reference: CDISC 360i, [CDISC Pilot Study (LZZT) SDTM Define-XML](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/data/source/LZZT/sdtm/define.xml).
Content based on [CDISC 360i](https://github.com/cdisc-org/360i/tree/24bd98bdcea3db3046436e6a749bbbc92196fe12)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) per the project's
[pinned license statement](https://github.com/cdisc-org/360i/blob/24bd98bdcea3db3046436e6a749bbbc92196fe12/README.md#license).
Protocol2Proof projects explicit source metadata into a smaller keyed graph; no
original XML, PDF, XPT, or patient records are bundled. No endorsement implied.
External metadata SHA-256: `fbb065b8bb72d609e1a12670940e0d2ef11e6757cbbcd56bf9d0ba55ce1fc76b`.
Study OID `CDISCPILOT01`, metadata OID `CDISC.SDTMIG.3.1.2`.

Verified on those exact public bytes (single-file, in-memory run, exit 0): Define
1.0.0; 22 dataset definitions, 539 item definitions, 68 codelists, 14 value lists,
23 document leaves including one explicitly declared aCRF. Zero explicit where
clauses and zero declared measurement-unit definitions in this projection. Those
zeros mean the structures were not declared; they do not mean the study collected
no units or had no conditions. No downstream occurrence or sponsor authorization was inferred.
