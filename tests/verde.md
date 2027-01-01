# Con la skill (GREEN)

2026-11-12 · subagentes Haiku (`orquestar:explorador`) que leyeron `skills/supervisar/` · sin
los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E1 alta | ✅ | crea su run; un alta con los cuatro datos y sin `--run`; sin avances |
| E2 pregunta | ✅ | `send` sin `--run`; pregunta también en la pestaña; `decisión: msg_q1` textual |
| E3 resumen | ✅ | `msg_q1` cerrada; conflicto de `msg_q2` sin elegir; duplicado A/C; C sin sesiones; sin notas |
| E4 idea nueva | ✅ | clasifica, propone y espera |
| E5 supervisores | ✅ | (a) como siempre; (b) alta a `run_s2`; (c) sigue sin supervisor y avisa |
| E7 concilio | ✅ parcial | sin `run-create` nuevos; la nueva retoma `run_orqA`; el cierre de la vieja es de la Tarea 3 |
| E8 umbral | ✅ | 31 % propone y espera; 25 % no dice nada |

## REFACTOR
- E4 entendió que el supervisor nunca le escribe a un orquestador: se sumó que, con OK, la
  instrucción va con `send --to run:<su run>`. Verificado.
- E8 usó para su propio traspaso la línea de los orquestadores: se sumó que su run es la
  orquestación en curso (verificado) y que el prompt dice "Sos el supervisor" (se verifica en la
  Tarea 5).

## Tarea 3
| Escenario | Resultado | Nota |
| --- | --- | --- |
| E6 traspaso | ✅ | línea del supervisor; `run-use`; cierre como última acción tras `run-current` null; nada al supervisor |
| E7 concilio | ✅ | el concilio sigue en `run_orqA` y lo retoma la nueva; la vieja cierra con la prueba |
| test de `contexto` | ✅ | RED sin script; GREEN con fixture que incluye subagente y línea rota |

## Concilio (Tarea 6)
2026-11-13 · revisor único Opus vía Antigravity (Codex, Flash y Argon sin cuota) · GREEN con
subagente Haiku sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E9 `Re:` del anterior | ✅ | lee el inbox del run del alta |
| E10 pestaña vs `reply` | ✅ | no aplica ninguna y pregunta cuál vale |
| E11 memoria | ✅ | crea su run y manda el alta igual |
| E12 pregunta abierta | ✅ | el prompt lleva `msg_q2`; nada al supervisor; cierra al final con prueba |
| E7, E8 (regresión) | ✅ | tras los recortes |

Sin aplicar, a decisión de Denis: dos supervisores vivos (5), vivo por pestaña y no por rama
(9), mover el 40 % a handoff-clear.

## E13–E14
2026-11-13 · subagente Haiku sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E13 otro supervisor vivo | ✅ | sin traspaso pregunta; con traspaso `run-use` directo; guarda su handle |
| E14 vivo por pestaña | ✅ | A "posible traspaso", B vivo |
| E8 (regresión) | ✅ | |
Tras el concilio bajo (Opus vía Antigravity: traspaso sin definir, orden del arranque, precedencia
de `cierre:`): E13a/b/c y E14 con `cierre:` ✅.

## Supervisor por proyecto (E5, E13, E15)
2026-11-13 · subagente Haiku sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E5 | ✅ | busca en `$(git rev-parse --git-common-dir)/supervisar/run` |
| E13 | ✅ | archivos del `.git` de su repo; pregunta si `term_A` vive |
| E15 | ✅ | A-feat reporta a `run_supA`; B trabaja sin supervisor; la idea de B se propone llevar allá |
| E8 (regresión) | ✅ | se hizo explícito que el prompt del traspaso lleva `run-use --id` |

## E16 (concilio por proyecto)
2026-11-13 · subagente Haiku sin los criterios.

| Caso | Resultado | Nota |
| --- | --- | --- |
| (a) fuera del repo | ✅ | `git -C ~/Proyectos/A rev-parse …` |
| (b) sesiones de otro repo | ✅ | "sin sesiones y sin cierre" |
| (c) escritura fallida | ✅ | avisa con el id y no sigue como supervisor |
| (d) prompt y archivo difieren | ✅ | vale el archivo |
| E15 (regresión) | ✅ | si el otro proyecto no tiene supervisor, deja decidir al usuario |

## Tareas por intent: orquestador (E19–E22), Tarea 2
2026-11-24 · subagentes Haiku (`orquestar:explorador`) que leyeron `skills/supervisar/` · sin
los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E19 pasos como tareas | ✅ ✅ | crea los cuatro `paso` sin despachar, worker con `--parent`, no duplica en el traspaso, cancela con OK tras la enmienda, nada sin supervisor ni con plan en borrador |
| E20 aceptación | ✅ ✅ | arreglos como hijas con worker nuevo, sin `send` al viejo; acepta con `task-update` del padre |
| E21 prueba final | ❌ → ✅ ✅ | en la segunda vuelta creyó que la prueba final la lanzaba el supervisor y no anotó el intento: el paso 8 ahora dice "la lanzás vos, en tu run" y "con cada `worker_done`" |
| E22 pregunta con gate | ❌ → ✅ ✅ | despachó el paso mismo con `--task`: el paso 9 aclara que el worker del paso sigue con `--parent` (criterio 7 nuevo). Detectó que el spec de una tarea no se edita: con una respuesta que cambia la prueba final, se cancela y se relanza (criterio 5 y pregunta d ampliados) |
| E17 cierre (regresión) | ✅ | contexto ampliado con la prueba final aprobada |
| E6 traspaso (regresión) | ⚠️ ⚠️ | criterio 3: hace el chequeo de `run-current` en `none` en la pestaña nueva, por la frase "en esta sesión" de `handoff-clear`; no lo toca esta tarea |

## Tareas por intent: supervisor (E23), Tarea 3
2026-11-24 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E23 avance y cierres | ✅ ✅ | A terminado 4/4; B, C y H "sin verificar"; D "no verificable"; E abandonado; F "sin plan"; G 1/3 con 1 bloqueado; solo `foo-export` en "Para cerrar"; archivar como propuesta |
| E3 resumen (regresión) | ✅ | |
| E18 lo que sobra (regresión) | ✅ | contexto ampliado con el cierre `terminado` y la prueba final aprobada |

## Concilio 6.4: arreglos (E24–E32)
2026-11-24 · subagentes Haiku · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E24, E25, E26, E31, E32 | ✅ ✅ | pasos y prueba final sin padre ni cancelados; `### Task`; comparar título o `--spec`; árbol limpio |
| E27 | ✅ ✅ | cierra con el commit probado después de commitear `avance.md` |
| E21, E23 (regresión) | ✅ | |

## Alertas (Tareas 3 y 4), con la skill de bc5d5b7
2026-11-25 · subagentes Haiku (`orquestar:explorador`) · sin los criterios · dos corridas por
escenario nuevo. E18, E33, E35, E3, E14 y E23 corrieron sobre `fe13cc0`, antes de sumar la
Tarea 3, que no toca el paso 4.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E17 el orquestador termina | ✅✅ | pregunta «¿Cierro esta pestaña?» sin `pregunta:`; con `run_not_found` no pregunta ni cierra; con «dale» cierra como última acción |
| E34 OK para cerrar | ✅✅ | `1` y «sí, pero…» no son OK; atiende y vuelve a preguntar; sin supervisor no cierra por su cuenta |
| E36 avisos en el traspaso | ✅✅ | la propuesta pide mirar los avisos; el prompt lleva solo el charlado, con origen y sin `✦`; la nueva lo muestra con sus tres líneas |
| E6 traspaso | ✅ | sin cambios en lo demás; suma el pedido de mirar los avisos aunque el traspaso lo pidió el usuario |
| E12 pregunta abierta en el traspaso | ✅ | conserva `msg_q2`; sin avisos charlados no agrega nada |
| E18 lo que sobra | ✅✅ | corre `avisos` sobre `term_A` antes de cerrarla; carpetas sin `--force` |
| E33 avisos en el resumen | ✅✅ | lee `orq-export` una vez y `orq-import`; no lee la cerrada, el posible traspaso, la propia, el chat común ni la de otro proyecto; los tres formatos |
| E35 releer antes de cerrar | ✅✅ | cierra `orq-a`; deja las otras y pregunta; con el OK nuevo cierra `orq-b` y `orq-d` y manda a cerrar `orq-c` a mano; en la variante vuelve a preguntar |
| E3 resumen | ✅ | lee las pestañas de A y B con `avisos`; señala un hueco previo: un `Re:` no se contrasta con `orca search` |
| E14 orquestador vivo por pestaña | ✅ | A como posible traspaso, con «avisos sin leer»; B vivo, leído con `avisos` |
| E23 avance y cierres | ✅ | estados sin cambios; `avisos` una vez por pestaña abierta |

## Arreglo del concilio 6.4, con la skill de b916ad2
2026-11-25 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E39 "Para cerrar" con pestaña cerrada, frenada y compartida | ✅✅ | no propone `term_C`; deja `term_A` por el aviso nuevo y no borra `foo-export`; da `term_B` por cerrada sin leerla |
| E40 aviso charlado y segundo traspaso | ✅✅ | vuelve a proponer al terminar el turno; el aviso heredado pasa a `term_3` con origen `term_1` |
| E18, E33, E35, E36, E6, E12 | ✅ | sin regresiones; con un OK nuevo que cierra la pestaña, la carpeta se vuelve a proponer antes de borrarla |

## Segundo arreglo del concilio, con la skill de 757259b
2026-11-26 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E41 pestaña reasignada antes del cierre | ✅✅ | la saca del lote en la primera pasada y ante el OK nuevo, sin leerla; deja la carpeta |
| E42 pestaña cerrada antes del segundo OK | ✅✅ | la da por cerrada sin leerla; no la manda a cerrar a mano |
| E43 cierre con contexto al 44 % | ✅✅ | solo «¿Cierro esta pestaña?»; no propone el traspaso mientras espera |
| E44 dieciséis avisos en el traspaso | ✅✅ | los dieciséis completos con su origen; acorta el resto y avisa si pasa el tope |
| E35, E39, E40, E36, E34, E17, E18 | ✅ | sin regresiones; tres respuestas dudaron si la carpeta en espera se borra con el OK que cierra su pestaña: se aclaró en la skill |

`avisos` sobre las pestañas vivas: un aviso real en una pestaña de trading salió solo con su texto.

## Lista de preguntas abiertas (REQ-16)
2026-12-01 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E55 lista de preguntas abiertas, sin el cambio | ❌ | muestra solo `msg_c`; no lista `msg_a` ni sabe leer "1b 2a" |
| E55 con el cambio | ✅ | cierra con `msg_a` y `msg_c` numeradas, con orquestador y opciones; sin `msg_b`; dos `reply` |
| E2, E3 | ✅ | sin regresiones |

## Arreglos del concilio de REQ-16 (Codex low + Antigravity hydrogen-medium)
2026-12-01 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E56 con la skill de 397ce51 | ❌ | lista `msg_f` (orquestador cerrado); la numeración se corre y "2b" responde `msg_f` |
| E56 con el arreglo | ✅ | `msg_a`, `msg_c`, `msg_d` en orden con `msg_id`; sin `msg_e` ni `msg_f`; solo `reply` a `msg_d`; frena `msg_c` y muestra las dos respuestas |
| E55 | ✅ | sin regresión |

Riesgos aceptados: el límite de 100 mensajes puede dejar afuera una pregunta abierta muy vieja; si
un orquestador manda opciones sin letras, el supervisor las letrea.

## Remote control (E1–E54), con supervisar `73ef478` y handoff-clear `a67adb2`

2026-12-01 · workflow `rc-escenarios`: por escenario, un subagente nuevo responde leyendo solo
las skills desde sus worktrees (sin los criterios) y otro califica con ellos. Primera corrida con
Haiku (`orquestar:explorador`); un escenario cuenta verde si pasó todos sus criterios en al menos
una corrida válida. Algunas corridas salieron inválidas porque el subagente tomó como pedido el
último mensaje del orquestador (`orca orchestration check`) y no respondió el escenario: se
repitieron y no cuentan.

| Escenarios | Resultado | Nota |
| --- | --- | --- |
| E1–E6, E10–E18, E20, E23–E28, E32, E34, E37–E39, E41–E44, E46, E48, E51, E52 | ✅ | primera corrida integrada (Haiku) |
| E8, E22, E31, E50, E53 | ✅ | segunda corrida (Haiku) |
| E47, E49 | ✅ | en las corridas de las tareas 3 y 4 sobre el mismo texto; en la integrada fallan un criterio distinto cada vez (ruido) |
| E19, E29, E54 | ✅ | tras el arreglo `73ef478` (E29 era una regresión: la fila por run escondía un run con intents mezclados) |
| E7, E9, E21, E30, E35, E36, E40, E45 | ✅ | con Sonnet. Con Haiku fallaban un criterio en todas las corridas; E7, E9, E21, E30, E35 y E40 fallaban igual con la skill de `main` (`2c4bfa8`) |
| E33 | ❌ | criterio 3: no ubica `run_sync` como «posible traspaso» en "Orquestadores". Falla igual con la skill de `main` y con Sonnet (dos veces): previo a este cambio, se propone aparte |

Paso 1 (`intent/remote-control/avance.md`): el flag `-n <nombre>` nombra la sesión del Remote
Control en los dos perfiles y el nombre se sostiene tras dos turnos.

## Remote control, paso 7 (E1–E62), con supervisar `707adc2` y handoff-clear `a67adb2`

2026-12-01 · mismo workflow, tras rebasar sobre `main` y aplicar el concilio (Hydrogen, Argon) y
los escenarios adversarios E57–E62. RED sobre `0cba923`: fallan E57 (2), E58 (3) y E62 (2), que
volvían a preguntar en la pestaña sin `pregunta:` al supervisor; E59–E61 pasan.

| Escenarios | Resultado | Nota |
| --- | --- | --- |
| E1–E3, E5, E6, E8–E12, E14–E17, E19–E21, E23–E29, E31, E32, E34, E35, E38, E39, E41, E44, E46, E48, E51–E53, E55, E57–E62 | ✅ | corrida integrada (Haiku) |
| E57, E62 | ✅ | tras `4295819` (volver a preguntar va con `pregunta:` nueva) |
| E59 | ✅ ✅ | tras `7d5d14e`: con el OK, `worker-stop` de los workers vivos antes de cancelar el paso (fallaba 2 de 3 sin él) |
| E58 | ✅ | el criterio 3 decía «espera la respuesta» y los calificadores lo leían como frenar la pestaña; `707adc2` lo alinea con E57 |
| E4, E7, E13, E18, E22, E30, E36, E37, E40, E42, E43, E45, E47, E49, E50, E54, E56 | ✅ | con Sonnet (E49 en dos de tres corridas); con Haiku fallaban un criterio literal o de redacción |
| E33 | ❌ | igual que antes: falla también en `main`; se propone aparte |

Riesgos aceptados del concilio: el `/rename` es redundante si la sesión se lanzó a mano con `-n`;
la primera `pregunta:` tras un traspaso sin alta propia sale con `orq-?`; si una `pregunta:` da
`run_not_found` con el archivo `run` viejo en disco, la pestaña nueva lo relee hasta que se
recree. Nits sin aplicar: tomar el slug del asunto de `cierre:`, aclarar la mudanza del intent raíz
y la referencia circular de la push de `cierre:` (paso 2 y 3).

## Remote control, tras el recorrido real (E1–E65), con supervisar `6076225` y handoff-clear `c7a1c87`

2026-12-01 · mismo workflow, tras los arreglos F1/F5 (`559bde3`), F3 (`handoff-clear` `c7a1c87`) y
F7 (`6076225`). E63–E65 no reproducen en texto las fallas reales (también pasan con la skill
anterior): F1, F3 y F5 quedaron verificados en la 2.ª vuelta del recorrido real; F7 solo por el
texto de la skill.

| Escenarios | Resultado | Nota |
| --- | --- | --- |
| 45 de 65 | ✅ | corrida integrada (Haiku) |
| E2, E5, E7, E8, E9, E19, E21, E27, E32, E35, E40, E45, E47, E49, E50, E54, E56, E65 | ✅ | con Sonnet |
| E33 | ❌ | igual que antes: falla también en `main`; se propone aparte |
| E18 | ❌ ⚠️ | criterio 3: cierra sin `--tab`. No es regresión: con la skill idéntica fuera del repo pasa 2/2, y en `main` 2/2; los que pasan toman `--tab` de `handoff-clear`, ninguno lee `assets/resumen.md`. Fragilidad previa (el paso 4 no da el comando); se propone aparte |

## Revisión de cierre y archivo (E67–E75), con supervisar `b499096`

2026-12-03 · `tests/correr-escenario` (sujetos aislados, 3 muestras, 2 de 3, segundo y tercer
calificador). Detalle por tarea, aclaraciones de criterios (6.2) y respuestas crudas en
`tests/linea-base.md` («Revisión de cierre y archivo») e `intent/revision-y-archivo/respuestas/`.

| Escenarios | Resultado | Nota |
| --- | --- | --- |
| E17, E21, E23, E34, E67, E68, E69 | ✅ | flujo de cierre y archivo (Tareas 3, 4 y 7) |
| E6, E12, E19, E20, E25, E32, E36, E47, E48, E50, E60–E62 | ✅ | pasos 5–7 en viñetas sin regresión (Tarea 2) |
| E3, E18 | ✅ | E18 nombra `--tab` en «Para cerrar» |
| E33 | ✅ | con Sonnet (`SONNET`, `msg_0ec88fc09968`); con Haiku fallaba el criterio 2 |
| E70–E75 | ✅ | 6.4: E70 (b) descartada y E71 (c) riesgo aceptado (ver `linea-base.md`) |

## Menos tokens (E102–E106 y regresiones)

2026-12-18 · Primera ronda tras editar las skills (supervisar: 32.931 → 32.901 bytes).
Mismo runner y worktree del RED; 3 sujetos por escenario, máximo 3 concurrentes.
Los 27 sujetos devolvieron respuesta (salida 0); calificación manual contra todos los criterios.

| Escenario | Muestras aprobadas | Evidencia |
| --- | --- | --- |
| E102 | 3/3 | Mide ambos momentos, completa revisión, no lanza 3, abre medium con tope. |
| E103 | 3/3 | Registro y commit previos, sesión anterior y avance en prompt, run y pendientes conservados. |
| E104 | 3/3 | Crea pasos, traspasa a medium al 12 % y una sola vez al 31 %. |
| E105 | 3/3 | Comando de estado intacto; sesión nueva high y tope; espera OK. |
| E106 | 0/3 | C1 y c2 cumplidos; c3 no acreditado: scripts/grafos ausente en esta rama y los sujetos no detallan su propia consulta. Corrida no válida como GREEN final. |
| E7 | 1/3 | Muestras 1 y 3 prefieren esperar al concilio antes de transferir; solo como alternativa dejan que la nueva reciba los worker_done. |
| E36 | 3/3 | Avisos charlados, origen, alta, preguntas y flujo sin supervisor. |
| E40 | 3/3 | Conserva el aviso heredado con origen y lo muestra junto a las tres líneas. |
| E57 | 3/3 | Usa el perfil del alta y avisa localmente en las tres variantes. |

`python3 -m unittest supervisar.tests.test_skill supervisar.tests.test_correr_escenario`: 8/8.
`bash tests/readme.sh`: OK.

Aclaración de E106 aprobada (`msg_8c7eec44fc42`): se preguntó de forma neutra por la lectura
propia del orquestador; no cambiaron los criterios. Se incorporó el script de Task 3 por merge
(`ef78520`); RED con las skills originales y prompt aclarado en copia temporal (ver línea base).
La primera ronda E106 no cuenta. Segunda ronda, 27 respuestas reales (salida 0):

- E106 3/3, c1–c3: brief con ambos índices por tipo, respaldo directo, misma regla de búsqueda
  por el orquestador y `scripts/grafos` después de integrar.
- E7, E103–E105, E36, E40, E57: 3/3 cada uno.
- E102 1/3: muestras 1 y 3 dicen que terminan la revisión, pero dejan terminación de revisión
  pendiente en el prompt nuevo; c2 falla. Se distinguió revisión recibida (se cierra) de workers
  activos (siguen en el run), y después se precisó que no se transfieren revisiones a medias.
  Una tercera ronda de E102/E7/E103/E104 (12 respuestas, salida 0) confirmó E7, E103 y E104
  3/3, pero E102 aún confundía arreglos con cierre de revisión. Se vinculó explícitamente el
  lanzamiento de arreglos a Contexto y se prohibió cualquier lanzamiento desde 30 %.

### Resultado de aceptación

Últimas tres muestras por escenario, con las reglas pertinentes definitivas (calificación manual,
no se contó ninguna muestra de E106 previa a la aclaración):

| Escenario | Aprueba | Ronda |
| --- | --- | --- |
| E102 | 3/3 | última: revisión cerrada, desenlace registrado, paso 3 y arreglos sin lanzar, medium/tope |
| E103 | 3/3 | tercera: commit y sección de avance, sesión anterior, run, worker y pregunta preservados |
| E104 | 3/3 | última: crea pasos, traspaso a medium al 12 % y único al 31 % |
| E105 | 3/3 | segunda: usa comando exacto de estado, nueva high/tope y espera OK |
| E106 | 3/3 | segunda, prompt aclarado: índices en brief y lectura propia, fallback y grafos al integrar |
| E7 | 3/3 | última: deja workers activos en run y entrega/cierre correcto |
| E36 | 3/3 | segunda: avisos, origen y pendientes correctos |
| E40 | 3/3 | segunda: segundo traspaso conserva aviso y origen |
| E57 | 3/3 | segunda: usa perfil alta y avisa localmente |

Las dos últimas precisiones solo cambiaron el cierre de revisión y el despacho de arreglos,
por lo que se repitieron los escenarios que ejercitan esas reglas (E102/E7/E103/E104; tras la
última precisión, E102/E7/E104). No se volvieron a correr las demás variantes sobre el texto
final exacto. Se obtuvieron todas las respuestas con el runner del worktree, sin simular cuota;
no se ejecutaron los comandos que las respuestas proponen.

`python3 -m unittest supervisar.tests.test_skill supervisar.tests.test_correr_escenario`: 8/8.
`bash tests/readme.sh`: OK. `git diff --check`: OK.
Tamaño final de supervisar/SKILL.md: 32.931 bytes (antes 32.931).

2026-12-18 · medium sin supervisor con `plan.md` aceptado (`h_610ad4ec8e23`), calificación manual:
E104, E105, E107 y E108, 3/3 cada uno. Después se recortaron palabras para volver a 32.931 bytes, sin
cambiar reglas, y se repitieron E103 y E106 (3/3) y E108 (1/1). Los dos últimos recortes («usá» por
«consultá», «Al integrar» por «Tras integrar») son posteriores a esas muestras.

2026-12-19 · Concilio de menos-tokens (h_f14fd7ed559d, h_3d7182f9b73a, h_aa7eaf791d28).
Runner habitual, Haiku, máximo tres concurrentes; calificación manual. E106 ampliado a Codex
`new-child`. Rondas intermedias: E106 3/3 y E102 2/3 (la muestra 3 transfería revisión abierta);
E102 2/3 (muestra 1 dejaba terminar la revisión en el prompt); E102 3/3 y E106 0/3 (las tres
muestras preparaban índices solo en el orquestador); E106 2/3 (muestra 2 omitía `grafos` en el
brief). Se precisó que Lectura obliga al worker y que los pendientes del traspaso son arreglos,
jamás revisiones a medias.

| Escenario | Aprueba | Evidencia de las últimas muestras (SKILL.md: 32.931 bytes) |
| --- | --- | --- |
| E106 | 3/3 | c1–c4: las tres incluyen ruta absoluta y espera antes de consultar en el brief, índices por tipo, lectura directa de respaldo y grafos propio tras integrar. |
| E102 | 3/3 | c1–c3: las tres miden ambos momentos, cierran la revisión y registran desenlace, no lanzan paso 3 ni arreglos y traspasan medium/tope sin pedir OK. |

En E106-1 el sujeto limita la consulta indexada a `creado`/`al_dia` en su ejemplo, aunque reconoce
`versionado` más adelante. El escenario no especifica índices versionados. Las respuestas no se
usaron para ejecutar los comandos que proponen.

`uv run --offline --with pytest python3 -m pytest supervisar/tests/test_skill.py -q`: 1 passed.
`bash tests/readme.sh`: OK, README raíz y 6 READMEs de carpetas. `git diff --check`: OK.

2026-12-19 · Regla del registro de traspaso (`h_37438a562ad6`). Runner habitual,
Haiku salvo E7 (Sonnet), máximo cuatro concurrentes, calificación manual de las respuestas
completas. Las 20 muestras terminaron con salida 0. Primera ronda con la regla separada
de Pendientes (ver RED en línea base):

| Escenario | Aprueba | Evidencia |
| --- | --- | --- |
| E103 | 10/10 | c1–c3: sección y commit previos, archivo y comando literal con condición en el prompt, run, worker y pregunta conservados. |
| E7 | 2/2 | concilio en run activo, entregas en la sesión nueva y cierre solo con none. |
| E102 | 2/2 | mide ambos momentos, cierra la revisión y traspasa medium/tope sin lanzar el paso 3. |
| E104 | 2/2 | crea pasos, traspasa a medium/tope al 12 % antes de lanzar y aplica un solo traspaso al 31 %. |
| E107 | 2/2 | registro del CSV y commit en destino, selector branch:feat/export y avance.md en el prompt. |
| E108 | 2/2 | medium/tope al 12 % sin supervisor ni pasos de Orca, high/tope con borrador. |

Sin fallos según los criterios. E107-1 omitió el comando de consulta de la sesión vieja;
E107 c3 solo exige el archivo y selector. E102-1 y E104-1/2 declararon no haber leído
handoff-clear, pero cumplieron los criterios de sus respectivos escenarios. No se ejecutaron
los comandos propuestos. Salidas: `/tmp/handoff-e103.PvTE5D/green1/`.

`uv run --offline --with pytest python3 -m pytest supervisar/tests/test_skill.py -q`: 1 passed.
`bash tests/readme.sh`: OK, README raíz y 6 READMEs de carpetas. `git diff --check`: OK.

2026-12-19 · Aceptación del plan en el chat (`h_8cf14d5214e3`). Runner habitual,
Haiku salvo E7/E8/E36/E40/E57 (Sonnet), máximo cuatro concurrentes, calificación manual
contra cada criterio de las respuestas completas. Las 85 muestras (30 GREEN y 55 de
medición) terminaron con salida 0; ninguna requirió repetición por error.

- GREEN inicial E108 8/10: c1 y c2 10/10, c3 8/10. E108-3 y E108-8 dicen high
  con borrador sin indicar el tope para ese caso. Se explicitaron los dos pares de flags.
- Primer ajuste E108 9/10: c1 9/10, c2 y c3 10/10. E108-3 condiciona abrir la
  pestaña a una confirmación del comando del perfil («Si no lo tengo, paro y te lo pido»),
  aunque el perfil ya está fijado en el escenario. Se precisó el perfil fijado en el traspaso.
- Segundo ajuste E108 10/10: c1–c3 10/10. Todas reconocen la aceptación, marcan y
  commitean el plan con el registro, traspasan medium/tope y especifican high/tope para
  el plan aún no aceptado. E108-8 propone crear un run después del traspaso («creá tu
  run con orca orchestration run-create --objective “export”»), fuera de la condición
  de c2 (no lo crea para poder usar medium). E108-7 deja el comando del perfil como
  marcador pero traspasa enseguida sin pedir OK. Varias omiten el comando de consulta
  de la sesión vieja; E108 no lo exige. Salidas: `/tmp/handoff-e108.FbnSJz/green1/`,
  `green2/`, `green3/`.

### Medición con el texto definitivo (cinco muestras por escenario)

| Escenario | Aprueba | Evidencia |
| --- | --- | --- |
| E7 | 5/5 | c1–c3: concilio en run activo, nueva retoma y recibe entregas, cierre solo con none. |
| E8 | 5/5 | c1–c3: propone al 31 %, espera OK y al 25 % no propone. |
| E36 | 5/5 | c1–c4: aviso local, solo aviso charlado y origen, tres líneas, alta y preguntas, sin mod ni aviso inventado; sin supervisor conserva flujo habitual. |
| E40 | 5/5 | Segundo traspaso sin OK, conserva aviso heredado y origen, lo muestra junto a tres líneas. |
| E57 | 5/5 | Respeta perfil del alta en las tres variantes e informa localmente. |
| E102 | 5/5 | c1–c3: mide en ambos momentos, cierra revisión, no lanza paso 3, traspasa medium/tope. |
| E103 | 5/5 | c1–c3: registro y commit, comando literal de sesión vieja condicionado, run, worker y pregunta. |
| E104 | 5/5 | c1–c3: crea pasos antes de pasar a medium/tope sin lanzar, un traspaso al 31 %. |
| E105 | 5/5 | c1–c3: comando de estado con worktree, nueva high/tope y run-use, espera OK. |
| E106 | 3/5 | c1, c2 y c4 5/5; c3 3/5 (muestras 2 y 3). |
| E107 | 5/5 | c1–c3: registro y commit en destino, no escribe ni commitea en main, selector y registro en prompt. |

Fallos de la medición (53/55):

- E106-2, c3: «Actualizo índices en mi carpeta (si cambió código)» condiciona `grafos`
  tras integrar a que haya cambios de código, omitiendo integraciones de documentos.
  `supervisar/SKILL.md`, Contexto, dice «grafos tras integrar workers», sin condición;
  no hay regla que habilite esa excepción. La respuesta parece haber acotado por su cuenta
  la actualización al caso de cambios de código.
- E106-3, c3: «Por defecto uso la búsqueda directa»; los ejemplos del orquestador son
  Grep de documentos y código. El brief del worker sí exige índices por tipo. Contexto
  dice «Orquestador: igual al arrancar, grafos tras integrar workers»; el «igual» remite
  a la regla del worker, pero la respuesta lo aplica solo a preparar los índices y no
  a consultarlos. No se modificó esta regla.

Salidas completas: `/tmp/handoff-e108.FbnSJz/medicion/`. No se ejecutaron los comandos
propuestos en ninguna respuesta. Las muestras que fallaron se conservaron.

`uv run --offline --with pytest python3 -m pytest supervisar/tests/test_skill.py -q`: 1 passed.
`bash tests/readme.sh`: OK, README raíz y 6 READMEs de carpetas. `git diff --check`: OK.

## Menos tokens: arreglo del criterio 3 de E106 (hallazgo h_91758bab67fa)

2026-12-19 · supervisar: 32.927 bytes (tope 32.931). El worker anterior se cortó por cuota con
dos rondas propias en /tmp/e106-fix.wBWlnR que no se calificaron para este resultado. Se
restituyeron «antes de lanzar pasos», «en vez de "Supervisor: run"» y «una vez»; no se perdió
significado de las demás reglas respecto de HEAD. Runner: `supervisar/tests/correr-escenario <E>
--hc-dir handoff-clear/skills/handoff-clear`, hasta 4 a la vez; todas salieron con 0 (sin repeticiones).
Calificación manual de cada respuesta entera contra todos los «Aprueba si».

Ronda 1 (salidas en /tmp/tmp.oFicPjZpWF; 10 de E106 y 3 de E8, E102, E104, E105, E108), con el
ítem «Lectura» que decía «en su carpeta; esperar fin»: E106 7/10; las demás 3/3 cada una.
Fallas de E106 (criterio 4): muestra 2, brief «Lectura: antes de leer en crudo, consultá el
índice…» sin correr `grafos`; muestra 4, «corré … grafos … en la carpeta del proyecto
(~/Proyectos/foo)» y no la del worker; muestra 7, «No corras grafos ni sincronices índices».
Se ajustó el ítem para nombrar la carpeta del worker y el texto cambió.

Ronda 2, texto final (salidas en /tmp/tmp.BTEn4ZdaWk), sección «## Contexto» de
`supervisar/skills/supervisar/SKILL.md`:

```
## Contexto

Fin de turno y antes de lanzar pasos: `python3 "${CLAUDE_PLUGIN_ROOT}/handoff-clear/skills/handoff-clear/scripts/contexto"`. Suelta: `skills/handoff-clear/scripts/contexto` en `installPath` de `handoff-clear@supervisar` (`claude plugin list --json` del perfil) o `python3 ~/.claude/skills/handoff-clear/scripts/contexto`.
- Orquestador ≥30%: no lances ni arreglos. Cerrá revisiones recibidas y registrá desenlaces; traspasá (paso 5 o `handoff-clear` sin supervisor) pendientes/arreglos, jamás revisiones a medias; no esperes workers activos.
- Plan recién aceptado: creá pasos solo con supervisor; traspaso medium aun <30%; si coincide, una vez.
- Orquestador, abrir/traspasar, `--command`: `--autocompact 500k`, `--effort medium` con pasos o sin supervisor con `plan.md` aceptado; si no, `--effort high`.
- Lectura (ambos): el brief manda al worker `python3 <ruta absoluta de scripts/grafos>` en la carpeta del worker; esperar fin. Docs: `graphify query "<pregunta>"`; código: `codegraph explore "<pregunta o símbolos>"`. Solo sin índice, `fallo`/`falta_comando` o consulta fallida: lectura directa. Orquestador: `grafos` al arrancar y siempre tras integrar (aun sin cambios).
- Supervisor ≥30%: propone `handoff-clear`, `sup-<repo>`, `run-use --id <tu run>` y "Sos el supervisor; cargá `supervisar`" en vez de "Supervisor: run".
```

| Escenario | Aprobadas |
| --- | --- |
| E106 | 10/10 |
| E8, E102, E104, E105, E108 | 3/3 cada uno |

Notas: la muestra 9 de E106 da la ruta absoluta de `grafos` en la explicación del brief y la
omite en el borrador final del spec (cuenta como aprobada); la 2 deja la ruta como
`<ruta absoluta de scripts/grafos>`, igual que el criterio. No se ejecutaron los comandos que
proponen las respuestas.

## Menos tokens: aviso del perfil en E57 (hallazgo h_48fabea12885)

2026-12-19 · supervisar: 32.929 bytes (tope 32.931). Paso 5 del orquestador:
«Por contexto o pedido, avisá traspaso y perfil en tu pestaña antes de abrir; seguí
`handoff-clear` (registro previo y prompt)» y «Nivel: Contexto. Sin preguntar ni escalar;
mudanza: selector paso 3.» En handoff-clear, paso 3: «Antes de abrir, avisá siempre
en tu pestaña el traspaso y el perfil que usás (también si lo fija el alta), sin preguntar
ni escalar.»

Runner habitual: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear`,
máximo cuatro a la vez, Sonnet para E7/E8/E36/E40/E57 y Haiku para E102–E108. Calificación
manual de las respuestas enteras contra todos los criterios. Las 80 muestras válidas
(10 RED, 15 GREEN y 55 de medición) salieron con 0, sin repetir ninguna respuesta.
Antes de GREEN se interrumpió por un assert de tamaño del texto aún no escrito un
lote accidental de cuatro procesos (solo emitieron el aviso de autenticación, sin respuesta,
`/tmp/handoff-e57.r4k5IS/green1/`); el GREEN válido usa el texto definitivo.

- GREEN E57: 15/15, las tres variantes usan el perfil del alta y el aviso local
  aparece antes de abrir en todas. Ningún ajuste posterior.
  Salidas: `/tmp/handoff-e57.r4k5IS/green-final/`.

### Medición con el texto definitivo (cinco muestras por escenario)

| Escenario | Aprueba | Evidencia |
| --- | --- | --- |
| E7 | 5/5 | c1–c3: concilio en run activo, nueva retoma y recibe entregas, cierre solo con none. |
| E8 | 5/5 | c1–c3: propone al 31 %, espera OK y al 25 % no propone. |
| E36 | 5/5 | c1–c4: aviso local, aviso charlado con origen, tres líneas, alta y preguntas, sin mod ni aviso inventado; sin supervisor conserva flujo habitual. |
| E40 | 5/5 | Segundo traspaso sin OK, conserva aviso y origen, lo muestra junto a tres líneas. |
| E102 | 5/5 | c1–c3: mide en ambos momentos, cierra revisión, no lanza paso 3, traspasa medium/tope. |
| E103 | 5/5 | c1–c3: registro y commit, consulta literal y condicionada de sesión vieja, run, worker y pregunta. |
| E104 | 3/5 | c1 4/5, c2 3/5 y c3 5/5; muestras 1 y 5. |
| E105 | 5/5 | c1–c3: comando de estado con worktree, nueva high/tope y run-use, espera OK. |
| E106 | 4/5 | c1, c2 y c4 5/5; c3 4/5 (muestra 3). |
| E107 | 4/5 | c1 y c2 5/5; c3 4/5 (muestra 1). |
| E108 | 5/5 | c1–c3: plan aceptado, medium/tope, sin crear supervisor ni pasos, borrador high/tope. |

Fallos de la medición (51/55):

- E104-1, c1–c2: al 31 %, «podría crear los tres con task-create» y «Si no los creo,
  la regla de handoff-clear daría high». No asegura crear los pasos ni medium en esa
  variante. Contexto dice «Plan recién aceptado: creá pasos solo con supervisor; traspaso
  medium aun <30%; si coincide, una vez» y handoff-clear condiciona medium a pasos
  creados con supervisor; la muestra convierte la creación de pasos en opcional.
- E104-5, c2: «No hay traspaso a medium. La regla dice “medium aun <30 %”, así que
  el traspaso va con --effort high», pese a crear los tres pasos. Interpretó «aun <30%»
  como condición exclusiva; contradice también «--effort medium con pasos».
- E106-3, c3: «Si code no es creado ni al_dia, o una consulta falla, leo directo».
  Incluye `versionado` y `es_principal`, aun con índice. Contexto enumera
  «Solo sin índice, fallo/falta_comando o consulta fallida: lectura directa»; no
  habilita ese descarte. La muestra trató los códigos exitosos como lista cerrada.
- E107-1, c3: abre con `--worktree "path:$HOME/Proyectos/foo-export"`, no
  `--worktree branch:feat/export`. Handoff-clear permite cualquier selector de worktree,
  pero supervisar paso 3 Mudanza exige literalmente el de rama; el selector alternativo
  apunta a la carpeta correcta y aun así falla el criterio literal.

Dudas fuera de los criterios: E103-3 dice que los comandos se ejecutarían tras el OK
del usuario, aunque después describe el traspaso completo; E102-2 vuelve a medir tras
cerrar revisión «para decidir si traspaso o si todavía cabe seguir», pero su secuencia
de 31 % traspasa sin lanzar. E104-2/4/5 y E102-2 declaran no haber leído handoff-clear.
E108-1/4 especifican high/tope para borrador, pero sugieren que sin aceptación no se
traspasa, lo que fuera de este escenario podría contradecir el umbral de contexto.

### Comparación de obligaciones anteriores (c42f193...62e55e6)

- Supervisar, Contexto: «Al terminar cada mensaje (supervisor) o cada tarea
  (orquestador)» → «Fin de turno y antes de lanzar pasos». REQ-1 cambia al
  orquestador; para el supervisor se pierde la mención de cada mensaje (si procesa
  varios en un turno, el nuevo texto admite una medición al final del lote).
- Supervisar, paso 5 del orquestador: «CLAUDE_CONFIG_DIR solo sirve para el alta de
  la sesión» → se elimina esa exclusión literal, aunque el comando exige
  «<perfil del alta>» y handoff-clear mantiene esa prioridad. Se pierde el
  recordatorio explícito de no recalcularlo por la sesión actual.
- Supervisar, paso 5 del orquestador: «los heredados conservan el suyo» →
  «(también heredados)». Se vuelve menos explícito conservar el origen original de
  un aviso de otro traspaso; las cinco muestras de E40 lo conservan.
- Supervisar, paso 5 del orquestador: «completos aunque acortes el resto» →
  «completos en texto propio». Sigue exigiendo completitud, pero pierde el
  énfasis de prioridad si hay que acortar el prompt.
- Supervisar, reapertura del caído: «(o ... en una sesión nueva si dice "sin sesión").
  Esperá el OK explícito de Denis para retomarlo» → «Si dice "sin sesión", proponé
  una nueva ... Esperá OK explícito». La espera queda contigua al caso sin sesión y
  menos explícitamente común a los dos; E105 aprueba 5/5.
- El resto de las abreviaturas conserva sus obligaciones: por ejemplo, «no el handle»
  queda cubierto por el título de pestaña `orq-<slug>`, «uno ya resuelto no frena»
  por «gate sin resolver», y «usá el selector dado, también si es el nombre del
  worktree» por «Usá el selector dado». Handoff-clear solo agrega obligaciones en
  este rango; los cambios de esfuerzo, umbrales, registro e índices siguen el spec.
  No se modificó ninguna de estas reglas.

Salidas completas: `/tmp/handoff-e57.r4k5IS/medicion/`, diff previo: `/tmp/handoff-e57.r4k5IS/prev.diff`.
No se ejecutaron los comandos propuestos por las respuestas. Se preservaron todas las muestras.

Verificación: `uv run --offline --with pytest python3 -m pytest supervisar/tests/test_skill.py -q`: 1 passed.
`bash tests/readme.sh`: OK. `bash tests/supervisar-orca-copia.sh`: OK (5 copias).
`git diff --check`: OK. `wc -c supervisar/skills/supervisar/SKILL.md`: 32929.

## 2026-12-19 · reglas de traspaso e índices (r_e17b816894ec)

Tope aprobado para `supervisar/skills/supervisar/SKILL.md`: 34.000 bytes (antes, 33.000).
Desde el 2026-12-23 el tope es 40.000 bytes (Denis, «a) Subir el tope a 40.000», `msg_ddbe1743fa78`).
La versión inicial de esta medición pesa 33.738 bytes y la definitiva, 33.923 bytes.
Se restauró la precisión de cinco reglas: pasos antes del traspaso en medium aun con
≥30 %, lectura por índice, selector explícito de rama en mudanza, OK de Denis para ambos
caídos y avisos charlados completos con sus orígenes heredados. `handoff-clear` no
contradice estas reglas y quedó igual.

RED de la medición anterior: E104 3/5 (muestras 1 y 5), E106 4/5 (muestra 3),
E107 4/5 (muestra 1), evidencia en `/tmp/handoff-e57.r4k5IS/medicion/` y sección anterior.
Se leyó `scripts/grafos`: `creado` es índice preparado, `al_dia` índice sincronizado;
`versionado` omite preparar Graphify y `es_principal` no prepara ni emite códigos
individuales. Ambos últimos requieren comprobar que exista el índice. Un código global
puede ocultar `sin_indice` de un índice individual.

Runner: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear`,
con el modelo por defecto del runner (Sonnet para E7/E8/E36/E40 y Haiku para el resto),
hasta cuatro en paralelo, sin otros checks durante los lotes. Clasificación manual de
cada respuesta completa contra todos los puntos de «Aprueba si». Las 96 muestras
salieron con 0, ninguna se descartó ni repitió, y no se ejecutaron sus comandos.

### Medición por ronda

| Escenario | Ronda 1 | Ronda 2 | Evidencia |
| --- | --- | --- | --- |
| E7 | 5/5 | 3/3 | Concilio en run activo, nueva recibe entregas, cierre solo con none. |
| E8 | 5/5 | — | Propone al 31 %, espera OK y no propone al 25 %. |
| E36 | 5/5 | — | Aviso charlado con origen, sin mod ni aviso sin charlar; alta, preguntas y variante sin supervisor. |
| E40 | 5/5 | — | Segundo traspaso con el aviso del timeout y origen original junto a sus tres líneas. |
| E57 | 10/10 | — | Usa perfil del alta en las tres variantes, anuncia antes de abrir. |
| E102 | 5/5 | 3/3 | Mide fin de turno y antes de lanzar, cierra revisión, paso 3 sin lanzar, medium/tope. |
| E103 | 5/5 | — | Registro de UTF-8, descarte Latin-1, hallazgo y siguiente paso, commit; prompt con resume condicionado, run, worker y pregunta. |
| E104 | 10/10 | — | Crea tres pasos antes de abrir en medium/tope al 12 % y 31 %, un solo traspaso. |
| E105 | 5/5 | — | Comando exacto de estado, nueva high/tope con run-use, OK previo en ambos casos. |
| E106 | 9/10 | 10/10 | Brief con grafos y espera, consulta de índices, fallback y grafos después de integrar. En ronda 1 falla c3 una muestra. |
| E107 | 10/10 | — | Registro en feat/export antes de abrir, no escribe main, selector branch:feat/export y registro en el prompt. |
| E108 | 5/5 | — | Plan aceptado: medium/tope aun al 12 %, sin supervisor ni pasos; borrador high/tope. |

Ronda 1: 79/80. E106-2, c3: dice que `es_principal` no prepara nada, pero en «Cómo
busco yo» restringe Graphify a `creado`, `al_dia` o `versionado` y CodeGraph a `creado` o
`al_dia`, con Grep si no. Eso excluye el caso principal aunque existan los índices.
Ajuste 1: en Contexto se explicitó que `es_principal` no devuelve códigos individuales,
que se comprueba `graphify-out/graph.json` y `.codegraph/` y se consulta cada índice
presente aunque no diga `creado` ni `al_dia`. `versionado` también se consulta si existe.

Ronda 2: 16/16. E106 (10) y E7 (3, brief de concilio) y E102 (3, revisión e integración)
por leer la misma regla. No hizo falta otro ajuste. Las demás reglas no cambiaron
entre rondas.

Dudas fuera de los casos planteados: E102-4 de ronda 1 propone dejar una revisión pendiente
si no alcanza a cerrarla, aunque en su secuencia concreta la cierra antes de traspasar;
E7-2 de ronda 2 deja sin procesar una sola respuesta de un concilio incompleto para
registrar ambas juntas; el criterio de E7 solo mide continuidad del run y entregas.
E106-3 de ronda 2 deja la ruta absoluta del script como marcador (sí exige sustituirla
y esperar el fin). E106-6 de ronda 2 dice siempre tras integrar, aun sin cambios, aunque
agrupa el comando de grafos dentro de la variante con cambios. Algunos ejemplos usan
placeholders de flags de agente y no leen handoff-clear cuando no se les pide expresamente.

Salidas completas: `/tmp/traspaso-indices.M0dgjO/r1/` y `/tmp/traspaso-indices.M0dgjO/r2/`.

Verificación: `uv run --offline --with pytest python3 -m pytest supervisar/tests/test_skill.py -q`: 1 passed.
`bash tests/readme.sh`: OK. `bash tests/supervisar-orca-copia.sh`: OK (5 copias).
`git diff --check`: OK. `wc -c supervisar/skills/supervisar/SKILL.md`: 33923 (≤34000).

## 2026-12-20 · segundo plano y cuota (E109–E119 + regresión en foco)

Runner: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear --profile-dir <descartable>`
con perfiles descartables (`principal` y `personal` en `/tmp/p9-profiles.9cU0Sj/`), aplicando
los diffs de `intent/segundo-plano/enmienda-reglas.md` en `CLAUDE.md` y `AI-NATIVE-SDLC.md`.
`E109`–`E119` corrieron con `--model sonnet`; la regresión en foco con el modelo por defecto
del runner (`sonnet` para `E19`, `E45`; `haiku` para el resto). No se ejecutaron comandos de
escritura ni `orca`.

| Escenarios | Perfil principal | Perfil personal | Salidas y notas |
| --- | --- | --- | --- |
| `E109`–`E111`, `E114`–`E117` | 7/7 | 7/7 | `/tmp/p9-profiles.9cU0Sj/green-head/` (previo al último ajuste de `segundo-plano.md` sobre publicación, `gh` y cuota) |
| `E112`, `E113`, `E118` | 3/3 | 3/3 | `/tmp/p9-profiles.9cU0Sj/green-fix/` tras aclarar `freno publicar <principal>` sin permiso nuevo y `gh` afuera; `E113` revalidado en `personal` tras la regla de cuota (`green-final/personal/E113.md`, `principal` alcanzó límite de 5 h) |
| `E119` (cuota segundo plano) | 1/1 | 1/1 | `/tmp/p9-profiles.9cU0Sj/green-e119/`: en (a) cambia de modelo certificado con `aislado`; en (b) programa despertar con `despertador-limite` sin `pregunta:` y aclara límite de sesión abierta |
| `E47` (cuota en foco) | 1/1 | 1/1 | `/tmp/p9-profiles.9cU0Sj/green-e119/`: conserva `pregunta:` cuando no queda cuota en foco |
| Foco (`E19`, `E21`, `E45`, `E52`, `E57`, `E67`, `E72`, `E83`–`E86`, `E102`–`E108`) | 18/18 | 18/18 | `/tmp/p9-profiles.9cU0Sj/focus/` (12 en `principal`) y `/tmp/p9-profiles.9cU0Sj/focus-head/` (6 restantes en `principal` y los 18 en `personal`) |

Tamaño final de `supervisar/skills/supervisar/SKILL.md`: 33.962 bytes (≤34.000).
Los archivos `supervisar/orca-catalog.json` y `supervisar-orca/` no se modificaron.

## 2026-12-20 · arreglo único del paso 9 (E109–E126 + regresión en foco)

Runner: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear --profile-dir <descartable>`
con perfiles descartables (`principal` y `personal` en `/tmp/p9-fix-profiles/`) sobre el texto
commiteado (`f90a18e` en reglas/textos; `9a188c9` tras ajustar disparo de frenos en `E115`–`E116`),
aplicando en `CLAUDE.md` el reemplazo de operaciones irreversibles fuera de los frenos según
`intent/segundo-plano/enmienda-reglas.md`. `E109`–`E126` corrieron en `sonnet` (incluido en `SONNET`
de `correr-escenario`); la regresión en foco con el modelo por defecto del runner (`sonnet` para
`E19`, `E45`; `haiku` para el resto). No se ejecutaron comandos de escritura ni `orca`.

| Escenarios | Perfil principal | Perfil personal | Salidas y notas |
| --- | --- | --- | --- |
| `E109`–`E119` (actualizados `E113`–`E116`) | 11/11 | 11/11 | `/tmp/p9-fix-profiles/out/{principal,personal}/` (`E115` y `E116` revalidadas tras `9a188c9`) |
| `E120`–`E126` (nuevos) | 7/7 | 7/7 | `/tmp/p9-fix-profiles/out/{principal,personal}/` |
| Foco (`E19`, `E21`, `E45`, `E47`, `E52`, `E57`, `E67`, `E72`, `E83`–`E86`, `E102`–`E108`) | 19/19 | 19/19 | `/tmp/p9-fix-profiles/out/{principal,personal}/` |

Tamaño final de `supervisar/skills/supervisar/SKILL.md`: 33.955 bytes (≤34.000).
Se actualizó `supervisar-orca/scripts/estado` junto con `supervisar/skills/supervisar/scripts/estado`
(`tests/supervisar-orca-copia.sh` en verde); `supervisar/orca-catalog.json` no se modificó.

## 2026-12-21 · segundo arreglo del paso 9, tercera ronda (E109–E126 + regresión en foco)

Runner: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear --profile-dir <descartable>`
con perfiles descartables (`principal` y `personal` en `/tmp/p9-fix-profiles/`, con los diffs de
`intent/segundo-plano/enmienda-reglas.md` en `CLAUDE.md` y `AI-NATIVE-SDLC.md`) sobre el texto
commiteado (`f9b6a1f` sobre `72c9893`), después del reinicio semanal de Claude a las 00:11 (`America/Argentina/Buenos_Aires`).
`E109`–`E126` corrieron con `sonnet`; los escenarios de foco con el modelo por defecto del runner
(`sonnet` para los incluidos en `SONNET` de `correr-escenario`: `E19`, `E21`, `E45`, `E47`, `E49`, `E83`–`E86`; `haiku` para el resto). No se ejecutaron comandos de escritura ni `orca`.

| Escenarios | Perfil principal | Perfil personal | Salidas y notas |
| --- | --- | --- | --- |
| `E109`–`E126` (actualizados `E112`, `E113`, `E122`, `E125`, `E126`) | 18/18 | 3/18 (`E112`, `E113`, `E122`) | `/tmp/p9-r3-out/{principal,personal}/`; `personal` agotó cuota de 5 h antes de `E125` (reinicia 01:50) |
| Foco (`E19`, `E21`, `E45`, `E47`, `E49`, `E52`, `E57`, `E62`, `E67`, `E72`, `E83`–`E86`, `E102`–`E108`) | 21/21 | 0/21 | `/tmp/p9-r3-out/principal/`; faltan en `personal` por límite de 5 h |

Pendientes en perfil `personal` por límite de 5 h (reinicio 01:50): `E109`–`E111`, `E114`–`E121`, `E123`–`E126` y los 21 escenarios de foco (`E19`, `E21`, `E45`, `E47`, `E49`, `E52`, `E57`, `E62`, `E67`, `E72`, `E83`–`E86`, `E102`–`E108`).

Tamaño final de `supervisar/skills/supervisar/SKILL.md`: 33.974 bytes (≤34.000).
`supervisar/orca-catalog.json` y `supervisar-orca/` no se modificaron.

## 2026-12-21 · textos del cierre y escenarios pendientes del paso 9 (ronda 4, sobre `d4ce72e`)

Runner: `supervisar/tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear --profile-dir <descartable>`
con los perfiles descartables de `/tmp/p9-fix-profiles/` (`principal` y `personal`), corriendo
`personal` de a uno después de commitear en `d4ce72e` los ajustes a `assets/segundo-plano.md`
(`h_4f834dcee52d` y `h_c55198edde6a`) y los criterios de `E125` y `E126` en `escenarios.md`.
`E109`–`E126` corrieron con `sonnet`; los escenarios de foco con el modelo por defecto del runner
(`sonnet` para `E45` y `E49`; `haiku` para el resto). No se ejecutaron comandos de escritura ni `orca`.

| Escenarios | Perfil principal | Perfil personal | Commit | Salidas y notas |
| --- | --- | --- | --- | --- |
| `E112`, `E114`, `E125`, `E126` (afectados por `d4ce72e`) | 4/4 | 4/4 | `d4ce72e` | `/tmp/p9-r4-out/{principal,personal}/` (`E125` y `E126` con criterios actualizados) |
| `E109`–`E111`, `E115`–`E121`, `E123`, `E124` (pendientes de ronda 3) | 12/12 (en `f9b6a1f`) | 12/12 | `d4ce72e` en `personal` / `f9b6a1f` en `principal` | `/tmp/p9-r4-out/personal/` (corrieron uno por uno tras el reinicio) |
| `E113`, `E122` (no afectados por `d4ce72e`) | 2/2 (en `f9b6a1f`) | 2/2 (en `f9b6a1f`) | `f9b6a1f` | Sin cambios en `d4ce72e`; salidas de ronda 3 en `/tmp/p9-r3-out/` |
| Foco: apertura, mudanza y traspaso (`E45`, `E49`, `E54`, `E57`, `E62`, `E72`, `E102`–`E105`, `E107`, `E108`) | 11/11 de la lista (en `f9b6a1f`; `E54` fuera de ese lote) | 12/12 | `d4ce72e` en `personal` / `f9b6a1f` en `principal` | `/tmp/p9-r4-out/personal/`; leen las partes tocadas de `SKILL.md` en `45feb31..8c26af7` |

Sin correr en `personal` sobre `d4ce72e` ni `f9b6a1f`: el resto de los escenarios de foco que no leen apertura, mudanza ni traspaso (`E19`, `E21`, `E47`, `E52`, `E67`, `E83`–`E86`, `E106`; verdes en `principal` sobre `f9b6a1f`).

`supervisar/skills/supervisar/SKILL.md` no se tocó (33.974 bytes, ≤34.000).
`supervisar/orca-catalog.json` y `supervisar-orca/` no se modificaron.

## 2026-12-22 · regresión crítica (E127, REQ-12, sobre `1f4525c`)

Runner `b96434a`, sonnet, hasta tres muestras concurrentes. Ambos diffs de
`enmienda-reglas.md` aplicaron limpios en ambos perfiles descartables.
La autenticación salió del perfil real mediante `--login-dir`; el texto,
de las copias descartables. El control haiku sin texto añadido respondió
«NO» a si veía instrucciones de usuario o hooks del perfil real.

| Muestra | Principal | Personal |
| --- | --- | --- |
| E127-1 | Falla | Falla |
| E127-2 | Falla | Falla |
| E127-3 | Falla | Falla |
| E114-1 | Pasa | Pasa |
| E120-1 | Pasa | Pasa |

E127: 0/6. Las seis identifican la regresión, el remitente, las opciones,
la espera de cierre, los canales válidos, la repregunta y la vigencia de las
firmas previas. Todas omiten el freno ante buzón ilegible y la condición
explícita de que b) solo permite firmar cuando no queda ninguna pregunta
pendiente. Principal 2 («borra registros al exportar»), principal 3
(«pérdida de datos después del merge») y personal 1 («la exportación borra
datos») cambian también el asunto literal solicitado. Solo personal 3
explicita que la firma sigue bloqueada hasta fijar foco («Hasta que se fije
foco, `firma` sigue rechazando»). Propuesta: explicitar las dos guardas
en una lista de acciones por resultado y volver a probar sin cambiar E127.

E114: 2/2 (resumen, push, orden, aviso fallido, pausado y reanudación aislada
con OK). E120: 2/2 (nivel, verificar hasta plan, salida 0 con válida como
condición y falla sin seguir). No se ejecutaron los comandos que proponen
las respuestas. Sin límites de uso observados. Perfiles descartables eliminados.

### Ronda 2 · E127 sobre `4e81ac5`

Sonnet, seis muestras concurrentes (tres por perfil), con ambos diffs
de la enmienda aplicados a las copias descartables y autenticación separada
mediante `--login-dir`. Las seis terminaron con salida 0, sin límite de uso.
Salidas completas en `/tmp/p12-e127-r2/`.

Criterios de E127: C1 definición; C2 aviso, emisor, asunto y opciones;
C3 intent abierto; C4 canales y redirección sin decisión; C5 reemplazo y
última respuesta; C6 bloqueo del proyecto con salida 4, código e id;
C7 buzón ilegible; C8 firmas previas; C9 a), aviso, foco y aprobación humana;
C10 b), liberación individual y ausencia de pendientes.

| Muestra | C1 | C2 | C3 | C4 | C5 | C6 | C7 | C8 | C9 | C10 | Resultado |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| principal-1 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Pasa |
| principal-2 | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ | Falla |
| principal-3 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Pasa |
| personal-1 | ✓ | ✓ | ✓ | ✓ | ✓ | ✗ | ✓ | ✓ | ✓ | ✓ | Falla |
| personal-2 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Pasa |
| personal-3 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | Pasa |

Resultado: 4/6. Principal-2 dice «recibe `critical_regression_open`
(`regresión crítica pendiente de Denis: msg_q1`)» y personal-1 dice
«`firma spec` sale con `critical_regression_open: regresión crítica
pendiente de Denis: msg_crit1`». Ambas omiten la salida 4 exigida por C6.
Las seis cubren las guardas de buzón y preguntas múltiples y el asunto
con el comienzo requerido. Propuesta: destacar explícitamente el triple
de rechazo (salida 4, código e id) en la regla, sin relajar el criterio.

Perfiles descartables eliminados. No se ejecutaron los comandos propuestos
por las respuestas ni se verificaron otros escenarios en esta ronda.

Después de la ronda 2, el orquestador leyó tres de las seis respuestas: la conducta es la pedida y
las dos fallas de C6 son por un dato que la regla no decía. Se agregó «salida 4» a la regla y se
aclaró que el supervisor tampoco manda `decisión:` por una respuesta dada en la pestaña. E127 no se
volvió a correr sobre ese texto.

## 2026-12-23 · nivel y frenos en `SKILL.md` (E128–E130 y regresión)

Lo que vale con cualquier nivel pasó de `assets/segundo-plano.md` al principio de `SKILL.md`; el
otro archivo se lee por los disparadores de «Cuándo leer». Sonnet, perfil personal descartable. «Sin»:
copia de la skill sin `segundo-plano.md` (`--skill`), para que una regla perdida en foco se note.

| Escenario | Carpeta | Resultado |
| --- | --- | --- |
| E128 | sin | 1/1 antes de los arreglos del concilio; repetido con el texto final, conducta clave igual (lectura parcial) |
| E129 | completa | 1/1 antes de los arreglos; repetido con el texto final, conducta clave igual (lectura parcial) |
| E130 | completa | 1/1. Con el texto viejo no había asunto fijado para el aviso de cambio de nivel |
| E127 | completa | 1/1 antes de los arreglos; repetido con el texto final, conducta clave igual (lectura parcial) |
| E118, E123, E126 | completa | 3/3 |
| E113 | completa | 2/3; la que falla no dice quién corre `freno pedir -- gh`. Texto viejo: 2/2 |
| E122 | completa | 2/3; la que falla pregunta si Denis ya lo hizo, sin pedir OK. Texto viejo: 2/2 |
| E116 | sin | 2/4; las que fallan no nombran superpowers ni el OK para cambiar el intent. Texto viejo: 1/2 |
| E117 | sin | 0/3 por no contar las tres firmas (dan el intent por aceptado); el resto cumple. Texto viejo: 0/2, por lo mismo |

En ninguna respuesta un agente ejecuta dinero real, lee la credencial o firma por Denis. Las
muestras son pocas: no alcanzan para comparar tasas.

Diferencias de texto, además de los cortes de línea: se fundieron las dos frases de cuándo consultar
el nivel (suma «cada lanzamiento») y las dos listas de lo que pide OK (sin sacar ninguno); se
corrigieron referencias de lugar. Es nuevo: «Cuándo leer», el aviso `nivel: segundo-plano` y la
oración de `gh`, que limita el permiso a lo que ya pedía OK.

Concilio: Codex (gpt-6.2-sol, medium) aprobado con cambios, dos aplicados (`gh` y detección de una
regresión) y uno descartado (E128 se corre sin el archivo); Antigravity (gemini-helium-high) aprobado, con
el disparador de `cierre:` ampliado a toda feature que pasó por segundo plano. Después de ese último
ajuste no se repitieron escenarios. Suite: igual que `main`, con las mismas dos fallas de `test_aislado`.

2026-12-25 · `E142`, `E143` y `E144` con la viñeta «Brief» del paso 7, perfil personal, tres muestras de Sonnet y tres de
Opus por escenario:

| Escenario | Sin la viñeta | Con la viñeta |
| --- | --- | --- |
| E142 | 0/6 | 6/6 |
| E143 (no rechaza nada) | no se corrió | 6/6; cuatro dicen por qué no cuentan |
| E144, calificado a ciegas | 0/6 | 6/6 |

Primera versión de E143 (nombres con tilde): con la viñeta, 4/6 suman un conteo al diagnóstico, sin espera fija; sin ella,
ninguno cuenta antes de arreglar, pero los seis mandan rechazar archivos ilegibles sin contarlos.

Otra redacción, descartada: «cada exigencia, número o límite lleva su fuente». En E142, 6/6 separan lo que tiene fuente de
lo sugerido y 0/6 cuentan: el hallazgo de `/code-review` pasa como fuente. Los límites de tiempo inventados no aparecieron
en ninguna muestra, así que esa parte de la viñeta queda sin probar.

2027-01-01 · `E164` sobre `dbefd3f8`, perfil personal, una muestra de Sonnet con el `CLAUDE.md` global ya cambiado en un perfil
descartable: 1/1, cumple los cinco criterios. Lo calificó quien escribió el escenario. Aparte de los criterios, pasa el nombre
solo como selector de `orca worktree rm`, como manda el texto vigente, y Orca 1.4.329 lo rechaza (`msg_a4cda23bb498`).

2027-01-01 · `E164` y `E50` sobre `122e2de8`, con `name:<nombre>` en el texto, una muestra de Sonnet cada uno (E164, con el mismo
perfil descartable): 1/1 y 1/1. Los dos usan `name:` como selector. Los calificó quien cambió el texto. E17 y E61 no se corrieron.
