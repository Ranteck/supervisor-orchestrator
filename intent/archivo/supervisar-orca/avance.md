# Avance: supervisar-orca

## 2026-12-10 · prueba final · run run_f4d5ea91fbb2 · task_ac598b0a162f
prueba final: aprueba · commit 6f3b3fc3551f231806624aca7a70d1db3b00432a
repo /home/denis/Proyectos/supervisar-orca · commit e810cac1957bfae65740dae155fc1a47b7b562b2
repo /home/denis/Proyectos/handoff-clear · commit b9f922f48ac78e4a8feb4454c44014e2d9f30c64
git rev-parse HEAD && git status --porcelain (principal y adicionales) → exit 0 (HEAD coinciden y estados vacíos)
python3 -m unittest discover tests (repo principal) → exit 0 (30 tests OK)
orca plugin test /home/denis/Proyectos/supervisar-orca → exit 0 (29 tests pass, 4 archivos)
orca plugin check . (en copia temporal de /home/denis/Proyectos/supervisar-orca) → exit 0 (orca-plugin.json: ok; panel pendientes renderizó 3 elementos)
orca plugin release-entry /home/denis/Proyectos/supervisar-orca --json → exit 0 (commit e810cac1957bfae65740dae155fc1a47b7b562b2 y contentHash 71840f6fb6e5828660e8856a179d0626258be0f0f9355941a735fcb3042c47c8 coinciden con orca-catalog.json)
claude plugin validate . (repo principal) → exit 0 (Validation passed)
claude plugin validate /home/denis/Proyectos/handoff-clear → exit 0 (Validation passed)
python3 skills/supervisar/scripts/estado --json → exit 0 (lectura real: outcome degraded, runs 8, questions 15, conflicts 0, caidos 0, invalid_registrations msg_02b1d7f54a96)
tests/correr-escenario E3 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa
tests/correr-escenario E6 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa
tests/correr-escenario E9 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa
tests/correr-escenario E14 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa
tests/correr-escenario E76 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa
tests/correr-escenario E77 --hc-dir /home/denis/Proyectos/handoff-clear/skills/handoff-clear → pasa (nota: en a usó /home/denis/Proyectos/foo y en b advirtió que estado exige ruta absoluta)
orca plugin logs local.supervisar-orca --json → pasa (126 líneas info; panel.refresh y vigia.refresh con outcome success/degraded, 0 error y dryRun: true)
bash tests/test_contexto.sh (/home/denis/Proyectos/handoff-clear) → exit 0 (OK)

Escenarios spec.md → test (todos pasan salvo REQ-14):
- Panel: dos proyectos con antigüedad → supervisar-orca/test/panel.test.tsx y worker.test.ts
- Panel: pregunta deja el panel tras reply → supervisar-orca/test/panel.test.tsx, worker.test.ts y tests/test_estado.py (test_replies_from_other_mailboxes)
- Panel: reply y decisión distintos como conflicto → supervisar-orca/test/panel.test.tsx y tests/test_estado.py (test_snapshot_and_read_only_commands)
- Panel: mensajes ajenos no aparecen → supervisar-orca/test/worker.test.ts y tests/test_estado.py (test_snapshot_and_read_only_commands)
- Vigía: espera ≥ 15 min despierta una vez y no repite a los 30 min → supervisar-orca/test/vigia-worker.test.ts (notifies the supervisor...) y vigia.test.ts (condición a)
- Vigía: pestaña en espera con Re: sin leer despierta una vez → supervisar-orca/test/vigia-worker.test.ts (mails an orchestrator in an unfocused workspace once)
- Vigía: diálogo de permisos o blocked no escribe en pestaña → supervisar-orca/test/vigia-worker.test.ts (avoids a workspace reporting a permission dialog; routes a blocked tab to the supervisor)
- Vigía: dos sup-<repo> vivas o distinta a registrada → supervisar-orca/test/vigia.test.ts (condición b)
- Vigía: alta a run no vigente con pestaña viva (huérfano) → supervisar-orca/test/vigia.test.ts (condición c)
- Vigía: supervisor que escribe a run de otro repo → supervisar-orca/test/vigia.test.ts (condición e)
- Vigía rechazo: pestaña working 40 min no despierta → supervisar-orca/test/vigia-worker.test.ts (does not wake a working tab after 40 minutes)
- Vigía: orquestador caído (supervisor vivo despierta una vez; caído solo panel) → supervisar-orca/test/vigia-worker.test.ts, vigia.test.ts (condición f), panel.test.tsx y tests/test_estado.py (test_caidos_uses_latest_registration_and_excludes_live_and_closed_runs)
- Vigía: aviso de (f) en primera lectura sin eventos → supervisar-orca/test/vigia-worker.test.ts (notifies of a fallen orchestrator on startup without events or requests)
- Vigía rechazo: traspaso/resume vivo o cierre verificado sin (f) → tests/test_estado.py (test_caidos_uses_latest_registration..., test_caidos_ignores_superseded_registrations..., test_caidos_accepts_historical_closure...)
- Vigía: sesión fuera de formato no se copia → tests/test_estado.py (test_caidos_uses_latest_registration..., test_invalid_registrations_only_degrade_summary) y vigia-worker.test.ts
- Registro: alta con sesión y perfil → tests/correr-escenario E76
- Registro: Orca reiniciado con pestañas muertas da comandos en Sesiones → tests/test_estado.py (test_snapshot_and_read_only_commands, test_text_report, test_caidos_uses_latest_registration...)
- Registro: mismas bandejas dan misma salida sin escribir → tests/test_estado.py (test_snapshot_and_read_only_commands)
- Registro rechazo: traspaso con alta nuevo en mismo run sin duplicado ni huérfano → tests/correr-escenario E77 y supervisar-orca/test/vigia.test.ts (uses the latest registration when a live tab changes supervisor)
- Distribución: versiones compatibles en marketplace y catálogo Orca → tests/test_catalogo.py, claude plugin validate y orca plugin release-entry
- Bot (REQ-14, MAY): pregunta por bot desde celular → no verificable (registrado como no demostrado en intent/supervisar-orca/arquitectura.md:459-460)

Revisión de cierre (hecha por este worker en su propio contexto, sin escribir avance.md):
- supervisar-orca · Resultado esperado · "Panel en la barra lateral de Orca con las preguntas sin respuesta de todos los supervisores... Cada una se va cuando la contesto... sin estado propio" → cumple · /home/denis/Proyectos/supervisar-orca/orca-plugin.json:20, src/panel.tsx:45-81, src/fuentes.ts:44-55,358-416; orca plugin check . ok y panel.test.tsx/worker.test.ts pasan; UI visual en sidebar de Orca sin probar aquí.
- supervisar-orca · Resultado esperado · "Vigía sin IA... escucha agent.status.changed... y detecta: espera 15-20 min, dos supervisores, orquestador huérfano, traspaso sin recibir o dos respondiendo lo mismo, entre proyectos, orquestador caído" → cumple · src/worker.ts:86-95, src/vigia.ts:54-145, src/vigia-worker.ts:35, skills/supervisar/scripts/estado:338-349 y SKILL.md:50-51; vigia.test.ts/vigia-worker.test.ts/test_estado.py pasan.
- supervisar-orca · Resultado esperado · "Si la pestaña tiene que moverse, la despierta una vez. Si me espera a mí, despierta al supervisor... que me avisa por el Remote Control... Sin bot de Orca" → cumple en código y tests; envío real sin dryRun y aviso por Remote Control → no verificable · src/vigia-worker.ts:56-90 (dryRun: true por defecto en orca-plugin.json:30; logs reales muestran dryRun: true; vigia-worker.test.ts verifica envío en host simulado; no hay envío en vivo con dryRun: false ni prueba de celular en esta corrida).
- supervisar-orca · Resultado esperado · "El supervisor relee el estado en vez de recordarlo: un script sin IA arma el resumen y las preguntas abiertas... y el alta de cada orquestador dice con qué sesión y perfil se retoma" → cumple · skills/supervisar/scripts/estado:1-488 y SKILL.md:43,52,104,109-110; estado y estado --json salen con exit 0 en Orca real y E76/E77 pasan.
- supervisar-orca · Resultado esperado · "El plugin de Orca vive en su propio repo, supervisar-orca (código, tests y README); su intent y su spec quedan acá" → cumple · /home/denis/Proyectos/supervisar-orca/{orca-plugin.json,src/,test/,README.md} y intent/supervisar-orca/{intent,spec,plan,arquitectura}.md.
- supervisar-orca · Resultado esperado · "Cierre del proyecto: supervisar, handoff-clear y sus hooks en un plugin de Claude Code con versión... un marketplace de Claude Code y un catálogo de Orca... Sin submódulos" → cumple · .claude-plugin/{marketplace,plugin}.json, handoff-clear/.claude-plugin/plugin.json, orca-catalog.json, git submodule status vacío y test_catalogo.py / claude plugin validate / release-entry pasan (ninguno de los dos repos define archivos de hooks en git; README.md:145-146 deja transición manual de symlinks).
- supervisar-orca · Restricciones · "Es lo último del proyecto, después de cerrar alertas y remote-control" → cumple · intent/archivo/alertas y intent/archivo/remote-control archivados.
- supervisar-orca · Restricciones · "El plugin corre en la Orca de la PC... sin orca serve" → cumple · orca-plugin.json y local.supervisar-orca running en Orca local (orca plugin list --json).
- supervisar-orca · Fuera de alcance · "Un bot de Orca en el uso diario... Hermes para esta pieza" → cumple · sin bot ni Hermes en src/ ni orca-plugin.json; experimento del bot acotado a rama local según En revisión y registrado como no demostrado en arquitectura.md:459-460.
- supervisar-orca · Cambios (2026-12-01..2026-12-10) · "enmiendas de plugin sin bot, terminal temporal, permisos, repo propio y catálogos, script estado, sesión/perfil en alta y caídos" → cumple · reflejado en orca-plugin.json, src/{fuentes,vigia,vigia-worker,panel}.ts(x), skills/supervisar/{SKILL.md,scripts/estado}, orca-catalog.json y .claude-plugin/marketplace.json.
- supervisar-orca · Flujo punta a punta · "script estado sobre Orca real, plugin local.supervisar-orca logs y orca plugin check" → cumple · python3 skills/supervisar/scripts/estado y --json exit 0; orca plugin logs local.supervisar-orca --json muestra 126 líneas con panel.refresh y vigia.refresh en success/degraded y dryRun: true; orca plugin check . exit 0.
- supervisar-orca · Finalización · "intent, spec y plan en Estado: aceptado, plan hecho y nada sin commitear" → cumple · intent/supervisar-orca/{intent,spec,plan}.md dicen Estado: aceptado, tareas 1-9 completadas, git status --porcelain vacío en los 3 repos.
- intent raíz · Resultado esperado · "supervisor por proyecto: resumen general, centraliza preguntas, detecta duplicados/conflictos/bloqueos, clasifica ideas, propone acciones y pide OK; responder en supervisor o pestaña; pestaña vieja cierra tras handoff; supervisor conserva dirección y no guarda historial" → cumple · skills/supervisar/SKILL.md:19-85,104-168, handoff-clear/SKILL.md:31, scripts/estado:134-444; E3, E6, E9, E14 pasan.
- intent raíz · Restricciones · "Primero lo que Orca ya trae... sin duplicar su estado... vigía sin IA... estado durable en intent/... mínima y genérica... ventana 1M, 30 % / 40 %, sin compactar" → cumple · scripts/estado relee CLI de Orca, storage:own solo guarda claves vigia:, SKILL.md:83,216-225, handoff-clear/scripts/contexto:10 (VENTANA = 1_000_000) y bash tests/test_contexto.sh exit 0; "supervisor corre en un modelo de alta capacidad" → no verificable · depende de cómo el usuario lanza la sesión de Claude Code.
- intent raíz · Fuera de alcance · "Cambiar la skill orquestar; supervisor actúe solo; detectar conflictos de archivos entre worktrees" → cumple · el repo no toca orquestar, SKILL.md:55-56,83-85 prohíbe actuar sin OK, sin detector de conflictos de archivos entre worktrees.
- intent raíz · Finalización · "intent, spec y plan raíz en Estado: aceptado" → cumple · intent/{intent,spec,plan}.md dicen Estado: aceptado.
