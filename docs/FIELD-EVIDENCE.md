# Inspect an eCRF field's source dictionary
Use the local-only study workbench API to inspect one exact form OID and field OID:
`GET /api/field-evidence?study=...&version=...&form_oid=...&field_oid=...`.
For private study inputs, configure the ordinary local participant kit first. The equivalent CLI is
`python -m protocol2proof.crosswalk_prep --kit INPUT --study STUDY --version VERSION --field FORM FIELD`.
These responses may contain private study metadata and should stay local.

The result labels the field annotation, collection note and declared controlled terminology with workbook references and byte digests. It considers source eCRF and target SDTM lists separately, even if their names coincide. The source target-variable annotation selects dictionary rows, not a study mapping. Every target row retains its own WHERE/origin and method text. A value-level WHERE is shown **without asserting its applicability to this study**.

Identical value/code pairs mean exactly that: raw value types, values and decodes match. A literal unit is not interpreted as a vocabulary. Unsupported, uncited or duplicate codes are not comparable. Individual read-only field annotations do not establish an automatically safe acquisition path. Catalogue evidence cannot grant reviewer authority, register a vendor, or replace a released study crosswalk or independent labels.
