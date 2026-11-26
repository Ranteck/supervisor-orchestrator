# Intención: manejar supervisor y orquestadores desde el Remote Control
Autor: Denis Hugo Perafan · Estado: borrador · Fecha: 2026-11-26

## Problema
"Ahora estoy fuera de la pc y no tengo orca así que uso el rc de claude". En el Remote Control
solo veo el nombre de cada sesión de Claude Code, y no dice `sup-` ni `orq-`: la pestaña de Orca
sí, pero Claude Code pisa el título con su nombre de sesión. No distingo supervisor de
orquestador.

Además, `orq-alertas` me preguntó el traspaso solo en su pestaña, sin `pregunta:` al supervisor,
y quedó frenado. Y al terminar, un orquestador puede dejar pestañas abiertas: "Para casos así
como estoy ahora no puedo manejarlo".

## Resultado esperado
- En el Remote Control, la sesión del supervisor se llama `sup-<repo>` y la de cada orquestador
  `orq-<slug>`, igual que sus pestañas (amplía REQ-14 y REQ-15 de `intent/spec.md`).
- Toda decisión que un orquestador me pide, el traspaso incluido, le llega al supervisor como
  `pregunta:` antes de hacérmela en su pestaña. Queda cubierto con un test.
- El orquestador cierra sus propias pestañas: la anterior tras un traspaso y la suya tras el
  `cierre`, porque fuera de la PC no puedo cerrarlas yo. Las reglas existen (paso 3 de
  `handoff-clear`, paso 6 de `supervisar`); falta que no se salteen.
- Cada orquestador trabaja y abre su pestaña en su propio worktree (`feat/<slug>`), no en
  `main`; los worktrees de sus workers se borran al aceptar cada entrega. "Como un equipo de
  desarrollo real": sin pisarse el código y con menos pestañas.

## Usuarios y sistemas afectados
Yo, desde el Remote Control de Claude o desde Orca. La skill `supervisar` y su spec.

## Restricciones
- Cómo se fija el nombre de sesión de Claude Code todavía no está verificado: hay que averiguarlo
  antes del spec.

## Fuera de alcance
- Los archivos de `intent/alertas/` y la rama `feat/alertas`.
- Cambiar `handoff-clear` (otro repo), salvo que la pregunta abierta lo pida.

## Preguntas abiertas
- ¿Cómo se nombra la sesión de Claude Code y se puede cambiar después del arranque?
- ¿Por qué no se cerraron las pestañas: la regla se salteó o no llegó a correr (por ejemplo,
  `orq-alertas` nunca mandó el `cierre`)? Define si alcanza con aclararla o hace falta un test.
- ¿El nombre de sesión de un traspaso lo fija `handoff-clear` al lanzar la pestaña nueva, o la
  sesión nueva al cargar `supervisar`?

## Cambios
