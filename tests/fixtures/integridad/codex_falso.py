#!/usr/bin/env python3
"""Doble de `codex` para pruebas de integridad_correr.py (sin red ni modelo real)."""
import json
import os
from pathlib import Path
import sys


def _append_log(log_path: str | None, item: dict) -> None:
    if not log_path:
        return
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(item, ensure_ascii=False) + "\n")


def main() -> int:
    cfg_path = os.environ.get("CODEX_FALSO_CONFIG")
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8")) if cfg_path else {}
    log_path = cfg.get("log")
    args = sys.argv[1:]

    if args[:2] == ["debug", "prompt-input"]:
        _append_log(log_path, {"cmd": "debug", "args": args, "cwd": os.getcwd(), "has_git": (Path.cwd() / ".git").exists()})
        exit_code = cfg.get("debug_exit", 0)
        if exit_code != 0:
            sys.stderr.write(cfg.get("debug_stderr", "debug error\n"))
            return exit_code
        salida = cfg.get("debug_output", [])
        sys.stdout.write(json.dumps(salida, ensure_ascii=False))
        return 0

    if args[:1] == ["exec"]:
        prompt = sys.stdin.read()
        out_path = None
        if "-o" in args:
            out_path = Path(args[args.index("-o") + 1])
        # Contador de llamadas exec para respuestas distintas por parte.
        estado_path = cfg.get("estado")
        idx = 0
        if estado_path:
            ep = Path(estado_path)
            if ep.is_file():
                idx = int(ep.read_text(encoding="utf-8").strip() or "0")
            ep.write_text(str(idx + 1), encoding="utf-8")

        _append_log(log_path, {
            "cmd": "exec",
            "idx": idx,
            "args": args,
            "cwd": os.getcwd(),
            "has_git": (Path.cwd() / ".git").exists(),
            "prompt": prompt,
        })

        llamadas = cfg.get("llamadas")
        paso = llamadas[idx] if isinstance(llamadas, list) and idx < len(llamadas) else cfg

        if paso.get("sleep_s"):
            import time
            time.sleep(float(paso["sleep_s"]))

        if paso.get("tocar"):
            os.utime(paso["tocar"], (0, 0))

        if paso.get("salida_raw") is not None and out_path is not None:
            out_path.write_text(paso["salida_raw"], encoding="utf-8")
        elif "respuesta" in paso and out_path is not None:
            out_path.write_text(json.dumps(paso["respuesta"], ensure_ascii=False), encoding="utf-8")

        if paso.get("eventos_raw") is not None:
            sys.stdout.write(paso["eventos_raw"])
        else:
            eventos = paso.get("eventos")
            if eventos is None:
                eventos = [
                    {"type": "thread.started", "thread_id": f"t_{idx}"},
                    {
                        "type": "turn.completed",
                        "usage": {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 10},
                    },
                ]
            for ev in eventos:
                sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
        if paso.get("exec_stderr"):
            sys.stderr.write(paso["exec_stderr"])
        return int(paso.get("exec_exit", 0))

    sys.stderr.write(f"codex falso: subcomando inesperado {args!r}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
