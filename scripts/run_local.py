"""Arranca los cinco microservicios sin Docker (desarrollo).

Uso (con el venv activado, desde la raíz del repo):
    python scripts/run_local.py

Puertos: gateway 8240, auth 8241, catalog 8242, prices 8243, ocr 8244 ("TCG" = 8-2-4 en un teclado de teléfono).
Ctrl+C detiene todo.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICES = [
    ("auth", "auth_service", 8241),
    ("catalog", "catalog_service", 8242),
    ("prices", "prices_service", 8243),
    ("ocr", "ocr_service", 8244),
    ("gateway", "gateway", 8240),
]


def main() -> int:
    env_base = os.environ.copy()
    env_base.setdefault("REDIS_URL", "memory://")
    env_base.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./tcgask.db")
    env_base.setdefault("DB_CREATE_ALL", "true")
    procs = []
    for folder, module, port in SERVICES:
        env = env_base.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        cmd = [sys.executable, "-m", "uvicorn", f"{module}.main:app", "--port", str(port)]
        print(f"-> {folder:8} http://localhost:{port}")
        procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env))
        time.sleep(0.5)
    print("\nDocumentación: http://localhost:8240/docs   (Ctrl+C para salir)\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            p.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
