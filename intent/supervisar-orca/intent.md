# Intención: plugin de Orca `supervisar-orca`
Autor: Denis Hugo Perafan · Estado: aceptado · Fecha: 2026-11-26

## Problema
Fuera de la PC, un orquestador o supervisor puede quedar horas esperándome sin que me entere
(`orq-alertas`, noche del 25 al 26). Además, los supervisores se pisan: dos vivos en un repo, un
orquestador huérfano tras un traspaso, un supervisor nuevo que no recibe lo del anterior, o se
hablan entre sí, y yo me olvido o me confundo de cuál es cuál. Quiero
algo "que me vaya avisando como un supervisor de supervisores", de todos mis proyectos.

## Resultado esperado
- Un plugin de Orca (no un mod de Claude Code) hace dos cosas (2026-12-01, aprobado por Denis):
  - Panel en la barra lateral de Orca con las preguntas sin respuesta de todos los
    supervisores, para que no me "vaya quedando" ni "quede traspapelado" lo que tengo que
    responder. Cada una se va cuando la contesto (por ejemplo "3: a" en el chat del
    supervisor). Sale de las bandejas de Orca, sin estado propio: la bandeja es mejor que leer
    la pantalla. Funciona como "una especie de to-do list de mensajes a contestar o de cosas a
    resolver", y el supervisor también puede apoyarse en ella. Codeman y similares no, porque
    repiten lo que ya hacen Orca o Herdr.
  - Vigía sin IA, "para ahorrar tokens", en el worker del plugin: escucha
    `agent.status.changed` (working, blocked, waiting, done, desde cuándo) en vez de un timer,
    y detecta:
    - una pestaña inactiva unos 15–20 minutos que espera algo;
    - dos supervisores vivos en un repo;
    - un orquestador huérfano (la pestaña vieja sigue viva o reporta al supervisor viejo);
    - tras un traspaso, un supervisor que no recibe lo del anterior, o dos que responden lo
      mismo;
    - supervisores de distintos proyectos que se escriben entre sí;
    - un orquestador caído: su última alta no tiene cierre y no queda ni su pestaña ni otra
      sesión viva en su worktree (por ejemplo, tras reiniciar la PC). El supervisor propone
      retomarlo con `--resume` y yo apruebo.
- Si la pestaña tiene que moverse, la despierta una vez. Si me espera a mí, despierta al
  supervisor de ese proyecto, que me avisa por el Remote Control desde Claude Code. Sin bot de
  Orca (2026-12-01, aprobado por Denis).
- El supervisor relee el estado en vez de recordarlo: un script sin IA arma el resumen y las
  preguntas abiertas desde las fuentes de Orca, y el alta de cada orquestador dice con qué sesión y
  perfil se retoma.
- El plugin de Orca vive en su propio repo, `supervisar-orca` (código, tests y README); su intent y su spec quedan
  acá.
- Cierre del proyecto: `supervisar`, `handoff-clear` y sus hooks en un plugin de
  Claude Code con versión, en vez de repos con symlinks por perfil. Sin MCP. Este repo
  sincroniza las tres piezas con dos catálogos que fijan versiones compatibles: un marketplace
  de Claude Code (`supervisar`, `handoff-clear`) y un catálogo de Orca (el plugin). Sin
  submódulos.

## Usuarios y sistemas afectados
Yo, desde el Remote Control. Orca (plugins, estados, runs) y los supervisores y orquestadores
de cada proyecto.

## Restricciones
- Es lo último del proyecto, después de cerrar `alertas` y `remote-control`.
- El plugin corre en la Orca de la PC, donde viven las pestañas; sin `orca serve` mientras los
  agentes no corran en el homelab.

## Fuera de alcance
- Un bot de Orca en el uso diario: el plugin y los supervisores cubren lo mismo sin gastar
  tokens por cada despertar.
- Hermes para esta pieza; queda para el gestor de cartera de trading.

## En revisión
- Supervisor de supervisores para cuando no estoy en la computadora y quiero seguir haciendo
  cosas, después del plugin. Formas en evaluación: un bot de Orca; un solo chat global de
  supervisores; o ir a uno en particular y "decirle que lance un supervisor en el proyecto tal".
  Falta ver cómo le hablo desde el celular, cuántos tokens gasta y cómo reenvía mis respuestas
  al supervisor de cada proyecto.
  Se prueba en paralelo, en vez de después del plugin, en la rama `feat/supervisar-orca-bot`: los
  mensajes de los orquestadores le llegan a `bot:Supervisor` y cada pregunta queda como "Te
  necesita". La rama es solo local: nunca se pushea, ni con un OK de push de la línea principal,
  "dado que es algo que puede regresar". No se mergea sin otro OK.

## Cambios
2026-12-01: plugin solo, sin bot de Orca: el bot gasta tokens por cada despertar y el aviso al
celular ya lo da el supervisor por el Remote Control. El panel también sirve de lista de
pendientes para el supervisor. Aprobado por Denis.
2026-12-01: probado con un plugin dev: el worker lee la bandeja abriendo una terminal con
`terminal.create` (`orca orchestration inbox --limit 100 --json`), `terminal.read` y
`terminal.close`, en ~2 s, con los 20 mensajes y el JSON completo. Pide `workspace:read`,
`terminal:send` y `terminal:read` (Orca >=1.4.248). Se cierra la pregunta abierta.
2026-12-01: el panel no necesita verse desde el celular ("no importa eso"), y los estados de
Orca alcanzan para distinguir "me espera" de "trabaja" porque "los maneja Orca desde un
SQLite". Quedan cerradas las preguntas abiertas. Aprobado por Denis.
2026-12-01: el plugin de Orca va en un repo aparte, porque tiene otro runtime y otras
versiones, y Orca lo instala desde un repo Git. Este repo sincroniza `supervisar`,
`handoff-clear` y el plugin con un marketplace de Claude Code y un catálogo de Orca, porque el
plugin depende del formato de los mensajes de `supervisar`. Aprobado por Denis.
2026-12-01: se suma "En revisión" el supervisor de supervisores para cuando no estoy en la
computadora (bot de Orca, chat global o un supervisor que lance otros). Aprobado por Denis.
2026-12-03: se arranca el plugin: `alertas` y `remote-control` ya cerraron, y se quita la
restricción "solo este borrador; no se abre orquestador". El intent pasa de
`intent/bot-supervisores/` a `intent/supervisar-orca/` porque desde el 2026-12-01 describe el
plugin y no un bot. El supervisor de supervisores fuera de la PC sigue en revisión, para después
del plugin. Aprobado por Denis.
2026-12-09: se suman el script que relee las fuentes de Orca y el registro de sesión y perfil en el
alta, porque tras reiniciar Orca nadie retomó su conversación y recordar le gasta tokens al
supervisor ("me iría con el script que relea esa base de datos"). El bot como supervisor queda
fuera de esta rama porque su perfil no carga `rules/`, `settings.json` ni la memoria de
`claude-personal` (`arquitectura.md`), y se prueba aparte: "si existe y anda como bot, pero como
supervisor estaría bueno que le lleguen los mensajes. Igual eso en otra branch por las dudas".
Aprobado por Denis.
2026-12-10: el vigía detecta orquestadores caídos, porque tras un reinicio de la PC murieron tres
y nadie lo vio. Aprobado por Denis.
