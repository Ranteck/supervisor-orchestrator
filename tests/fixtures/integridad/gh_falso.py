#!/usr/bin/env python3
"""Doble de `gh` para pruebas de lectura de CI sin red."""
import json
import os
from pathlib import Path
import sys


def main() -> int:
    cfg_path = os.environ.get("GH_FALSO_CONFIG")
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8")) if cfg_path else {}
    args = sys.argv[1:]
    if args[:2] == ["run", "list"]:
        exit_code = int(cfg.get("exit", 0))
        if exit_code != 0:
            sys.stderr.write(cfg.get("stderr", "gh error\n"))
            return exit_code
        sys.stdout.write(json.dumps(cfg.get("runs", []), ensure_ascii=False))
        return 0
    sys.stderr.write(f"gh falso: comando no soportado {args!r}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
