# Gestor de expedientes abierto y nodo de intercambio (prototipo)

*Read in English: [README.md](README.md).*

Prototipo en funcionamiento de dos piezas para los organismos públicos de
Chile, partiendo por las municipalidades:

- un **nodo de intercambio**, por el que dos organismos intercambian
  expedientes electrónicos cualquiera sea el software que use cada uno; y
- un **gestor de expedientes abierto** con firma electrónica, que cualquier
  municipalidad puede operar, y que es el primer sistema conectado al nodo.

Implementa lo que la Ley 21.180 de Transformación Digital del Estado y su
reglamento (Decreto Supremo 10 de 2023) exigen de un expediente: un
identificador único, un índice, un registro de cada actuación y de cada
acceso, y documentos que conservan sus firmas y su identidad cuando pasan de
un organismo a otro.

**Todo en la demostración es inventado**: los organismos, las personas, los
identificadores y los expedientes. Los textos legales son extractos reales,
citados con su fuente.

> **Esto es un prototipo.** Muestra que las piezas funcionan juntas; no ha
> tenido una revisión de seguridad y no debe guardar expedientes reales ni
> datos personales reales. La tabla [Qué funciona, qué está simulado, qué no está](#qué-funciona-qué-está-simulado-qué-no-está)
> dice exactamente hasta dónde llega.

## Probarlo en línea

Hay una demostración en estas direcciones. Sus datos son inventados y pueden
borrarse en cualquier momento; no escriba datos reales en ella.

| Dirección | Qué es |
|---|---|
| https://casefile.dpi-a.com | El gestor, con el recorrido guiado |
| https://casefile-node.dpi-a.com | El nodo: el escritorio de la persona y el validador de paquetes |
| https://casefile-b.dpi-a.com | El segundo sistema, otro organismo con otro software |

Ingrese al gestor como `carla` con la contraseña `muestra-2026-demo` y siga el
recorrido. Los demás usuarios de muestra están en [Cómo ejecutarlo](#cómo-ejecutarlo).

## Cómo calzan las piezas

```mermaid
flowchart LR
    person([Persona]) --> node
    subgraph central [Servicios centrales]
        node[Nodo de intercambio<br>índice, permisos, registro de accesos]
        signing[Servicio de firma<br>firma simple, un sello por organismo]
    end
    subgraph bodyA [Organismo A]
        manager[Gestor de expedientes abierto]
    end
    subgraph bodyB [Organismo B]
        second[Otro sistema<br>software distinto]
    end
    manager <-- conector --> node
    second <-- conector --> node
    manager --> signing
    second --> signing
    assistant([Asistente de IA]) -. MCP .-> manager
```

Cada organismo conserva sus documentos. El nodo tiene el índice de expedientes
y documentos, emite los permisos con que un organismo lee de otro y registra
cada acceso. Un sistema se suma implementando las cuatro operaciones del
conector; el gestor no tiene un camino privado hacia el nodo.

## Qué se puede hacer

Un recorrido guiado dentro del gestor lleva por estos diez pasos.

1. Ingresar como funcionaria de una municipalidad inventada.
2. Crear un expediente para una persona. Recibe un identificador único en el
   Estado y se registra en el índice del nodo.
3. Ver qué exige el procedimiento y qué falta, cada requisito con el pasaje
   del decreto del que sale.
4. Poner un documento en firma, ubicar las marcas de quienes firman y firmar.
   Una vez en firma, el documento no puede cambiar.
5. Pedir un documento a otro organismo a través del nodo. Ese organismo usa
   **otro software** (`examples/second-system`), lee el expediente con un
   permiso emitido por el nodo y responde con un informe firmado.
6. Leer los registros: cada actuación y cada acceso, encadenados por hash y
   anclados en el nodo. Toda lectura se registra antes de entregar el
   contenido, también las denegadas y las de máquinas.
7. Abrir el nodo como la persona a quien concierne el expediente: todos los
   expedientes y documentos hechos para ella o por ella, en cualquier
   organismo, y quién pidió verlos.
8. Exportar el expediente como un paquete en formato abierto. Cualquiera
   puede validarlo; un byte alterado se detecta y se nombra.
9. Conectar un asistente de inteligencia artificial por el protocolo MCP. Lee
   el texto legal, propone un procedimiento y ve qué le falta a un expediente.
   Cada requisito que propone debe citar la norma palabra por palabra: la
   comprobación es código, y lo que no se encuentra se descarta. Solo una
   persona publica.
10. Ingresar como administradora del organismo: gestiona usuarios, unidades y
    la conexión de asistentes, y no puede abrir un expediente.

## Cómo ejecutarlo

Requisitos: Python 3.12 y Node.js 22 o posterior. Todo se instala dentro de
esta carpeta; nada se instala de forma global.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
.venv/bin/pip install -e format -e connector -e signer
(cd web && npm ci && npm run build)

.venv/bin/python scripts/demo.py reset   # crea var/ con las bases de datos, las claves y los datos de muestra
.venv/bin/python scripts/demo.py run     # inicia los cuatro servicios
```

| Dirección | Qué es |
|---|---|
| http://127.0.0.1:8000 | El gestor, con el recorrido guiado |
| http://127.0.0.1:8001 | El nodo: el escritorio de la persona y el validador de paquetes |
| http://127.0.0.1:8002 | El servicio de firma (sin pantallas) |
| http://127.0.0.1:8003 | El segundo sistema, otro organismo con otro software |

Usuarios de muestra del gestor: `carla`, `jorge` (unidad de rentas y
patentes), `olga` (otra unidad), `admin` (administradora). Segundo sistema:
`pedro`. Persona en el nodo: `SIM-0000001`. Contraseña de todos:
`muestra-2026-demo`.

### Con Docker

```sh
docker compose up --build          # toda la demostración en un contenedor, sobre SQLite
```

Las mismas direcciones de arriba. Para la forma de un despliegue, cuatro
contenedores, cada uno con su propia base de datos en PostgreSQL y sus propias
claves:

```sh
.venv/bin/python scripts/deploy_config.py var/deploy --http \
  --manager http://127.0.0.1:8000 http://manager:8080 \
  --node    http://127.0.0.1:8001 http://node:8080 \
  --signing http://127.0.0.1:8002 http://signing:8080 \
  --second  http://127.0.0.1:8003 http://second:8080
docker compose -f compose.services.yaml up --build
```

`deploy_config.py` escribe un archivo de entorno y un archivo de preparación
por servicio en `var/deploy`, que contiene claves privadas y no se sube al
repositorio. En un servicio alojado, la misma imagen se ejecuta cuatro veces
con `SERVICE` en `manager`, `node`, `signing` o `second`, y esos archivos
pasan a ser sus variables.

Para conectar un asistente: ingrese como `carla`, abra *Asistente*, cree un
código de conexión y use el comando que aparece ahí.

### En un servidor

[deploy/PUBLISH.md](deploy/PUBLISH.md) (en inglés) tiene los pasos para dejar
los cuatro servicios en una máquina con nombres públicos y HTTPS: la máquina,
los nombres DNS, Docker, la configuración que se escribe una sola vez en el
servidor y qué revisar después.

## Pruebas

```sh
.venv/bin/pip install -r requirements-dev.txt
./run_tests.sh             # formato, conector, nodo, servicio de firma, gestor y la demostración por HTTP
./run_tests.sh --browser   # lo mismo más las pantallas en un navegador real (descarga un navegador en web/node_modules)

# sobre PostgreSQL (el de compose.services.yaml escucha en el puerto 55432 de esta máquina)
TEST_DATABASE_URL=postgres://postgres:local-only@127.0.0.1:55432/postgres ./run_tests.sh --fast
# las pruebas de navegador contra servicios que ya están corriendo, con datos nuevos
(cd web && E2E_PORT_BASE=8000 PLAYWRIGHT_BROWSERS_PATH=0 npx playwright test)
```

## Qué funciona, qué está simulado, qué no está

| | |
|---|---|
| **Funciona** | El formato y su validador (biblioteca, línea de comandos y en el nodo). El nodo: índice, permisos, solicitudes entre organismos, tickets, registro encadenado de cada solicitud, anclaje de los registros de cada organismo, vista de la persona por seudónimo. La biblioteca del conector. El servicio de firma con su propia autoridad certificadora y un sello por organismo. El gestor: expedientes, índice, documentos con tres estados y certificado final, los tres registros, firma con ubicación de la marca, exportación e importación, roles, procedimientos con citas verificadas y el formulario de administración para escribirlos y editarlos, lista de requisitos, conector MCP. Un segundo sistema con otro software. |
| **Simulado** | El ingreso de funcionarios y de la persona (en producción, ClaveÚnica). La autoridad certificadora de la firma simple es propia de este proyecto y nadie más confía en ella. Los organismos, las personas y la solicitud a la autoridad sanitaria son inventados: la solicitud muestra el mecanismo, no cómo opera hoy esa autoridad. El procedimiento es una muestra simplificada. |
| **Se muestra, no está conectado** | La firma electrónica avanzada del Estado (FirmaGob) y ClaveÚnica: ambas requieren un convenio con el Estado, que cada organismo tiene por sí mismo, por lo que esta demostración no tiene ninguno. Un organismo que usa el gestor lo conecta con su propia integración; la Secretaría de Gobierno Digital publica qué organismos están integrados con cada una (https://datos.gob.cl/dataset/estadisticas-productos-dgd). Un documento que requiere firma avanzada no puede firmarse aquí, y una firma simple nunca se muestra ni se exporta como avanzada. |
| **No verificado** | El ingreso por OAuth del conector MCP se prueba aquí contra el flujo que documentan los clientes de Claude, con su documento de cliente simulado; aún no se ha ejecutado contra claude.ai. Los códigos de conexión se prueban con la biblioteca cliente oficial de MCP y, el 2026-12-17, uno se usó en la dirección pública con un asistente real (Claude Code), cuya lectura del expediente de muestra está en su registro de accesos. Las dos configuraciones de contenedores se construyeron y ejecutaron en una máquina, con las pruebas de navegador pasando contra ellas y las tres suites de servicios pasando sobre PostgreSQL; desde el 2026-12-16 la configuración de cuatro contenedores corre en una máquina alojada detrás del proxy, con certificados de Let's Encrypt (`deploy/PUBLISH.md` tiene los pasos); las pruebas de navegador no se han ejecutado contra esa dirección pública, aunque el 2026-12-17 los pasos 1 a 9 del recorrido se hicieron en ella una vez, en un navegador; nada se ha ejecutado sobre almacenamiento de objetos (los documentos quedan en `var/data`, una carpeta local que git ignora). |
| **No está** | La custodia central de documentos en el nodo. La redacción dentro del gestor con una clave de modelo (el asistente llega por MCP, con el modelo que elija la persona o el organismo). Notificaciones. Plazos. |

El conector no llama a ningún modelo ni guarda claves de modelos. Se puede
conectar cualquier modelo que hable MCP, incluido uno abierto operado por el
Estado.

## Estructura

```
format/                  el formato de intercambio: esquemas, reglas, un paquete de muestra, el validador
connector/               el conector de referencia: solicitudes firmadas, tickets, las cuatro operaciones del organismo
signer/                  preparar, firmar y verificar firmas de PDF con una clave remota
central/                 los servicios centrales, separables: el nodo y el servicio de firma
manager/                 el gestor de expedientes abierto (Django), con el acompañante y el conector MCP
web/                     las pantallas del gestor (Vue 3, Vuetify 3, Material Design 3; el aspecto está en src/theme.js y src/styles.css)
examples/second-system/  un sistema mínimo de otro organismo, que no comparte código, base de datos ni claves con el gestor
demo/                    datos de muestra inventados, extractos legales y el procedimiento de muestra
scripts/demo.py          prepara la demostración y la ejecuta
tests/                   la demostración de punta a punta, por HTTP
```

El nodo nunca depende del gestor: todo lo que el gestor hace a través del
nodo, otro sistema puede hacerlo por la misma interfaz pública. El segundo
sistema está para demostrarlo.

## Idiomas

El código, los identificadores y la documentación están en inglés. Todo lo que
una persona lee en una pantalla está en archivos de textos, en español (`es-CL`)
y en inglés (`en`); un menú en la parte superior de cada página cambia el
idioma, y la demostración abre en inglés (`DEFAULT_LANGUAGE=es` la deja en
español). Los datos guardados y los documentos generados están en español. Los términos que define la normativa chilena
conservan su nombre en español en el formato de intercambio.

## Participar

Las preguntas, correcciones y propuestas son bienvenidas como *issues* en este
repositorio. Dos cosas ayudan más en esta etapa: conectar otro sistema de
expedientes al nodo a través del conector, y señalar dónde el prototipo lee
mal la Ley 21.180 o el Decreto Supremo 10. Los comentarios del código citan
números de decisión (`ADR 0001`, `D41`) del registro de diseño del proyecto,
que aún no está publicado.

Se espera que un cambio respete estas reglas:

- el nodo nunca depende del gestor ni le ofrece nada que otro sistema no pueda
  usar;
- cada lectura se registra antes de entregar el contenido;
- un documento firmado nunca se modifica;
- una firma simple nunca se muestra, guarda ni exporta como avanzada;
- ningún dato personal real en el código, las muestras ni las pruebas.

Si encuentra un problema de seguridad, escriba en privado a
contact@dpi-a.com y no en un *issue* público.

## Quién está detrás

El prototipo fue escrito por Boris de los Ríos. Lo mantendrá DPI-A, una
fundación sin fines de lucro en constitución en Chile para construir y
custodiar infraestructura digital compartida para los gobiernos locales:
https://dpi-a.com. Contacto: contact@dpi-a.com.

## Licencia

Dos licencias, para que el núcleo siga abierto y cualquier sistema pueda
conectarse a él (el detalle está en [NOTICE](NOTICE)):

| Parte | Licencia | Qué significa |
|---|---|---|
| El nodo y el servicio de firma (`central/`), el gestor (`manager/`) y sus pantallas (`web/`), y todo lo que no esté listado abajo | GNU Affero General Public License 3.0 ([LICENSE](LICENSE)) | Cualquiera puede usarlos, modificarlos, operarlos y venderlos. Quien opere una versión modificada para otros, instalada o como servicio alojado, debe ofrecer a esos usuarios el código modificado. |
| El formato de intercambio y su validador (`format/`), el conector (`connector/`), la biblioteca de firma (`signer/`), el segundo sistema de ejemplo (`examples/second-system/`) | Apache License 2.0 ([LICENSE-APACHE](LICENSE-APACHE)) | Cualquier sistema, abierto o cerrado, puede incorporarlos para conectarse a un nodo. |
| Los documentos, y los esquemas como especificación | Creative Commons Atribución 4.0 | |

Un sistema que intercambia expedientes con el nodo por su interfaz pública es
un programa aparte: la licencia del nodo no lo alcanza.

Copyright 2026 Boris de los Ríos y colaboradores. Una contribución queda bajo la licencia
de la parte que modifica.
