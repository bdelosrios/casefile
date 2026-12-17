# Open case-file manager and exchange node (prototype)

*Leer en español: [README.es.md](README.es.md).*

A working prototype of two pieces for Chile's public bodies, starting with
municipalities:

- an **exchange node**, through which two public bodies exchange electronic
  case files whatever software each one uses; and
- an **open case-file manager** with electronic signature, which any
  municipality can run, and which is the first system connected to the node.

It implements what Chile's Law 21.180 on the digital transformation of the
State and its regulation (Decreto Supremo 10 of 2023) require of a case file:
a unique identifier, an index, a record of every action and every access, and
documents that keep their signatures and their identity when they move from
one body to another.

**Everything in the demonstration is invented**: the bodies, the people, the
identifiers and the case files. The legal texts are real extracts, cited with
their source.

> **This is a prototype.** It shows that the pieces work together; it has not
> had a security review and must not hold real case files or real personal
> data. The table [What runs, what is simulated, what is not there](#what-runs-what-is-simulated-what-is-not-there)
> says exactly how far it goes.

## Try it online

A demonstration runs at these addresses. Its data is invented and can be
erased at any time; do not type real data into it.

| Address | What it is |
|---|---|
| https://casefile.dpi-a.com | The manager, with the guided tour |
| https://casefile-node.dpi-a.com | The node: the person's desk and the package validator |
| https://casefile-b.dpi-a.com | The second system, another body with other software |

Sign in to the manager as `carla` with the password `muestra-2026-demo` and
follow the tour. The other sample users are listed under [Run it](#run-it).

## How the pieces fit

```mermaid
flowchart LR
    person([Person]) --> node
    subgraph central [Central services]
        node[Exchange node<br>index, permits, access log]
        signing[Signing service<br>simple signature, one seal per body]
    end
    subgraph bodyA [Body A]
        manager[Open case-file manager]
    end
    subgraph bodyB [Body B]
        second[Another system<br>different software]
    end
    manager <-- connector --> node
    second <-- connector --> node
    manager --> signing
    second --> signing
    assistant([AI assistant]) -. MCP .-> manager
```

Each body keeps its own documents. The node holds the index of case files and
documents, issues the permits with which one body reads from another, and
records every access. A system joins by implementing the connector's four
operations; the manager has no private path to the node.

## What you can do with it

A guided tour inside the manager walks through these ten steps.

1. Sign in as an official of an invented municipality.
2. Create a case file for a person. It gets an identifier that is unique
   across the State and is registered in the node's index.
3. See what the procedure requires and what is missing, each requirement with
   the passage of the decree it comes from.
4. Put a document to signature, place the signers' marks on the page, and
   sign. Once in signature a document cannot change.
5. Ask another body for a document through the node. That body runs
   **different software** (`examples/second-system`), reads the case file with
   a permit issued by the node, and answers with a signed report.
6. Read the registers: every action and every access, chained by hash and
   anchored at the node. Every read is recorded before the content is
   returned, including refused reads and reads by machines.
7. Open the node as the person the case file concerns: every case file and
   document made for them or by them, in whichever body, and who asked to see
   them.
8. Export the case file as a package in an open format. Anyone can validate
   it; one altered byte is found and named.
9. Connect an AI assistant through the Model Context Protocol (MCP). It reads
   the legal text, proposes a procedure, and sees what a case file lacks. Each
   requirement it proposes must quote the law word for word: the check is
   code, and what is not found is discarded. Only a person publishes.
10. Sign in as the body's administrator: manages users, units and the AI
    connector, and cannot open a case file.

## Run it

Requirements: Python 3.12 and Node.js 22 or later. Everything is installed
inside this folder; nothing is installed globally.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/pip install -e format -e connector -e signer
(cd web && npm ci && npm run build)

.venv/bin/python scripts/demo.py reset   # creates var/ with databases, keys and sample data
.venv/bin/python scripts/demo.py run     # starts the four services
```

| Address | What it is |
|---|---|
| http://127.0.0.1:8000 | The manager, with the guided tour |
| http://127.0.0.1:8001 | The node: the person's desk and the package validator |
| http://127.0.0.1:8002 | The signing service (no screens) |
| http://127.0.0.1:8003 | The second system, another body with other software |

Sample users of the manager: `carla`, `jorge` (licences unit), `olga`
(another unit), `admin` (administrator). Second system: `pedro`. Person at the
node: `SIM-0000001`. Password of all of them: `muestra-2026-demo`.

### With Docker

```sh
docker compose up --build          # the whole demonstration in one container, on SQLite
```

The same addresses as above. For the shape of a deployment, four containers
each with its own database in PostgreSQL and its own secrets:

```sh
.venv/bin/python scripts/deploy_config.py var/deploy --http \
  --manager http://127.0.0.1:8000 http://manager:8080 \
  --node    http://127.0.0.1:8001 http://node:8080 \
  --signing http://127.0.0.1:8002 http://signing:8080 \
  --second  http://127.0.0.1:8003 http://second:8080
docker compose -f compose.services.yaml up --build
```

`deploy_config.py` writes one environment file and one setup file per service
into `var/deploy`, which holds private keys and is not committed. On a hosted
service the same image runs four times with `SERVICE` set to `manager`,
`node`, `signing` or `second`, and those files become its variables.

To connect an assistant: sign in as `carla`, open *Asistente*, create a
connection code, and use the command shown there.

### On a server

[deploy/PUBLISH.md](deploy/PUBLISH.md) has the steps to put the four services
on one machine with public names and HTTPS: the machine, the DNS names,
Docker, the configuration written once on the server, and what to check
afterwards.

## Tests

```sh
.venv/bin/pip install -r requirements-dev.txt
./run_tests.sh             # format, connector, node, signing service, manager, and the demonstration over HTTP
./run_tests.sh --browser   # the same plus the screens in a real browser (downloads a browser into web/node_modules)

# on PostgreSQL (the one of compose.services.yaml listens on this machine's port 55432)
TEST_DATABASE_URL=postgres://postgres:local-only@127.0.0.1:55432/postgres ./run_tests.sh --fast
# the browser tests against services that already run, with fresh data
(cd web && E2E_PORT_BASE=8000 PLAYWRIGHT_BROWSERS_PATH=0 npx playwright test)
```

## What runs, what is simulated, what is not there

| | |
|---|---|
| **Runs** | The format and its validator (library, command line, and at the node). The node: index, permits, requests between bodies, tickets, a chained record of every request, anchors of each holder's registers, the person's view by pseudonym. The connector library. The signing service with its own certification authority and one seal per body. The manager: case files, index, documents with three states and a final certificate, the three registers, signature with mark placement, export and import, roles, procedures with verified citations and the administrator's form to write and edit them, the requirements checklist, the MCP connector. A second system with other software. |
| **Simulated** | The sign-in of officials and of the person (in production, ClaveÚnica). The certification authority of the simple signature is this project's own and is trusted by nobody else. The bodies, the people and the request to the health authority are invented: the request shows the mechanism, not how that authority works today. The procedure is a simplified sample. |
| **Shown, not connected** | The State's advanced electronic signature (FirmaGob) and ClaveÚnica: both need an agreement with the State, which each public body holds for itself, so this demonstration has none. A body that runs the manager connects it through its own integration; the Digital Government Secretariat publishes which bodies are integrated with each (https://datos.gob.cl/dataset/estadisticas-productos-dgd). A document that requires an advanced signature cannot be signed here, and a simple signature is never shown or exported as an advanced one. |
| **Not verified** | The MCP connector's OAuth sign-in is tested here against the flow Claude's clients document, with their client document stubbed; it has not been run against claude.ai yet. Connection codes are tested with the official MCP client library and, on 2026-12-17, one was used on the public address by a real assistant (Claude Code), whose read of the sample case file is in its access register. Both container setups were built and run on one machine, with the browser tests passing against them and the three service test suites passing on PostgreSQL; since 2026-12-16 the four-container setup runs on one hosted machine behind the proxy, with certificates from Let's Encrypt (`deploy/PUBLISH.md` has the steps); the browser tests have not been run against that public address, though on 2026-12-17 the tour's steps 1 to 9 were walked on it once, in a browser; nothing has run on object storage (documents are kept in `var/data`, a local folder that git ignores). |
| **Not there** | Central custody of documents at the node. In-app drafting with a model key (the assistant comes through MCP, with the model the person or the body chooses). Notifications. Deadlines. |

The AI connector calls no model and stores no model key. Any model that
speaks MCP can be connected, including an open one that the State runs.

## Layout

```
format/                  the exchange format: schemas, rules, a sample package, the validator
connector/               the reference connector: signed requests, tickets, the holder's four operations
signer/                  preparing, signing and verifying PDF signatures with a remote key
central/                 the central services, separable: the node and the signing service
manager/                 the open case-file manager (Django), with the companion and the MCP connector
web/                     the manager's screens (Vue 3, Vuetify 3, Material Design 3; the look is in src/theme.js and src/styles.css)
examples/second-system/  a minimal system of another body, sharing no code path, database or secret with the manager
demo/                    invented sample data, legal extracts and the sample procedure
scripts/demo.py          sets the demonstration up and runs it
tests/                   the demonstration end to end, over HTTP
```

The node never depends on the manager: everything the manager does through
the node, another system can do through the same public interface. The second
system is there to prove it.

## Languages

Code, identifiers and documentation are in English. Everything a person reads
on a screen is kept in locale files, in Spanish (`es-CL`) and in English (`en`);
a menu at the top of every page changes the language, and the demonstration
opens in English (`DEFAULT_LANGUAGE=es` makes it Spanish). Stored data and
generated documents are Spanish. Terms that Chilean regulation defines keep their Spanish name in the
exchange format.

## Taking part

Questions, corrections and proposals are welcome as issues in this
repository. Two things help most at this stage: connecting another case-file
system to the node through the connector, and pointing out where the
prototype reads Law 21.180 or Decreto Supremo 10 wrongly. Code comments cite
decision numbers (`ADR 0001`, `D41`) from the project's design record, which
is not published yet.

A change is expected to keep these rules:

- the node never depends on the manager, and offers it nothing another system
  cannot use;
- every read is recorded before the content is returned;
- a signed document is never modified;
- a simple signature is never shown, stored or exported as an advanced one;
- no real personal data in the code, the samples or the tests.

Please report a security problem privately to contact@dpi-a.com, not in a
public issue.

## Who is behind this

The prototype was written by Boris de los Ríos. It will be maintained by
DPI-A, a non-profit foundation being set up in Chile to build and steward
shared digital infrastructure for local governments: https://dpi-a.com.
Contact: contact@dpi-a.com.

## Licence

Two licences, so that the core stays open and anything can connect to it
([NOTICE](NOTICE) has the detail):

| Part | Licence | What it means |
|---|---|---|
| The node and the signing service (`central/`), the manager (`manager/`) and its screens (`web/`), and everything not listed below | GNU Affero General Public License 3.0 ([LICENSE](LICENSE)) | Anyone may use, change, run and sell them. Whoever runs a changed version for others, installed or as a hosted service, must offer those users the changed source. |
| The exchange format and validator (`format/`), the connector (`connector/`), the signing library (`signer/`), the example second system (`examples/second-system/`) | Apache License 2.0 ([LICENSE-APACHE](LICENSE-APACHE)) | Any system, open or closed, may embed them to connect to a node. |
| Documents, and the schemas as a specification | Creative Commons Attribution 4.0 | |

A system that exchanges case files with the node through its public interface
is a separate program: the node's licence does not reach it.

Copyright 2026 Boris de los Ríos and contributors. A contribution is licensed under the
licence of the part it changes.
