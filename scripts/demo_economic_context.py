"""Run a deterministic demo of normalized economic context; writes JSON report."""
from __future__ import annotations
import argparse, json
from datetime import datetime, timezone
from pathlib import Path
from intraday_radar.application.economic_context import normalize_release, release_relevance


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",default="reports/phase13/economic_context_demo.json")
    args=parser.parse_args()
    sample={"event_id":"demo-us-cpi-001","title":"US CPI inflation release","country":"US","currency":"USD","scheduled_at_utc":"2026-12-15T13:30:00Z","impact":"HIGH","previous":2.7,"forecast":2.8,"actual":None,"unit":"% y/y"}
    release=normalize_release(sample,"demo")
    payload={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"data_mode":"synthetic_demo","trading_enabled":False,"release":{**sample,"relevance":list(release_relevance(release))}}
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(payload,indent=2),encoding="utf-8")
    print(f"Report generated: {path.resolve()}")
    return 0
if __name__=="__main__": raise SystemExit(main())
