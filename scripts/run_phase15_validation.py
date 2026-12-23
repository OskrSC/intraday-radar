from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def execute(script: str, duration: int) -> dict[str, object]:
    command = [
        PYTHON, str(ROOT / "scripts" / script),
        "--duration", str(duration),
    ]

    completed = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    report_name = (
        "kraken_live.json" if "kraken" in script else "mt5_live.json"
    )
    report_path = ROOT / "reports" / "phase15" / report_name

    if report_path.exists():
        data = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        data = {"status": "ERROR", "reason": "report_not_generated"}

    data["process_returncode"] = completed.returncode
    if completed.stderr:
        data["stderr"] = completed.stderr[-3000:]

    return data


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--skip-kraken", action="store_true")
    parser.add_argument("--skip-mt5", action="store_true")
    args = parser.parse_args()

    if args.duration < 1:
        parser.error("--duration debe ser positivo")

    results = {}

    if not args.skip_kraken:
        print("Validando Kraken...")
        results["kraken"] = execute(
            "validate_kraken_live.py", args.duration
        )

    if not args.skip_mt5:
        print("Validando MetaTrader 5...")
        results["mt5"] = execute(
            "validate_mt5_live.py", args.duration
        )

    statuses = [item.get("status") for item in results.values()]
    overall = (
        "PASS" if statuses and all(s == "PASS" for s in statuses)
        else "PARTIAL" if any(s == "PASS" for s in statuses)
        else "NO_VALIDATED_FEEDS"
    )

    report = {
        "phase": 15,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "read_only": True,
        "results": results,
    }

    output = ROOT / "reports" / "phase15" / "summary.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nReporte consolidado: {output}")

    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
