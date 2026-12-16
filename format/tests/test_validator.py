"""The validator accepts the sample and rejects each broken variant, naming
the rule it breaks."""
import importlib.util
import json
from pathlib import Path

import pytest

from casefile_format.hashing import chain, sha256_hex
from casefile_format.package import build, dump_json, dump_jsonl, read
from casefile_format.validator import validate

SAMPLES = Path(__file__).parent.parent / "samples"
spec = importlib.util.spec_from_file_location("build_sample", SAMPLES / "build_sample.py")
sample = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sample)


def rebuilt(files, *, key=True):
    """Seal a changed set of files again, as a holder (or a forger with the
    sample key) would: the manifest is consistent, so only the inner rules fire."""
    return build(files, case_file=sample.CASE, holder=sample.BODY,
                 generated_at="2026-12-02T16:00:00Z",
                 key=sample.sample_key() if key else None)


def edit_json(files, path, change):
    value = json.loads(files[path])
    change(value)
    files[path] = dump_json(value)


def test_the_sample_conforms():
    verdict = validate(sample.package())
    assert verdict.ok, [f.message for f in verdict.findings]
    assert verdict.case_file == sample.CASE


def test_the_sample_is_rebuilt_identically():
    assert sample.package() == sample.package()


def test_the_committed_sample_is_current():
    assert (SAMPLES / "panaderia-microempresa-familiar.zip").read_bytes() == sample.package()


def test_one_altered_byte_is_detected_and_named():
    """Step 11 of the demonstration."""
    files = read(sample.package())
    path = f"documentos/{sample.DOCS[0]}.pdf"
    data = bytearray(files[path])
    data[100] ^= 1
    files[path] = bytes(data)
    import io, zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    verdict = validate(buffer.getvalue())
    assert "E10" in verdict.rules()
    assert any(sample.DOCS[0] in f.message for f in verdict.findings)


def variant(name):
    files = sample.files()
    doc = sample.DOCS[0]
    meta = f"documentos/{doc}.json"
    if name == "missing index":
        del files["indice.json"]
    elif name == "document outside the index":
        edit_json(files, "indice.json", lambda v: v["entradas"].pop())
    elif name == "document twice in the index":
        def twice(v):
            v["entradas"][1]["documento"] = v["entradas"][0]["documento"]
            v["entradas"][1]["hash"] = v["entradas"][0]["hash"]
        edit_json(files, "indice.json", twice)
    elif name == "gap in the order":
        edit_json(files, "indice.json", lambda v: v["entradas"][2].update(numero=5))
    elif name == "index hash of another file":
        edit_json(files, "indice.json", lambda v: v["entradas"][0].update(hash="a" * 64))
    elif name == "metadata hash of another file":
        edit_json(files, meta, lambda v: v.update(hash="b" * 64))
    elif name == "register entry removed":
        lines = files["registros/trazabilidad.jsonl"].splitlines(keepends=True)
        files["registros/trazabilidad.jsonl"] = b"".join(lines[:1] + lines[2:])
    elif name == "register entry altered":
        lines = files["registros/accesos.jsonl"].decode().splitlines()
        entry = json.loads(lines[0])
        entry["finalidad"] = "Otra finalidad"
        files["registros/accesos.jsonl"] = dump_jsonl([entry])
    elif name == "schema: unknown state":
        edit_json(files, "expediente.json", lambda v: v.update(estado="perdido"))
    elif name == "document of another case file":
        edit_json(files, meta, lambda v: v.update(expediente="MUN-99002.01JF3Z07BY79KA1307SR9X4MV3"))
    elif name == "history does not end in the current state":
        edit_json(files, meta, lambda v: v["historial"][0].update(hash="c" * 64))
    return files


@pytest.mark.parametrize("name, rule", [
    ("missing index", "E01"),
    ("document outside the index", "E22"),
    ("document twice in the index", "E23"),
    ("gap in the order", "E24"),
    ("index hash of another file", "E21"),
    ("metadata hash of another file", "E25"),
    ("register entry removed", "E30"),
    ("register entry altered", "E30"),
    ("schema: unknown state", "E02"),
    ("document of another case file", "E26"),
    ("history does not end in the current state", "E28"),
])
def test_broken_variants_are_rejected_with_their_rule(name, rule):
    verdict = validate(rebuilt(variant(name)))
    assert not verdict.ok
    assert rule in verdict.rules(), (name, verdict.rules())


def test_an_unsealed_package_is_rejected_unless_allowed():
    package = rebuilt(sample.files(), key=False)
    assert validate(package).rules() == {"E14"}
    assert validate(package, require_seal=False).ok


def test_a_forged_seal_is_rejected():
    files = read(sample.package())
    manifest = json.loads(files["manifest.json"])
    manifest["generado_en"] = "2027-01-01T00:00:00Z"
    files["manifest.json"] = dump_json(manifest)
    import io, zipfile
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    assert "E13" in validate(buffer.getvalue()).rules()


def signed_files(kinds, required="simple", state="firmado", final_hash=None):
    files = sample.files()
    doc = sample.DOCS[2]
    meta_path = f"documentos/{doc}.json"
    meta = json.loads(files[meta_path])
    meta["firma"] = {"requerida": required, "estado": state}
    meta["historial"].append({"estado": state, "hash": meta["hash"],
                              "en": "2026-12-02T16:00:00Z", "por": sample.OFFICIAL})
    files[meta_path] = dump_json(meta)
    signer = {"identificador": "SIM-0000101", "nombre": "Carla Méndez Inventada"}
    files[f"firmas/{doc}.json"] = dump_json({
        "documento": doc, "tipo": kinds[0],
        "firmas": [{"orden": i, "firmante": signer, "organismo": sample.BODY, "tipo": kind,
                    "proveedor": "prueba", "firmado_en": "2026-12-02T16:00:00Z"}
                   for i, kind in enumerate(kinds, start=1)],
        "certificado_final": {"emitido_en": "2026-12-02T16:00:00Z", "firmantes": len(kinds),
                              "hash_documento_firmado": final_hash or meta["hash"]},
    })
    return files


def test_a_signed_document_with_one_kind_of_signature_conforms():
    verdict = validate(rebuilt(signed_files(["simple", "simple"])))
    assert verdict.ok, [f.message for f in verdict.findings]


def test_a_document_never_mixes_kinds_of_signature():
    """Invariant 6."""
    assert "E40" in validate(rebuilt(signed_files(["simple", "avanzada"]))).rules()


def test_signatures_must_be_of_the_kind_the_document_requires():
    assert "E42" in validate(rebuilt(signed_files(["simple"], required="avanzada"))).rules()


def test_signatures_on_a_document_that_is_not_signed_are_rejected():
    assert "E41" in validate(rebuilt(signed_files(["simple"], state="en_firma"))).rules()


def test_the_final_certificate_must_match_the_signed_file():
    assert "E43" in validate(rebuilt(signed_files(["simple"], final_hash="d" * 64))).rules()


def test_something_that_is_not_a_package_is_refused_not_crashed_on():
    assert validate(b"not a zip").rules() == {"E00"}
