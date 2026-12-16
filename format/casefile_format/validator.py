"""The validator: a package goes in, a verdict comes out, and every failure
names the rule it breaks. It needs nothing but the package."""
import json
from dataclasses import dataclass
from importlib import resources

from jsonschema import Draft202012Validator

from . import FORMAT_VERSION
from .hashing import GENESIS, chain_hash, sha256_hex
from .package import MANIFEST, REGISTERS, read, verify_seal

LOCALE = "es-CL"


def _load(folder: str, name: str):
    return json.loads(resources.files(__package__).joinpath(folder, name).read_text("utf-8"))


# The format is Chilean and its messages are Spanish unless the caller asks
# for another language it has a file for.
_FILES = {"es": LOCALE, "en": "en"}
_MESSAGES = {lang: _load("locale", f"{name}.json") for lang, name in _FILES.items()}
_SCHEMAS: dict[str, Draft202012Validator] = {}


def schema(name: str) -> Draft202012Validator:
    if name not in _SCHEMAS:
        _SCHEMAS[name] = Draft202012Validator(_load("schemas", f"{name}.schema.json"))
    return _SCHEMAS[name]


def message(code: str, lang: str = "es", **values) -> str:
    return _MESSAGES.get(lang, _MESSAGES["es"])[code].format(**values)


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str
    file: str = ""


@dataclass
class Verdict:
    findings: list[Finding]
    case_file: str = ""
    lang: str = "es"

    @property
    def ok(self) -> bool:
        return not self.findings

    @property
    def summary(self) -> str:
        if self.ok:
            return message("ok", self.lang, version=FORMAT_VERSION)
        return message("fail", self.lang, version=FORMAT_VERSION, count=len(self.findings))

    def rules(self) -> set[str]:
        return {f.rule for f in self.findings}


def validate(source, *, require_seal: bool = True, lang: str = "es") -> Verdict:
    found: list[Finding] = []
    try:
        files = read(source)
    except Exception:  # not an archive at all
        return Verdict([Finding("E00", message("E00", lang))], lang=lang)

    def add(rule, file="", **values):
        found.append(Finding(rule, message(rule, lang, file=file, **values), file))

    def parse(path, schema_name):
        if path not in files:
            add("E01", path)
            return None
        try:
            value = json.loads(files[path].decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            add("E03", path, detail=str(error))
            return None
        errors = sorted(schema(schema_name).iter_errors(value), key=lambda e: list(e.path))
        for error in errors[:5]:
            where = "/".join(str(p) for p in error.path)
            add("E02", path, detail=f"{where}: {error.message}" if where else error.message)
        return None if errors else value

    # 1. Manifest: every file is the one the holder sealed.
    manifest = parse(MANIFEST, "manifest")
    if manifest:
        listed = manifest["archivos"]
        for path, data in files.items():
            if path == MANIFEST:
                continue
            if path not in listed:
                add("E11", path)
            elif sha256_hex(data) != listed[path]:
                add("E10", path)
        for path in listed:
            if path not in files:
                add("E12", path)
        if "sello" not in manifest:
            if require_seal:
                add("E14", MANIFEST)
        elif not verify_seal(manifest):
            add("E13", MANIFEST)

    # 2. The case file and its index.
    case_file = parse("expediente.json", "expediente")
    index = parse("indice.json", "indice")
    uid = case_file["identificador"] if case_file else ""
    if case_file and index and index["expediente"] != uid:
        add("E27", "indice.json")

    # 3. Documents: metadata, file, hash, history.
    documents = {}
    for path in sorted(files):
        if path.startswith("documentos/") and path.endswith(".json"):
            meta = parse(path, "documento")
            if not meta:
                continue
            doc = meta["identificador"]
            documents[doc] = meta
            if uid and meta["expediente"] != uid:
                add("E26", path, doc=doc)
            data = files.get(meta["archivo"])
            if data is None:
                add("E01", meta["archivo"])
            elif sha256_hex(data) != meta["hash"]:
                add("E25", path, doc=doc)
            last = meta["historial"][-1]
            state = meta["firma"].get("estado", "incorporado")
            if last["hash"] != meta["hash"] or last["estado"] != state:
                add("E28", path, doc=doc)

    # 4. Index: one entry per document, in successive order, hashes match.
    if index:
        seen: dict[str, int] = {}
        for position, entry in enumerate(index["entradas"], start=1):
            n, doc = entry["numero"], entry["documento"]
            if n != position:
                add("E24", "indice.json", n=n, expected=position)
            seen[doc] = seen.get(doc, 0) + 1
            meta = documents.get(doc)
            if meta is None or meta["archivo"] not in files:
                add("E20", "indice.json", n=n, doc=doc)
            elif sha256_hex(files[meta["archivo"]]) != entry["hash"]:
                add("E21", "indice.json", n=n, doc=doc)
        for doc, count in seen.items():
            if count > 1:
                add("E23", "indice.json", doc=doc)
        for doc in documents:
            if doc not in seen:
                add("E22", "indice.json", doc=doc)

    # 5. Registers: each line valid and chained to the one before.
    for path, schema_name in REGISTERS.items():
        if path not in files:
            add("E01", path)
            continue
        previous = GENESIS
        for number, line in enumerate(files[path].decode("utf-8").splitlines(), start=1):
            try:
                entry = json.loads(line)
            except ValueError as error:
                add("E03", path, detail=str(error))
                break
            errors = list(schema(schema_name).iter_errors(entry))
            if errors:
                add("E02", path, detail=f"{number}: {errors[0].message}")
                break
            if (entry["n"] != number or entry["hash_anterior"] != previous
                    or entry["hash"] != chain_hash(entry)):
                add("E30", path, n=number)
                break
            previous = entry["hash"]

    # 6. Signatures: one kind per document, the kind the document requires.
    signatures = {}
    for path in sorted(files):
        if path.startswith("firmas/") and path.endswith(".json"):
            record = parse(path, "firmas")
            if record:
                signatures[record["documento"]] = (path, record)
    for doc, meta in documents.items():
        required = meta["firma"]["requerida"]
        signed = meta["firma"].get("estado") == "firmado"
        path, record = signatures.get(doc, ("", None))
        if signed != bool(record and record["firmas"] and "certificado_final" in record):
            add("E41", path or meta["archivo"], doc=doc)
        if not record:
            continue
        kinds = {s["tipo"] for s in record["firmas"]} | {record["tipo"]}
        if len(kinds) > 1:
            add("E40", path, doc=doc)
        elif kinds != {required}:
            add("E42", path, doc=doc)
        final = record.get("certificado_final")
        if final and final["hash_documento_firmado"] != meta["hash"]:
            add("E43", path, doc=doc)

    return Verdict(found, uid, lang)
