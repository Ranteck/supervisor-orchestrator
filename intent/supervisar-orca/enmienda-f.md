# Enmienda propuesta: orquestador caído (borrador, 2026-12-10)
Estado: borrador. Revisada por el concilio (Codex y Antigravity); falta el OK de Denis.

Motivo: hoy se reinició la PC, murieron los 3 orquestadores y nadie lo detectó. El vigía descarta
las altas cuya pestaña ya no existe (`supervisar-orca/src/vigia.ts:68` y el filtro previo en
`src/fuentes.ts:87-119`).

## intent.md
- En "Resultado esperado", lista del vigía, se suma: "un orquestador caído: su última alta no
  tiene cierre y no queda ni su pestaña ni otra sesión viva en su worktree (por ejemplo, tras
  reiniciar la PC). El supervisor propone retomarlo con `--resume` y yo apruebo."
- Cambios: "2026-12-10: el vigía detecta orquestadores caídos, porque tras un reinicio de la PC
  nadie lo vio. Aprobado por Denis."

## spec.md
1. REQ-5, condición nueva: "(f) orquestador caído: el alta más reciente de un run dirigida al
   supervisor vigente, sin `cierre:` posterior de ese run, cuyo remitente no está en
   `terminal.list` y sin otra sesión viva en el worktree del alta."
   La regla se calcula en un solo lugar, `estado --json` (lista `caidos`: run, id y fecha del
   alta, sesión, perfil, worktree y último estado de `worktree ps`). El panel y el vigía la leen
   de ahí y no la reimplementan, así que (a) y (c) siguen exigiendo una pestaña viva, como hoy.
2. REQ-6, se suma: "Para (f), despierta una vez al supervisor del proyecto si está vivo, con
   clave `(f, run, id del alta)`. El texto lleva el run, la sesión y el perfil. Si el supervisor
   también cayó, queda solo el aviso del panel hasta que vuelva un supervisor."
3. Panel: "Muestra los caídos de (f) como «pestaña registrada ausente», con run, sesión, perfil y
   antigüedad."
4. REQ-11, se suma: "`estado` y el plugin validan la sesión (`^[A-Za-z0-9_-]{1,110}$`) y el perfil
   (`claude` o `claude-personal`) antes de usarlos en un texto o un comando. Un alta sin esos
   datos se muestra «sin sesión», y la skill propone `orca orchestration run-use --id <run>`."
5. Escenarios (Vigía):
   - GIVEN un alta sin `cierre:`, sin su pestaña y sin otra sesión en su worktree, con el
     supervisor vivo · THEN el panel la muestra y el supervisor recibe un despertar con run,
     sesión y perfil; a los 30 min no recibe otro.
   - GIVEN el mismo caso con el supervisor también caído · THEN solo el panel.
   - GIVEN Orca recién abierto tras un reinicio, sin eventos de agente · THEN el aviso aparece en
     la primera lectura.
   - Rechazo: GIVEN un run con un alta más reciente desde una pestaña viva (traspaso o
     `--resume`) · THEN no hay aviso.
   - Rechazo: GIVEN un run con `cierre:` · THEN no hay aviso.
   - GIVEN una sesión con caracteres fuera del formato · THEN no se copia a ningún texto.
6. Concerns: se borra "Sin probar: `--resume` de una sesión que murió al apagar la PC" (el
   2026-12-10 esta sesión volvió con `--resume`, con otro handle). Riesgos aceptados: una pestaña
   cerrada a mano sin `cierre:` figura como caída hasta que se mande el cierre; un traspaso entre
   worktrees que tarda en mandar el alta puede dar un aviso único; con lecturas truncadas al
   arrancar, el vigía reintenta en la próxima lectura sin efectos de más.

## skills/supervisar/SKILL.md
Ante un caído, el supervisor propone reabrirlo con `orca terminal create --worktree
path:<worktree> --command "<perfil> --resume <sesión>"` y espera el OK de Denis. Nunca lo reabre
solo.

## plan.md, tarea 9: orquestador caído e instalación
- (a) `caidos` en `estado --json` con sus tests; lectura en `fuentes.ts`, `protocol.ts`, panel y
  vigía (con un test sin eventos ni pedidos del panel); texto de la skill.
- (b) Instalar el plugin en la Orca de Denis desde `~/Proyectos/supervisar-orca`, con `dryRun`
  activado (decisión de Denis, msg_19b8246f59b6), y verificarlo con `orca plugin list`.
