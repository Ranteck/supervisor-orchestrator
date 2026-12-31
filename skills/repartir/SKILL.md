---
name: repartir
description: Usar SIEMPRE antes de lanzar un worker, revisor, concilio, prueba final o consulta, al reutilizar la terminal de un worker, o al quedarse sin cuota o cortarse un agente por cuota. También en proyectos sin supervisor. Elige proveedor, modelo y esfuerzo según la cuota del momento.
---

# Repartir

`<repartir>` es `scripts/repartir` de la carpeta de esta skill (ruta absoluta).
Los tipos con su nivel, los umbrales y los modelos salen de `<repartir> tabla`; lo que queda en cada bolsa, de
`<repartir> cuotas`. `<repartir> elegir` muestra la elección sin lanzar (acepta `--parent`, opcional, para coincidir con `despachar`).
En rutina sin modelo fijado, si Sonnet alcanza y Claude personal llega a su mínimo, va primero; si no, gana la que más
margen semanal tenga (`semana libre − % que falta hasta renovarse`, con las desconocidas al final y empate por el orden de
`reparto.json`). Los concilios conservan su orden respetando las reservas; `concilio` y `revision` avisan si salen en `bajo`.

## Lanzar

Todo lanzamiento va con:

```sh
<repartir> despachar --tipo <tipo> --sonnet-alcanza --worktree <selector> --titulo "<título>" --spec-file <brief> --parent <id del paso>
```

- **Tipo:** `arreglo` (causa identificada), `mecanico`, `docs`, `concilio-chico` (cambios de pocas líneas),
  `implementar` (con spec), `analisis`, `concilio`, `revision`, `arreglo-sin-causa`, `seguridad`, `adversario`,
  `prueba-final`, `corto` (una tarea media que se quedó corta, o a pedido de Denis) y `arquitectura`. Ante la duda, el tipo de nivel más bajo, y subilo si se queda corto.
  El `siguiente` que muestra la tabla no se elige solo: fijalo si el anterior se quedó corto.
- **`--sonnet-alcanza` o `--sonnet-no-alcanza`, siempre uno:** decide la dificultad, no lo delicado de la tarea.
  No alcanza con decisiones de diseño abiertas o un problema sin causa clara. Una tarea que Sonnet resuelve no
  se reserva para un modelo más caro.
- **Adversario:** pasá `--parent <id del paso que ataca, o de la tarea si no tiene padre>` para que elija una familia distinta de la de quienes lo implementaron
  (Claude personal y `agy-claude-gpt` son la misma familia). Sin autor registrado supone Claude y lo dice en el motivo; si ninguna
  otra familia llega a su mínimo (desconocida no alcanza), sale con la elección normal y lo avisa.
- **Sin padre:** omití `--parent`. Con la tarea ya creada y sin despachar, `--task <id>`; como así no se
  agrega la `frase_pruebas` de `assets/reparto.json`, va en la `--spec` de su `task-create`. Al relanzar un
  despacho, `--task <tarea que falló> --retry-of <ctx_…>`, en lugar de `--spec-file` y `--parent`. El paso es
  el de la última línea de esa tarea o, si no hay, el de su padre en Orca.
- **Concilio** (`concilio` y `concilio-chico`): un `--worktree` por miembro. Claude personal reemplaza al que
  falte solo con `--sonnet-alcanza`. Si avisa que salió uno solo, decilo al presentar el resultado.
- **Modelo fijado** por Denis o por una regla (consultas de arquitectura, un tope que pida Denis o un cambio de ejecutor): sumá
  `--modelo <m> --esfuerzo <e> --fijado-por <quién>`. No se sustituye. Si es `arquitectura` con esfuerzo `max` es cruzada (la
  primera parte pide libre su costo entero y descuenta eso menos la segunda; la segunda pide y descuenta el suyo); con otro
  esfuerzo es consulta. En ninguna parte de una cruzada ni en una consulta rige el piso del 10 % semanal de Claude personal.
  Si es tope y no alcanza, no se lanza:
  salvo que su regla prevea otra cosa, mandá a Denis la `pregunta:` con el asunto y el cuerpo que devuelve.
- **Reusar la terminal de un worker:** `--terminal <handle>` conserva su bolsa, modelo y esfuerzo, y comprueba
  la cuota como con un modelo fijado. En segundo plano solo sirve una abierta con `aislado` y con el certificado
  vigente; si no, lanzá en una terminal nueva.

`despachar` puede tardar varios minutos: correlo con el timeout máximo de la herramienta y no lo cortes.

Si `despachar` falla, hacé lo que dice su salida y no lances a mano, salvo en «Salida de emergencia». Con `outcome_unknown` o salida 5 el worker
puede haber salido: no relances, mirá `orca orchestration worker-list --run <run>`. Un menú abierto en la pestaña nueva lo
contesta una persona.

En foco, antes de abrir Antigravity `despachar` agrega el worktree a `trustedWorkspaces` de
`~/.gemini/antigravity-cli/settings.json` solo si Orca lo lista como local y activo en el repo del proyecto.
Si estás en otro repo, pasá `--proyecto <carpeta del repo del worktree>` (por defecto, `.`).
Si falla la comprobación del worktree o la lectura o escritura del archivo, sale con 3 sin lanzar.

## Reserva de integridad

La revisión de integridad corre `codex exec` sin pasar por `despachar` y usa:

- `<repartir> reservar --para integridad --proyecto <carpeta> --json`: con salida `3` (`sin_cuota` o `cuota_desconocida`) o `1` (error propio), no arranca.
- `<repartir> cerrar --id <id> --resultado terminada|anulada --json`: quien reserva cierra (`anulada` solo si no empezó; sin cerrar, descuenta hasta que vence la ventana de 5 horas).

## Salida de emergencia

Solo si `despachar` se rompe por un error propio (un traceback, o salida 1 con un pedido bien armado) y repetirlo
una vez da lo mismo. No vale si:

- decidió no lanzar (salida 3: cuota, certificado, tope o confianza del worktree);
- hay un menú en la pantalla (salida 4);
- el worker puede haber salido (salida 5, `outcome_unknown`, `despacho:` en la salida, o cualquier duda tras mirar
  `worker-list`);
- los argumentos están mal: corregilos.

1. Corré `<repartir> elegir` con el mismo `--tipo`, la misma opción de Sonnet, el mismo `--parent` si lo tenía y, si el modelo iba fijado, los mismos
   `--modelo`, `--esfuerzo` y `--fijado-por`. Si también falla o no elige, no lances: mandale a Denis una `pregunta:` y esperá.
2. Lanzá con el ejecutor, el modelo y el esfuerzo que eligió, sin cambiarlos. No uses la terminal que `despachar` haya dejado
   abierta: puede tener otro modelo o un menú.
   - Claude y Antigravity en foco, y todos en segundo plano: `orca terminal create --worktree <selector> --command '<comando>'`;
     leé su pantalla y seguí solo si no hay un menú: `orca orchestration worker-start <encargo> --terminal <handle>`. El comando
     es `<ejecutor> --model <m> --effort <e> --permission-mode auto`; en segundo plano, siempre dentro de `aislado` y sin
     `--permission-mode`. Codex lleva `-c model_reasoning_effort=<e>` en vez de `--effort`, y Antigravity es
     `agy --model <m> --mode auto`. A mano no se confía el worktree: si agy pregunta si confiás en la carpeta, no
     contestes ni edites su configuración; mandale a Denis una `pregunta:`.
   - Codex en foco: `orca orchestration worker-start <encargo> --agent codex --model <m> --effort <e>
     --worktree <selector>`.
   - `<encargo>` es `--spec-file <brief> --task-title "<título>" --parent <id del paso>` o, si `despachar` iba con `--task`,
     `--task <id> --task-title "<título>"` y el mismo `--retry-of`. Copiá al final del brief la `frase_pruebas` de
     `assets/reparto.json` y, con Codex en segundo plano, también la `frase_codex`.
3. Avisale a Denis en tu pestaña el código del error, el `ctx_…` y la terminal que haya quedado abierta: ese despacho queda sin
   registro en `metricas`. Vale para ese lanzamiento; el próximo vuelve a `despachar`.

## Sin cuota

Una revisión crítica (cruzada o consulta de arquitectura) no baja de modelo ni de esfuerzo, ni pasa a
`project-supervisor:ejecutor`. Si no alcanza la cuota o se corta a mitad, usá el respaldo que nombre la regla de Denis, con el
encargo original y sin lo que quedó a medias, y registrá el reemplazo con su motivo. Si el respaldo no puede salir, o en una
cruzada faltan los dos (ahí no lo lances), informá y esperá a Denis; con supervisor, mandá una `pregunta:` que diga por qué no salió
cada uno, también en segundo plano. La revisión de integridad tampoco baja y no tiene respaldo: espera la renovación como abajo.

Si ninguna bolsa alcanza (fuera de una revisión crítica o de integridad), `despachar` dice cuál se renueva primero. Si
Sonnet alcanza, `project-supervisor:ejecutor` lo implementa sin esperar (lo protege la revisión). Si no, se espera esa
renovación y se avisa con ese motivo:

- En foco: avisale a Denis (con supervisor, `pregunta:`) y esperá.
- En segundo plano: no mandes `pregunta:`. Usá la skill `despertador-limite` (`scripts/cron-despertar.sh`,
  `CronCreate` tras el reset y respaldo horario `7 * * * *`) para despertar solo y retomar sin preguntar,
  borrando los crons al cerrar (`CronDelete`). Funciona mientras la sesión siga abierta (si se cierra, avisa la
  guardia).

Si un worker se corta por cuota (fuera de una revisión crítica o de integridad), relanzalo sin preguntar con
`despachar --task <tarea> --retry-of <ctx_…>` y el mismo `--tipo`: el nivel baja solo si el tipo lo admite.
Un miembro de un concilio va con `--tipo revision`, porque un concilio no admite `--task`; si era `concilio-chico`,
fijá además un modelo del nivel bajo de la tabla, para que no suba de nivel.

## Subagentes (prueba hasta el 2027-01-05)

Los subagentes sin modelo propio van en Sonnet (`CLAUDE_CODE_SUBAGENT_MODEL`). Los de `pr-review-toolkit` y
`/code-review` traen `inherit` u `opus`: lanzalos con `model: sonnet`, salvo en cambios críticos (dinero,
seguridad o pérdida de datos), que van en Opus. Al terminar se comparan los hallazgos por revisión
(`intent/revision-por-riesgo/reparto-workers.md` de project-supervisor).
