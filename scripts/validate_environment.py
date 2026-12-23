from __future__ import annotations

import importlib
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "phase0"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

PACKAGES = ["MetaTrader5", "pydantic", "httpx", "websockets", "feedparser", "pytest"]
def check_clock() -> dict:
    # This script checks that Windows Time service is available/running.
    # It does not change system time.
    if platform.system() != "Windows":
        return {"status": "WARN", "detail": "No es Windows; validación orientada a Windows."}
    try:
        result = subprocess.run(
            ["sc", "query", "w32time"], capture_output=True, text=True, timeout=10, check=False
        )
        output = (result.stdout + result.stderr).strip()
        status = "PASS" if "RUNNING" in output.upper() else "WARN"
        return {"status": status, "detail": output[-1200:]}
    except Exception as exc:
        return {"status": "WARN", "detail": str(exc)}

def main() -> int:
    checks = {}
    checks["platform"] = {"system": platform.system(), "release": platform.release(), "architecture": platform.machine()}
    checks["python"] = {"version": platform.python_version(), "executable": sys.executable, "is_3_12": sys.version_info[:2] == (3, 12), "is_64bit": sys.maxsize > 2**32}
    checks["packages"] = {}
    for package in PACKAGES:
        try:
            module = importlib.import_module(package)
            checks["packages"][package] = {"status": "PASS", "version": getattr(module, "__version__", "unknown")}
        except Exception as exc:
            checks["packages"][package] = {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}"}
    checks["tools"] = {name: shutil.which(name) for name in ["git", "powershell", "pwsh"]}
    checks["clock_service"] = check_clock()
    checks["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    output = REPORT_DIR / "environment.json"
    output.write_text(json.dumps(checks, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(checks, indent=2, ensure_ascii=False))
    print(f"\nReporte: {output}")
    if checks["python"]["is_3_12"] and checks["python"]["is_64bit"] and checks["platform"]["system"] == "Windows":
        return 0
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
