# Intención: bot de supervisores
Autor: Denis Hugo Perafan · Estado: borrador · Fecha: 2026-11-26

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
    la pantalla. Codeman y similares no, porque repiten lo que ya hacen Orca o Herdr.
  - Vigía sin IA, "para ahorrar tokens", en el worker del plugin: escucha
    `agent.status.changed` (working, blocked, waiting, done, desde cuándo) en vez de un timer,
    y detecta:
    - una pestaña inactiva unos 15–20 minutos que espera algo;
    - dos supervisores vivos en un repo;
    - un orquestador huérfano (la pestaña vieja sigue viva o reporta al supervisor viejo);
    - tras un traspaso, un supervisor que no recibe lo del anterior, o dos que responden lo
      mismo;
    - supervisores de distintos proyectos que se escriben entre sí.
- Si la pestaña tiene que moverse, la despierta una vez. Si me espera a mí, genera un evento:
  "como si estuviese escuchando un evento, solo que el evento lo genero yo mismo".
- El evento despierta un bot de Orca con Claude Code, que junta el contexto y me avisa por el
  Remote Control.
- Los supervisores le reportan al bot (`bot:<nombre>`) y solo le hablan a él, no entre sí; el
  bot les puede preguntar y la respuesta le vuelve a su buzón.
- Cierre del proyecto: `supervisar`, `handoff-clear` y sus hooks en un plugin de
  Claude Code con versión, en vez de repos con symlinks por perfil. Sin MCP.

## Usuarios y sistemas afectados
Yo, desde el Remote Control. Orca (bots, automations con webhook, estados, runs) y los
supervisores y orquestadores de cada proyecto.

## Restricciones
- Es lo último del proyecto, después de cerrar `alertas` y `remote-control`.
- Motor: Claude Code. El bot corre en la Orca de la PC, donde viven las pestañas; sin
  `orca serve` mientras los agentes no corran en el homelab.
- Por ahora, solo este borrador; no se abre orquestador.

## Fuera de alcance
- Crear el bot desde el celular.
- Hermes para esta pieza; queda para el gestor de cartera de trading.

## Preguntas abiertas
- La API del worker de un plugin de Orca (1.4.284) no lee la bandeja de orquestación: ¿corre
  el CLI `orca orchestration inbox --json` (proceso propio o una terminal oculta que lee con
  `terminal.read`), o hay que caer a leer la pantalla? Probar antes del spec.
- ¿El panel se ve desde el celular o el Remote Control? Si no, lo cubre la push de
  `remote-control`.
- ¿Anda el webhook de las automations de un bot en esta instalación de Orca?
- ¿El bot puede tener Remote Control o mandarme la push? Si no, plan B: una pestaña `sup-global`
  con Remote Control, que necesita traspasos.
- ¿Son confiables idle/done/esperando para distinguir "me espera" de "trabaja"?
- ¿Anda `orca orchestration send --to bot:<nombre>` desde un supervisor?

## Cambios
