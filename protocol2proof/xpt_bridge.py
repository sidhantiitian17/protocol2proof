"""Local opt-in XPORT v5 compatibility for synthetic trial-design Dataset-JSON.

The original ZIP remains the evidence source. A conversion is not conformance
validation, a reviewed export, or a regulatory submission artefact.
"""
from hashlib import sha256
from io import BytesIO
import json
import math
from struct import pack
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED, ZipInfo

from .core_check import validate_members
from .draft_design import DESIGN
from .draft_quality import NUMBERS, PERMISSIBLE

_SHIFT = 1 << 53
_MAX_BYTES = 8 << 20
_PANDAS_ZERO = 16.0**-65
_DATE = b"01JAN70:00:00:00" # fixed transport metadata, not clinical timestamp
_INPUT_META = {"datasetJSONCreationDateTime","datasetJSONVersion","studyOID","metaDataVersionOID",
               "itemGroupOID","records","name","label","columns"}
_VERSION = "protocol2proof-xpt-v5-rehearsal/1"


class ConversionRefused(ValueError):
    """The requested narrow bridge cannot preserve the source data exactly."""


def _require(ok, reason):
    if not ok: raise ConversionRefused(reason)


def _pairs(pairs):
    result={}
    for k,v in pairs:
        _require(k not in result,"Duplicate Dataset-JSON key")
        result[k]=v
    return result


def _ascii(value, limit):
    # No padding/trimming or encoding substitutions. Empty string (never null)
    # is the app's only representable character-missing value.
    _require(isinstance(value,str) and len(value)<=limit and value.strip()==value
             and all(" "<=c<="~" for c in value), "Text does not fit lossless ASCII XPORT")
    return value.encode("ascii")


def _number(value):
    if value is None:
        return b"." + bytes(7) # SAS ordinary numeric missing, not zero
    _require(type(value) is int and -_SHIFT<=value<=_SHIFT,
             "Numeric value is not a safely representable JSON integer")
    if not value:return bytes(8)
    absolute=abs(value)
    exponent=(absolute.bit_length()+3)//4
    fraction=absolute << (56-4*exponent)
    return bytes([((value<0)<<7) | (64+exponent)])+fraction.to_bytes(7,"big")


def _card(field):
    return field.ljust((len(field)+79)//80*80,b" ")


def _header(kind, counts=b"0"*30):
    return b"HEADER RECORD*******"+kind.ljust(8)+b"HEADER RECORD!!!!!!!"+counts+b"  "


def _namestr(i, name, label, width, offset, integer):
    return pack(">HHHH8s40s8sHHH2s8sHHI52s",
                1 if integer else 2,0,width,i,name.ljust(8),label.ljust(40),b" "*8,
                0,0,0,b" "*2,b" "*8,0,0,offset,bytes(52))


def _encode(data, domain):
    _require(isinstance(data,dict) and data.keys()==_INPUT_META|{"rows"} and data["name"]==domain
             and data["datasetJSONVersion"]=="1.1.0", "Unexpected Dataset-JSON header")
    rows=data["rows"]; cols=data["columns"]
    _require(isinstance(rows,list) and 0<len(rows)<=10_000 and type(data["records"]) is int
             and data["records"]==len(rows), "Missing or inconsistent Dataset-JSON rows")
    _require(isinstance(cols,list) and 1<=len(cols)<=32 and all(isinstance(c,dict) for c in cols),
             "Unexpected Dataset-JSON columns")
    allowed=DESIGN["SDTM_"+domain]
    names=[c.get("name") for c in cols]
    _require(all(isinstance(name,str) for name in names)
             and names==[n for n in allowed if n in names] and set(allowed)-PERMISSIBLE<=set(names),
             "Unexpected or missing trial-design variables")
    for k in ("studyOID","metaDataVersionOID","itemGroupOID","datasetJSONCreationDateTime"):
        _require(bool(_ascii(data[k],128)), "Dataset metadata is missing")
    _require(data["itemGroupOID"]=="IG."+domain,"Unexpected item group OID")
    desc=_ascii(data["label"],40)
    pos=0; fields=[]; layout=[]
    for i,(c,name) in enumerate(zip(cols,names),1):
        integer=name in NUMBERS
        keys={"name","itemOID","label","dataType"} | ({"length"} if not integer else set())
        _require(c.keys()==keys and c["itemOID"]==f"IT.{domain}.{name}"
                 and c["dataType"]==("integer" if integer else "string"),
                 "Unsupported variable layout")
        length=8 if integer else c["length"]
        _require(type(length) is int and 1<=length<=200,"Invalid declared XPORT variable length")
        label=_ascii(c["label"],40)
        fields.append(_namestr(i,_ascii(name,8),label,length,pos,integer))
        layout.append((length,integer))
        pos+=length
    _require(pos*len(rows)<=_MAX_BYTES,"XPORT row-byte bound exceeded")
    if any(not isinstance(r,list) or len(r)!=len(cols) or r[0]!=data["studyOID"] or r[1]!=domain for r in rows):
        raise ConversionRefused("Study/domain identities or row widths disagree")
    records=b"".join(
        b"".join(_number(value) if integer else _ascii(value,width).ljust(width)
                 for value,(width,integer) in zip(r,layout))
        for r in rows)
    counts=b"000000"+f"{len(fields):04d}".encode()+b"0"*20
    member = (b"SAS     "+domain.encode().ljust(8)+b"SASDATA "+b"6.06".ljust(8)+b"".ljust(32)+_DATE)
    out=(
        _header(b"LIBRARY")+b"SAS     SAS     SASLIB  "+b"6.06".ljust(8)+b"".ljust(32)+_DATE
        +_DATE.ljust(80)+_header(b"MEMBER",b"000000000000000001600000000140")+_header(b"DSCRPTR")
        +member+_DATE+b" "*16+desc.ljust(40)+b" "*8
        +_header(b"NAMESTR",counts)+_card(b"".join(fields))+_header(b"OBS")+_card(records))
    _readback(out,data,names,layout)
    return out


def _readback(out,data,names,layout):
    # An independent reader is mandatory. In particular, the v5 80-byte end
    # padding has no explicit row count and can be interpreted differently.
    try:
        from pandas import read_sas
        with read_sas(BytesIO(out),format="xport",iterator=True,encoding="ascii") as reader:
            _require(reader.member_info["set_name"]==data["name"] and reader.member_info["label"]==data["label"],
                     "XPORT dataset metadata round-trip failed")
            _require(len(reader.fields)==len(layout),"XPORT column count round-trip failed")
            for field,c,(width,integer) in zip(reader.fields,data["columns"],layout):
                _require(field["field_length"]==width and field["label"]==c["label"].encode("ascii")
                         and field["ntype"]==("numeric" if integer else "char"),
                         "XPORT column metadata round-trip failed")
            recovered=reader.read()
        _require(list(recovered.columns)==names and len(recovered)==len(data["rows"]),"XPORT shape round-trip failed")
        for got,wanted in zip(recovered.itertuples(index=False,name=None),data["rows"]):
            for actual,expected in zip(got,wanted):
                # pandas returns the all-zero SAS number as 16**-65, not 0; no other value may differ.
                same=(math.isnan(actual) if expected is None else actual==expected
                      or (type(expected) is int and expected==0 and actual==_PANDAS_ZERO))
                _require(same,"XPORT value or missingness round-trip failed")
    except ConversionRefused:
        raise
    except (ImportError, KeyError, TypeError, ValueError, OSError, EOFError, OverflowError) as error:
        raise ConversionRefused("Independent pandas XPORT verification failed") from error


def convert_archive(raw_zip: bytes):
    """Return in-memory lowercase XPT files + source/member-bound receipt, or fail closed."""
    _require(type(raw_zip) is bytes and 0<len(raw_zip)<=_MAX_BYTES,"Invalid or oversized Dataset-JSON ZIP")
    output={}; evidence=[]; identity=None; uncompressed=0
    try:
        with ZipFile(BytesIO(raw_zip)) as z:
            validate_members(z.namelist())
            for member in sorted(z.infolist(),key=lambda i:i.filename):
                uncompressed+=member.file_size
                _require(uncompressed<=_MAX_BYTES and not (member.flag_bits&1)
                         and member.compress_type in {ZIP_STORED,ZIP_DEFLATED},
                         "Unsupported or oversized Dataset-JSON ZIP member")
                raw=z.read(member)
                data=json.loads(raw.decode("utf-8"),object_pairs_hook=_pairs,
                                parse_constant=lambda _: _require(False,"Non-finite JSON number"))
                domain=member.filename[:-5].upper()
                xpt=_encode(data,domain)
                current=(data["studyOID"],data["metaDataVersionOID"])
                _require(identity is None or identity==current,"Study/version identity differs across datasets")
                identity=current
                name=domain.lower()+".xpt"
                output[name]=xpt
                evidence.append(dict(source_filename=member.filename,source_sha256=sha256(raw).hexdigest(),
                                     xpt_filename=name,xpt_sha256=sha256(xpt).hexdigest(),rows=data["records"],
                                     dataset_json_metadata={k:v for k,v in data.items() if k!="rows"}))
    except ConversionRefused:
        raise
    except (BadZipFile,UnicodeError,ValueError,NotImplementedError,RuntimeError,RecursionError) as e:
        raise ConversionRefused("Invalid Dataset-JSON archive or record") from e
    return output,dict(schema=_VERSION, source_zip_sha256=sha256(raw_zip).hexdigest(),
                       purpose="synthetic compatibility only; not validation or clinical sign-off",
                       datasets=evidence)


def package(raw_zip: bytes):
    """Deterministic ZIP; receipt stays outside the engine's xpt/ data folder."""
    output,receipt=convert_archive(raw_zip)
    entries={**{"xpt/"+n:data for n,data in output.items()},
             "receipt.json":json.dumps(receipt,sort_keys=True,indent=2).encode()+b"\n"}
    buf=BytesIO()
    with ZipFile(buf,"w",ZIP_STORED) as archive:
        for name,data in sorted(entries.items()):
            archive.writestr(ZipInfo(name,(1980,1,1,0,0,0)),data)
    return buf.getvalue()


def main(argv=None):
    from argparse import ArgumentParser
    from pathlib import Path
    parser=ArgumentParser(description="Local synthetic Dataset-JSON compatibility rehearsal (not validation)")
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--synthetic-fixture",action="store_true",required=True,
                        help="confirm input is synthetic and contains no participant information")
    args=parser.parse_args(argv)
    try:
        with args.source.open("rb") as src:
            result=package(src.read(_MAX_BYTES+1))
        with args.output.open("xb") as dst:
            dst.write(result)
    except (OSError,ConversionRefused) as error:
        parser.exit(2,f"XPT conversion refused: {error}\n")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
