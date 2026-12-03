# Intención: manejar supervisor y orquestadores desde el Remote Control
Autor: Denis Hugo Perafan · Estado: aceptado · Fecha: 2026-11-26

## Problema
"Ahora estoy fuera de la pc y no tengo orca así que uso el rc de claude". Ahí solo veo el nombre
de cada sesión, sin `sup-` ni `orq-`: Claude Code pisa el título de la pestaña. No distingo
supervisor de orquestador.

Además, `orq-alertas` me preguntó el traspaso solo en su pestaña, sin `pregunta:` al supervisor,
y quedó frenado; y un orquestador puede dejar pestañas abiertas: "Para casos así como estoy ahora
no puedo manejarlo".

## Resultado esperado
- En el Remote Control, el supervisor se llama `sup-<repo>` y cada orquestador `orq-<slug>`, como
  sus pestañas (amplía REQ-14 y REQ-15 de `intent/spec.md`).
- Toda decisión que me pide un orquestador, el traspaso incluido, le llega antes al supervisor
  como `pregunta:`, con un test. Me pregunta solo lo que decido yo, no lo que la skill ya resuelve
  (p. ej. recrear un paso cuando cambió el plan).
- El orquestador cierra sus pestañas: la anterior tras un traspaso y la suya tras el `cierre`.
  Las reglas existen (paso 3 de `handoff-clear`, paso 6 de `supervisar`); falta que no se salteen.
- Cada orquestador trabaja y abre su pestaña en su worktree (`feat/<slug>`), no en `main`; los de
  sus workers se borran al aceptar cada entrega. "Como un equipo de desarrollo real".
- Si el prompt trae `run-use --id`, va antes de `run-current`, para no duplicar el run (así falló
  E6 en la 3.ª prueba final de alertas).
- El supervisor me manda una notificación push con cada `pregunta:` y `cierre:`.

## Usuarios y sistemas afectados
Yo, desde el Remote Control o desde Orca. Las skills `supervisar` (y su spec) y `handoff-clear`.

## Restricciones
- Antes del spec, verificar que la notificación push me llega al celular por el Remote Control.

## Fuera de alcance
- `intent/alertas/` y la rama `feat/alertas`.
- Cambiar `handoff-clear` (otro repo), salvo que la pregunta abierta lo pida.

## Preguntas abiertas
- El nombre se fija al lanzar con `claude -n <nombre>` o `--remote-control [nombre]` (verificado
  en `claude --help` 2.1.332). ¿El título de la terminal se sostiene tras el primer mensaje?
- ¿Las pestañas quedaron abiertas porque la regla se salteó o porque no corrió (`orq-alertas`
  nunca mandó el `cierre`)? Define si alcanza con aclararla o hace falta un test.
- En un traspaso, ¿el nombre lo fija `handoff-clear` al lanzar o la sesión nueva al cargar
  `supervisar`?

## Cambios
2026-12-01: se puede cambiar el paso 3 de `handoff-clear` para que la pestaña vieja espere a que la
nueva tome el run antes de cerrarse (F3 del recorrido real: las viejas quedaban abiertas). Denis:
"tocá handoff-clear sin problema; es otro repo de un conjunto de repos modularizados". Aprobado
por Denis (`msg_94527110464e`).
2026-12-02: la única decisión que no pasa antes por `pregunta:` es «¿Cierro esta pestaña?» tras el
`cierre`, que se pregunta solo en la pestaña del orquestador, como ya fijaban REQ-3 de la spec y
REQ-5 de `intent/archivo/alertas/spec.md`; la revisión de cierre lo marcó como desvío del intent.
Aprobado por Denis (`msg_4fd91cf86449`).
