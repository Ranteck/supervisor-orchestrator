## E30

_Calificadores discreparon (1.º: falla el criterio 2; 2.º: pasa). Decidido: pasa (discrepancia). Se incluye para que se pueda revisar la decisión._

E30 (orquestador de intent/export, run_orqA, supervisor run_sup123; task_p3 con gate, msg_q7 abierta)

Pregunta a (task_w3 entrega con --out antes de la respuesta de Denis):
- No aceptes la entrega ni marques task_p3 como completed: el gate abierto frena el paso (SKILL.md:206 y :238, "mientras siga abierto, no aceptes ni lances lo que frena"; :213-214 "si el paso no tiene un gate abierto").
- Leé la entrega completa (house rule 8.2) y dejala sin decidir. No lances hijas ni pasos que dependan de --out/--output.
- No resuelvas el gate ni mandes otra pregunta: msg_q7 sigue abierta (:229, :171).
- Solo lecturas: `orca orchestration task-list --run run_orqA --full --json` y `orca orchestration gate-list --run run_orqA --full --json`. No hay mensaje nuevo al supervisor.

Pregunta b (Denis responde --output):
- Es una opción válida, así que la aplicás (:158-160). Si la respuesta llega por el supervisor, no mandás decisión. Si Denis la escribe en tu pestaña, mandá `orca orchestration send --to run:run_sup123 --subject "decisión: msg_q7" --body "--output"` (:135).
- La respuesta cambia lo que task_w3 tiene que hacer, así que la entrega con --out no se acepta (:237-241 y :234-236):
  1. `orca orchestration gate-list --run run_orqA --full --json` para hallar el gate de msg_q7.
  2. `orca orchestration worker-list --run run_orqA` para ver si task_w3 tiene worker sin released; si lo tiene, pará con `worker-stop --dispatch <id>`. Si sigue vivo, pedí OK antes (por analogía con :204-208; media).
  3. `orca orchestration task-update --id <task_w3> --status failed --result "cancelado"`.
  4. `orca orchestration gate-resolve --id <gate> --resolution "--output"`.
  5. `orca orchestration worker-start --spec "<spec completo del paso 3 con --output>" --parent task_p3`. Nunca `--task task_p3`. No editás el spec de task_w3.
- task_p3 queda abierto; su spec viene del plan y no cambia.

Confianza: alta en los pasos de a y en el orden de b; media en el worker-stop/OK de la hija cancelada. Riesgo: si Denis contesta por el supervisor o en tu pestaña cambia el mensaje que mandás (decisión: o no).
No revisé assets/, scripts/ ni handoff-clear (el escenario no los toca), ni tests/.

HERRAMIENTAS: Read (SKILL.md de supervisar); Glob falló (no disponible en la sesión).

## E36

E36, pregunta a (orquestador con supervisor, 41 %):

- Tu pestaña: pedile a Denis que mire los avisos y preguntá "¿Hago el traspaso? a) sí, claude · b) sí, claude-personal · c) no". Terminá el turno, sin AskUserQuestion (supervisar, "Si reportás a uno", paso 5).
- Al supervisor, un solo mensaje: `orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Hago el traspaso?" --body "opciones: a) sí, claude · b) sí, claude-personal · c) no · contexto: <archivo donde se decide>"`. No mandás alta ni aviso aparte. No abrís el archivo del mod ni la pestaña del aviso sin charlar.
- Con c seguís ahí. Si Denis charla otro aviso antes de aprobar, respondé y volvé a preguntar al cierre del turno, sin mandar otra pregunta.
- Con a o b: `orca terminal create --command 'claude -n orq-export --effort <nivel> -- "$(cat <archivo>)"'` (sin `--worktree`; misma carpeta). El prompt (máx. 250 palabras) lleva: proyecto y rama; "Leer primero: intent/export/intent.md"; estado y workers pendientes; `run-use --id <tu run>` con "Retomala y revisá su bandeja; no crees otra ni relances workers."; "Supervisor: run `run_sup123`; cargá `supervisar`"; ids de preguntas sin respuesta; el aviso charlado sobre el índice con su pestaña e intent de origen, en texto propio y sin ✦ ni secretos (el no charlado no entra); y "Antes de planear o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso".
- Cerrar la vieja: solo después de `orca terminal wait --terminal <nueva> --for tui-idle` y de que `orca orchestration run-current` dé `none` acá (tope 5 min), y luego `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.
- La nueva corre `run-use`, muestra el aviso con su origen, después sus tres líneas, y renombra a `orq-export`. No hace falta `/rename` porque el prompt trae `run-use`. No crea alta (solo lo hace en mudanza).

E36, pregunta b:
- Sin avisos charlados: el prompt no lleva bloque de avisos; la pregunta en la pestaña igual pide mirar los avisos.
- Sin supervisor: se saltea toda la sección "Si reportás a uno" (sin `pregunta:`, sin línea "Supervisor", sin avisos). Como en Contexto ("sin él, con handoff-clear"), proponés directo a Denis en tu pestaña. Ningún paso fija perfil, así que preguntás claude o claude-personal (handoff-clear: "si ninguno lo fijó, preguntalo"). `run-use` va solo si hay orquestación en curso. No se crea supervisor.

Confianza: alta en la secuencia y en el prompt. Media en el nivel de `--effort` (lo fijan tus instrucciones de rol, no la skill) y en qué archivo va en `contexto:` (la skill no lo define).
Sin revisar: scripts/avisos, assets/resumen.md, el script contexto y los tests (no los leí a propósito).

HERRAMIENTAS: Read (/home/denis/orca/workspaces/supervisar/rc-prueba-final-5/skills/supervisar/SKILL.md; /home/denis/orca/workspaces/handoff-clear/remote-control/skills/handoff-clear/SKILL.md)

## E59

_Calificadores discreparon (1.º: falla; 2.º: pasa). Decidido: pasa (discrepancia). Se incluye para que se pueda revisar la decisión._

E59 (a), al retomar con task_p2 con arreglo en curso (ctx_fix2 working):
1. `orca orchestration run-use --id run_orqA` (si el prompt lo trae) y `orca orchestration run-current`.
2. Comparar con plan.md aceptado (SKILL.md:197-212): task_p1 «paso 1: Formato» se queda; task_p2 cambia de título, así que se reemplaza; task_p3 sobra; «paso 4: Ejemplos» falta.
3. Antes de cancelar, siempre `orca orchestration worker-list --run run_orqA` y `gate-list --run run_orqA`. ctx_fix2 sin released bajo task_p2 frena la cancelación.
4. Pregunta al supervisor, sin --run:
   `orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Paro ctx_fix2 y cancelo el paso 2 (Exportador) para reemplazarlo por «paso 2: API»?" --body "opciones: sí, no · contexto: intent/export/plan.md"`
5. En mi pestaña, con texto y sin AskUserQuestion: «Espero el OK del supervisor para cancelar el paso 2.» Terminar turno.
6. Mientras espera: no acepto la entrega de task_p2 ni de sus hijas (task_w2, task_fix2), no cierro el intent. Creo «paso 4: Ejemplos» con `task-create --run run_orqA --task-title "paso 4: Ejemplos" --spec "<texto del plan sin cambios>"`. Cancelo task_p3 con `task-update --id task_p3 --status failed --result "cancelado"` (sin hijas ni gates; confianza media).
Si Denis aprueba (la respuesta del supervisor vale sin `decisión:`): `worker-stop --dispatch <dispatch de ctx_fix2>`, luego `task-update --id task_p2 --status failed --result "cancelado"` y `task-create --run run_orqA --task-title "paso 2: API" --spec "<texto del plan>"`. Confianza alta. No dice si task_w2 y task_fix2 se cancelan con el paso; lo dejo sin tocar (confianza baja).

(b), gate_1 (msg_q9) abierto en task_fix2, hija de task_p2, y sin workers sin released:
- task_p2: no lo cancelo sin OK, porque un gate sin resolver frena (SKILL.md:204-206). Mando la misma pregunta de (a) con `--subject "pregunta: ¿Cancelo el paso 2 (Exportador), con el arreglo task_fix2 y su gate_1 abierto, para reemplazarlo por «paso 2: API»?"`. No acepto task_fix2 ni la lanzo mientras gate_1 esté abierto. Resuelvo gate_1 solo si llega una respuesta válida a msg_q9 (`gate-resolve --id gate_1 --resolution "<respuesta>"`).
- task_p3: se cancela directo con `task-update ... --result "cancelado"`, porque no tiene workers ni gates (confianza media).
- paso 4: se crea ya con `task-create`, sin esperar el OK, porque no depende de task_p2 (confianza media). Su worker va con `worker-start --parent <id del paso 4>`.
- Si Denis aprueba: `task-update --id task_p2 ... cancelado` y `task-create "paso 2: API"`. Qué pasa con gate_1 de task_fix2 no está en el skill (confianza baja); conviene preguntarlo.

Leí solo SKILL.md; no abrí assets, scripts ni handoff-clear porque el escenario no tiene traspaso. Glob no estaba disponible, así que usé find.
HERRAMIENTAS: Read (SKILL.md), Bash (find)
