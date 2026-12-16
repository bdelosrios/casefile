#!/usr/bin/env python
"""Run the whole prototype on one machine.

    .venv/bin/python scripts/demo.py setup    make keys, databases and the invented data
    .venv/bin/python scripts/demo.py run      start the four services
    .venv/bin/python scripts/demo.py reset    delete everything under var/ and set up again

Everything it writes goes under ``var/`` (or $VAR_DIR), which is not committed.
The keys it makes are for a laptop: a host gets its secrets from its own store.
"""
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = os.environ.get("DEMO_HOST", "127.0.0.1")
sys.path.insert(0, str(ROOT / "connector"))
from casefile_connector import generate_key, load_private_key, private_b64, public_b64  # noqa: E402

PYTHON = sys.executable
DEMO = json.loads((ROOT / "demo" / "demo.json").read_text("utf-8"))
SERVICES = {   # name: (folder, port, extra environment)
    "manager": ("manager", 8000, {}),
    "node": ("central", 8001, {"CENTRAL_SERVICE": "node"}),
    "signing": ("central", 8002, {"CENTRAL_SERVICE": "signing"}),
    "second": ("examples/second-system", 8003, {}),
}


def var_dir() -> Path:
    return Path(os.environ.get("VAR_DIR", ROOT / "var"))


def ports() -> dict:
    base = int(os.environ.get("DEMO_PORT_BASE", "8000"))
    return {name: base + (port - 8000) for name, (_, port, _) in SERVICES.items()}


def url(name: str) -> str:
    return f"http://127.0.0.1:{ports()[name]}"


def secrets_file() -> Path:
    return var_dir() / "secrets.json"


def make_secrets() -> dict:
    path = secrets_file()
    if path.exists():
        return json.loads(path.read_text())
    town, health = DEMO["bodies"]["town"]["code"], DEMO["bodies"]["health"]["code"]
    data = {
        "django": secrets.token_urlsafe(40), "node_key": private_b64(generate_key()),
        "pseudonym_key": secrets.token_urlsafe(32), "node_operator": secrets.token_urlsafe(24),
        "signing_master": secrets.token_urlsafe(32), "signing_operator": secrets.token_urlsafe(24),
        "members": {town: private_b64(generate_key()), health: private_b64(generate_key())},
        "service_key": secrets.token_urlsafe(24),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    path.chmod(0o600)
    return data


def environment(name: str) -> dict:
    data = make_secrets()
    town, health = DEMO["bodies"]["town"]["code"], DEMO["bodies"]["health"]["code"]
    # Each service gets its own secrets and nothing else: no shared secret
    # between the node and the systems connected to it (invariant 1).
    own = {
        "manager": {
            "NODE_URL": url("node"), "SIGNING_URL": url("signing"),
            "MANAGER_MEMBER_KEYS": json.dumps({town: data["members"][town]}),
            "MANAGER_PUBLIC_URL": url("manager"), "NODE_PUBLIC_URL": url("node"),
            "SECOND_PUBLIC_URL": url("second")},
        "node": {
            "NODE_PRIVATE_KEY": data["node_key"], "NODE_PSEUDONYM_KEY": data["pseudonym_key"],
            "NODE_OPERATOR_TOKEN": data["node_operator"]},
        "signing": {
            "SIGNING_MASTER_KEY": data["signing_master"],
            "SIGNING_OPERATOR_TOKEN": data["signing_operator"]},
        "second": {
            "NODE_URL": url("node"), "SIGNING_URL": url("signing"),
            "SECOND_MEMBER_KEY": data["members"][health], "SECOND_BODY_CODE": health,
            "SECOND_BODY_NAME": DEMO["bodies"]["health"]["name"],
            "SECOND_REPORT_TYPE": "informe_sanitario"},
    }[name]
    env = {
        **os.environ, "VAR_DIR": str(var_dir()), "DJANGO_DEBUG": os.environ.get("DJANGO_DEBUG", "1"),
        "DJANGO_SECRET_KEY": data["django"][name] if isinstance(data["django"], dict) else data["django"] + name,
        "PYTHONWARNINGS": "ignore", **own,
    }
    env.update(SERVICES[name][2])
    env.pop("DJANGO_SETTINGS_MODULE", None)
    return env


def manage(name: str, *arguments, stdin: dict | None = None):
    folder = ROOT / SERVICES[name][0]
    result = subprocess.run([PYTHON, "manage.py", *arguments], cwd=folder, env=environment(name),
                            input=json.dumps(stdin) if stdin is not None else None,
                            text=True, capture_output=True)
    if result.returncode:
        sys.exit(f"{name}: manage.py {' '.join(arguments)} failed\n{result.stdout}\n{result.stderr}")
    return result.stdout.strip()


def legal_sources() -> list[dict]:
    folder = ROOT / "demo/legal"
    return [{"key": s["key"], "title": s["title"], "citation": s["citation"], "url": s["url"],
             "text": (folder / s["file"]).read_text("utf-8")}
            for s in json.loads((folder / "sources.json").read_text("utf-8"))]


def setup():
    data = make_secrets()
    town, health = DEMO["bodies"]["town"], DEMO["bodies"]["health"]
    password = DEMO["password"]
    for name in SERVICES:
        manage(name, "migrate", "--noinput", "-v", "0")
    public = {code: public_b64(load_private_key(key)) for code, key in data["members"].items()}
    print("node:   ", manage("node", "node_setup", stdin={
        "members": [
            {"code": town["code"], "name": town["name"], "system": town["system"],
             "connector_url": url("manager"), "public_key": public[town["code"]]},
            {"code": health["code"], "name": health["name"], "system": health["system"],
             "connector_url": url("second"), "public_key": public[health["code"]]}],
        "residents": [{**r, "password": password} for r in DEMO["residents"]]}))
    print("signing:", manage("signing", "signing_setup", stdin={"seals": [
        {"body_code": b["code"], "body_name": b["name"], "member_key": public[b["code"]]}
        for b in (town, health)]}))
    print("manager:", manage("manager", "manager_setup", stdin={
        "body": town, "password": password, "officials": DEMO["officials"],
        "service_account": {**DEMO["service_account"], "key": data["service_key"]},
        "connector_enabled": True, "legal_sources": legal_sources(),
        "procedures": [{"data": json.loads(path.read_text("utf-8")), "published_by": "carla"}
                       for path in sorted((ROOT / "demo/procedures").glob("*.json"))]}))
    print("second: ", manage("second", "second_setup", stdin={
        **DEMO["health_official"], "password": password}))


def run():
    processes = []
    for name, (folder, _, _) in SERVICES.items():
        processes.append(subprocess.Popen(
            ([PYTHON, "-m", "uvicorn", "manager.asgi:application", "--host", HOST,
              "--port", str(ports()[name]), "--log-level", "warning"] if name == "manager" else
             [PYTHON, "manage.py", "runserver", "--noreload", f"{HOST}:{ports()[name]}"]),
            cwd=ROOT / folder, env=environment(name)))
        print(f"{name:8} {url(name)}")
    print(f"\nUsuarios de muestra: carla, jorge, olga, admin (gestor); pedro (segundo sistema). "
          f"Contraseña: {DEMO['password']}")
    try:
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            process.send_signal(signal.SIGINT)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "reset":
        shutil.rmtree(var_dir(), ignore_errors=True)
        setup()
    elif command == "setup":
        setup()
    elif command == "run":
        run()
    else:
        sys.exit(__doc__)
