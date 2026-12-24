---
name: repartir
description: Usar SIEMPRE antes de lanzar un worker, revisor, concilio, prueba final o consulta, al reutilizar la terminal de un worker, o al quedarse sin cuota o cortarse un agente por cuota. También en proyectos sin supervisor. Elige proveedor, modelo y esfuerzo según la cuota del momento.
---

# Repartir

`<repartir>` es `scripts/repartir` de la carpeta de esta skill (ruta absoluta).
Los tipos con su nivel, los umbrales y los modelos salen de `<repartir> tabla`; lo que queda en cada bolsa, de
`<repartir> cuotas`. `<repartir> elegir` muestra la elección sin lanzar.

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
- **Sin padre:** omití `--parent`. Con la tarea ya creada y sin despachar, `--task <id>`. Al relanzar un
  despacho, `--task <tarea que falló> --retry-of <ctx_…>`, en lugar de `--spec-file` y `--parent`.
- **Concilio** (`concilio` y `concilio-chico`): un `--worktree` por miembro. Claude personal reemplaza al que
  falte solo con `--sonnet-alcanza`. Si avisa que salió uno solo, decilo al presentar el resultado.
- **Modelo fijado** por Denis o por una regla (consultas de arquitectura, o un tope que pida Denis): sumá
  `--modelo <m> --esfuerzo <e> --fijado-por <quién>`. No se sustituye. Si es tope y no alcanza, no se lanza:
  salvo que su regla prevea otra cosa, mandá a Denis la `pregunta:` con el asunto y el cuerpo que devuelve.
- **Reusar la terminal de un worker:** `--terminal <handle>` conserva su bolsa, modelo y esfuerzo, y comprueba
  la cuota como con un modelo fijado. En segundo plano solo sirve una abierta con `aislado` y con el certificado
  vigente; si no, lanzá en una terminal nueva.

`despachar` puede tardar varios minutos: correlo con el timeout máximo de la herramienta y no lo cortes.

Si `despachar` falla, hacé lo que dice su salida y no lances a mano. Con `outcome_unknown` o salida 5 el worker
puede haber salido: no relances, mirá `orca orchestration worker-list --run <run>`. Un menú abierto en la pestaña nueva lo
contesta una persona.

## Sin cuota

Si ninguna bolsa alcanza, `despachar` dice cuál se renueva primero. Si Sonnet alcanza,
`project-supervisor:ejecutor` lo implementa sin esperar (lo protege la revisión). Si no, se espera esa
renovación y se avisa con ese motivo:

- En foco: avisale a Denis (con supervisor, `pregunta:`) y esperá.
- En segundo plano: no mandes `pregunta:`. Usá la skill `despertador-limite` (`scripts/cron-despertar.sh`,
  `CronCreate` tras el reset y respaldo horario `7 * * * *`) para despertar solo y retomar sin preguntar,
  borrando los crons al cerrar (`CronDelete`). Funciona mientras la sesión siga abierta (si se cierra, avisa la
  guardia).

Si un worker se corta por cuota (fuera de una revisión cruzada de arquitectura), relanzalo sin preguntar con
`despachar --task <tarea> --retry-of <ctx_…>` y el mismo `--tipo`: el nivel baja solo si el tipo lo admite.
Un miembro de un concilio va con `--tipo revision`, porque un concilio no admite `--task`.

## Subagentes (prueba hasta el 2027-01-05)

Los subagentes sin modelo propio van en Sonnet (`CLAUDE_CODE_SUBAGENT_MODEL`). Los de `pr-review-toolkit` y
`/code-review` traen `inherit` u `opus`: lanzalos con `model: sonnet`, salvo en cambios críticos (dinero,
seguridad o pérdida de datos), que van en Opus. Al terminar se comparan los hallazgos por revisión
(`intent/revision-por-riesgo/reparto-workers.md` de project-supervisor).
