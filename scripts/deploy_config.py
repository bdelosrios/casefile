"""Write what each service needs to run on its own: one environment file and
one setup file per service, with new secrets.

    .venv/bin/python scripts/deploy_config.py OUT_DIR \\
        --manager PUBLIC [INTERNAL] --node PUBLIC [INTERNAL] \\
        --signing PUBLIC [INTERNAL] --second PUBLIC [INTERNAL]

PUBLIC is the address a person's browser uses; INTERNAL is the address the
other services use (the same when omitted). The sample data is the invented
demonstration of demo/demo.json.

Each service gets only its own secrets. OUT_DIR holds private keys: it is not
committed and not copied into an image.
"""
import argparse
import json
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from casefile_connector import generate_key, load_private_key, private_b64, public_b64  # noqa: E402

DEMO = json.loads((ROOT / "demo/demo.json").read_text("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("out", type=Path)
    for name in ("manager", "node", "signing", "second"):
        parser.add_argument(f"--{name}", nargs="+", required=True, metavar="URL")
    parser.add_argument("--http", action="store_true", help="the public addresses are plain HTTP (a local run)")
    parser.add_argument("--tls", metavar="EMAIL", help="for the proxy of compose.public.yaml: the e-mail address "
                        "the certificate authority writes to, or 'internal' for a trial on one machine")
    arguments = parser.parse_args()
    public = {n: getattr(arguments, n)[0].rstrip("/") for n in ("manager", "node", "signing", "second")}
    internal = {n: getattr(arguments, n)[-1].rstrip("/") for n in public}
    out = arguments.out
    out.mkdir(parents=True, exist_ok=True)
    if (out / "node.env").exists():
        sys.exit(f"{out} already holds a configuration; new keys would orphan its data. Remove it first.")

    town, health = DEMO["bodies"]["town"], DEMO["bodies"]["health"]
    keys = {town["code"]: private_b64(generate_key()), health["code"]: private_b64(generate_key())}
    public_keys = {code: public_b64(load_private_key(key)) for code, key in keys.items()}
    password, service_key = DEMO["password"], secrets.token_urlsafe(24)

    def hosts(name):
        return ",".join(sorted({urlparse(public[name]).hostname, urlparse(internal[name]).hostname}))

    def common(name):
        env = {"SERVICE": name, "DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": secrets.token_urlsafe(40),
               "ALLOWED_HOSTS": hosts(name), "SETUP_FILE": f"/config/{name}.setup.json"}
        if arguments.http:
            env["COOKIES_OVER_HTTP"] = "1"
        return env

    environments = {
        "manager": {**common("manager"), "NODE_URL": internal["node"], "SIGNING_URL": internal["signing"],
                    "MANAGER_MEMBER_KEYS": json.dumps({town["code"]: keys[town["code"]]}),
                    "MANAGER_PUBLIC_URL": public["manager"], "NODE_PUBLIC_URL": public["node"],
                    "SECOND_PUBLIC_URL": public["second"], "CSRF_TRUSTED_ORIGINS": public["manager"]},
        "node": {**common("node"), "NODE_PRIVATE_KEY": private_b64(generate_key()),
                 "NODE_PSEUDONYM_KEY": secrets.token_urlsafe(32),
                 "NODE_OPERATOR_TOKEN": secrets.token_urlsafe(24)},
        "signing": {**common("signing"), "SIGNING_MASTER_KEY": secrets.token_urlsafe(32),
                    "SIGNING_OPERATOR_TOKEN": secrets.token_urlsafe(24)},
        "second": {**common("second"), "NODE_URL": internal["node"], "SIGNING_URL": internal["signing"],
                   "SECOND_MEMBER_KEY": keys[health["code"]], "SECOND_BODY_CODE": health["code"],
                   "SECOND_BODY_NAME": health["name"], "SECOND_REPORT_TYPE": "informe_sanitario"},
    }
    legal = ROOT / "demo/legal"
    setups = {
        "node": {"members": [
            {"code": town["code"], "name": town["name"], "system": town["system"],
             "connector_url": internal["manager"], "public_key": public_keys[town["code"]]},
            {"code": health["code"], "name": health["name"], "system": health["system"],
             "connector_url": internal["second"], "public_key": public_keys[health["code"]]}],
            "residents": [{**r, "password": password} for r in DEMO["residents"]]},
        "signing": {"seals": [{"body_code": b["code"], "body_name": b["name"],
                               "member_key": public_keys[b["code"]]} for b in (town, health)]},
        "manager": {"body": town, "password": password, "officials": DEMO["officials"],
                    "service_account": {**DEMO["service_account"], "key": service_key},
                    "connector_enabled": True,
                    "legal_sources": [{"key": s["key"], "title": s["title"], "citation": s["citation"],
                                       "url": s["url"], "text": (legal / s["file"]).read_text("utf-8")}
                                      for s in json.loads((legal / "sources.json").read_text("utf-8"))],
                    "procedures": [{"data": json.loads(p.read_text("utf-8")), "published_by": "carla"}
                                   for p in sorted((ROOT / "demo/procedures").glob("*.json"))]},
        "second": {**DEMO["health_official"], "password": password},
    }
    for name in environments:
        for suffix, text in ((".env", "".join(f"{k}={v}\n" for k, v in environments[name].items())),
                             (".setup.json", json.dumps(setups[name], ensure_ascii=False, indent=2))):
            path = out / f"{name}{suffix}"
            path.write_text(text, encoding="utf-8")
            path.chmod(0o600)
    if arguments.tls:
        # What the proxy needs: the four public names and how to get certificates. No secret.
        names = {"manager": "MANAGER_HOST", "node": "NODE_HOST", "signing": "SIGNING_HOST", "second": "SECOND_HOST"}
        (out / "proxy.env").write_text("".join(
            f"{variable}={urlparse(public[name]).hostname}\n" for name, variable in names.items())
            + f"CADDY_TLS={arguments.tls}\n", encoding="utf-8")
        (out / "sites").mkdir(exist_ok=True)
    print(f"written to {out}: " + ", ".join(sorted(p.name for p in out.iterdir())))


if __name__ == "__main__":
    main()
