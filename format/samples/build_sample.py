"""Build the sample package: an invented home bakery asking an invented
municipality for a family microenterprise licence.

Every person, body, code and number here is invented. Run:

    .venv/bin/python format/samples/build_sample.py

The output is the same bytes on every run.
"""
import hashlib
import io
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from casefile_format import FORMAT_VERSION
from casefile_format.hashing import chain, sha256_hex
from casefile_format.package import build, dump_json, dump_jsonl

HERE = Path(__file__).parent
OUTPUT = HERE / "panaderia-microempresa-familiar.zip"

BODY = {"codigo": "MUN-99001", "nombre": "Municipalidad de Valle Ejemplo (inventada)"}
CASE = "MUN-99001.01JF3Z07BY79KA1307SR9X4MV3"
DOCS = [
    "MUN-99001.01JF3Z0A5K2M4P6R8T0V2X4Z6B",
    "MUN-99001.01JF3Z0C7N9Q1S3V5X7Z9B1D3F",
    "MUN-99001.01JF3Z0E9R1T3W5Y7A9C1E3G5J",
]
OWNER = {"identificador": "SIM-0000001", "nombre": "Rosa Fuentes Inventada"}
OFFICIAL = {"tipo": "funcionario", "identificador": "SIM-0000101",
            "nombre": "Carla Méndez Inventada", "organismo": BODY["codigo"]}
APPLICANT = {"tipo": "interesado", **OWNER}
CONCERN = {"nadie_en_particular": False, "personas": [{**OWNER, "relacion": "para"}]}


def sample_key() -> Ed25519PrivateKey:
    """A key derived from a public phrase: it protects nothing and says so."""
    seed = hashlib.sha256(b"sample key of the invented municipality").digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


# Fonts are embedded, so the text reads the same in every viewer (the State's
# guide prefers PDF/A, which requires it). Vera ships with reportlab.
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("Vera-Bold", "VeraBd.ttf"))


def pdf(title: str, lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=LETTER, invariant=1)
    page.setTitle(title)
    page.setFont("Vera-Bold", 14)
    page.drawString(72, 720, title)
    page.setFont("Vera", 10)
    page.drawString(72, 700, "DOCUMENTO DE MUESTRA. Personas, organismos y datos inventados.")
    y = 670
    for line in lines:
        page.drawString(72, y, line)
        y -= 16
    page.save()
    return buffer.getvalue()


def files() -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    specs = [
        ("formulario_inscripcion", "Formulario de inscripción y declaración jurada de microempresa familiar",
         "presentado", "ninguna", APPLICANT, "2026-12-01T13:05:00Z",
         ["Actividad: elaboración y venta de pan en la casa habitación.",
          "Declaro bajo juramento que la actividad se ejerce en mi casa habitación,",
          "que soy legítima ocupante de la vivienda y que no trabajan en ella",
          "más de cinco personas extrañas a la familia."]),
        ("comprobante_pago", "Comprobante de pago de la patente",
         "presentado", "ninguna", APPLICANT, "2026-12-01T13:20:00Z",
         ["Valor pagado: 1 UTM.", "Período: doce meses."]),
        ("informe_interno", "Informe de la unidad de rentas",
         "creado", "simple", OFFICIAL, "2026-12-02T15:40:00Z",
         ["Se revisó el formulario y la declaración jurada.",
          "La actividad está afecta al reglamento sanitario de los alimentos.",
          "Se solicita informe a la autoridad sanitaria."]),
    ]
    index, trace = [], [
        {"accion": "crear", "actor": OFFICIAL, "en": "2026-12-01T13:00:00Z"},
    ]
    for number, (uid, spec) in enumerate(zip(DOCS, specs), start=1):
        kind, title, origin, required, actor, when, lines = spec
        data = pdf(title, lines)
        path = f"documentos/{uid}.pdf"
        digest = sha256_hex(data)
        signature = {"requerida": required}
        state = "incorporado"
        if required != "ninguna":
            signature["estado"] = state = "borrador"
        out[path] = data
        out[f"documentos/{uid}.json"] = dump_json({
            "identificador": uid, "expediente": CASE, "tipo": kind, "titulo": title,
            "emisor": BODY, "fecha_emision": when, "formato": "application/pdf",
            "archivo": path, "hash": digest, "origen": origin, "firma": signature,
            "historial": [{"estado": state, "hash": digest, "en": when, "por": actor}],
            "concierne_a": CONCERN, "reservado": False,
        })
        index.append({"numero": number, "tipo": "documento", "documento": uid,
                      "hash": digest, "incorporado_en": when, "incorporado_por": OFFICIAL})
        trace.append({"accion": "incorporar", "documento": uid, "actor": OFFICIAL, "en": when})

    out["expediente.json"] = dump_json({
        "formato": FORMAT_VERSION, "identificador": CASE, "iuie": "2026-000123",
        "organismo_titular": BODY, "unidad": "Rentas y patentes",
        "procedimiento": {"codigo": "MUESTRA-MEF-001",
                          "nombre": "Patente de microempresa familiar", "version": "1"},
        "materia": "Patente de microempresa familiar para panadería en casa habitación",
        "estado": "en_tramite", "creado_en": "2026-12-01T13:00:00Z",
        "concierne_a": CONCERN, "nivel_acceso": "publico",
        "metadatos": {"datos_de_muestra": True},
    })
    out["indice.json"] = dump_json({"expediente": CASE, "entradas": index})
    out["registros/trazabilidad.jsonl"] = dump_jsonl(chain(trace))
    out["registros/accesos.jsonl"] = dump_jsonl(chain([
        {"documento": DOCS[0], "actor": OFFICIAL, "finalidad": "Revisión de la solicitud",
         "via": "pantalla", "en": "2026-12-02T15:30:00Z", "resultado": "permitido"},
    ]))
    out["registros/actos.jsonl"] = dump_jsonl([])
    return out


def package() -> bytes:
    return build(files(), case_file=CASE, holder=BODY,
                 generated_at="2026-12-02T16:00:00Z", key=sample_key())


if __name__ == "__main__":
    OUTPUT.write_bytes(package())
    print(f"{OUTPUT.name}: {len(OUTPUT.read_bytes())} bytes, sha256 {sha256_hex(OUTPUT.read_bytes())[:16]}…")
