# Avance: remote-control

## 2026-12-01 · Tarea 1 · nombre en el Remote Control
Cuatro sesiones abiertas con `orca terminal create` en este worktree, cada una con
`--effort medium -- "$(cat <prompt>)"`: `claude -n rc-claude-n`,
`claude --remote-control rc-claude-rc`, `claude-personal -n rc-claude-personal-n` y
`claude-personal --remote-control rc-claude-personal-rc`.

- En Orca, `-n` muestra el nombre en el separador del prompt; `--remote-control` no.
- `msg_e015e495f81d` (Denis, vía supervisor): "a", las cuatro aparecen con su nombre en el celular.
- Dos turnos más en cada una (9:26). `msg_737688491cb4`: "a: las cuatro siguen con su nombre.
  Pero desde el RC Denis solo mira la sesión del supervisor (sup-); a las orq- no les da bola,
  así que no hace falta más para ellas."

**Flag:** `-n <nombre>` en los dos perfiles (sirven los dos; `-n` además se ve en Orca), antes
de `--`.
