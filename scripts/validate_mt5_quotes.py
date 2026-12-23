from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "phase0"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_SYMBOLS = ["EURUSD", "USDJPY", "GBPUSD", "USDCAD", "USDSEK", "USDCHF"]

def main() -> int:
    parser = argparse.ArgumentParser(description="Lee ticks MT5 para una lista de símbolos, sin operar.")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS, help="Símbolos exactos del bróker.")
    parser.add_argument("--max-age-sec", type=int, default=180, help="Antigüedad máxima del tick para PASS.")
    parser.add_argument("--server-utc-offset-sec", type=int, default=7200, help="Offset temporal observado del servidor MT5 respecto a UTC, en segundos (ej. UTC+2 = 7200). Revisar por DST.")
    parser.add_argument("--terminal-path", help="Ruta opcional a terminal64.exe")
    args = parser.parse_args()

    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("ERROR: instala MetaTrader5 con pip.")
        return 2

    initialized = mt5.initialize(path=args.terminal_path) if args.terminal_path else mt5.initialize()
    if not initialized:
        print(f"ERROR: MT5 initialize falló: {mt5.last_error()}")
        return 3

    results = []
    try:
        for name in args.symbols:
            selected = mt5.symbol_select(name, True)
            info = mt5.symbol_info(name)
            tick = mt5.symbol_info_tick(name)
            if tick is None:
                results.append({"symbol": name, "status": "FAIL", "reason": f"tick nulo; selected={selected}; last_error={mt5.last_error()}"})
                continue
            tick_time_server = getattr(tick, "time", None)
            # El diagnóstico MQL5 confirmó TimeCurrent - TimeGMT = +7200 s (UTC+2).
            # Normalizamos el timestamp del servidor a UTC restando el offset configurado.
            tick_time_utc_epoch = (tick_time_server - args.server_utc_offset_sec) if tick_time_server else None
            now_utc_epoch = datetime.now(timezone.utc).timestamp()
            age = (now_utc_epoch - tick_time_utc_epoch) if tick_time_utc_epoch else None
            valid_price = bool(getattr(tick, "bid", 0) > 0 and getattr(tick, "ask", 0) > 0)
            fresh = age is not None and age <= args.max_age_sec and age >= -60
            status = "PASS" if selected and info is not None and valid_price and fresh else "WARN"
            results.append({
                "symbol": name, "status": status, "selected": bool(selected),
                "description": getattr(info, "description", None) if info else None,
                "bid": getattr(tick, "bid", None), "ask": getattr(tick, "ask", None),
                "last": getattr(tick, "last", None), "volume": getattr(tick, "volume", None),
                "tick_time_server_epoch": tick_time_server,
                "server_utc_offset_seconds": args.server_utc_offset_sec,
                "tick_time_utc": datetime.fromtimestamp(tick_time_utc_epoch, timezone.utc).isoformat() if tick_time_utc_epoch else None,
                "age_seconds": round(age, 2) if age is not None else None,
                "valid_bid_ask": valid_price, "fresh": fresh,
            })
    finally:
        mt5.shutdown()

    stamp = datetime.now(timezone.utc).isoformat()
    json_path = REPORT_DIR / "mt5_quotes.json"
    csv_path = REPORT_DIR / "mt5_quotes.csv"
    json_path.write_text(json.dumps({"generated_at_utc": stamp, "results": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        cols = sorted({key for row in results for key in row})
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        writer.writerows(results)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    print(f"\nReportes: {json_path} y {csv_path}")
    return 0 if results and all(row["status"] == "PASS" for row in results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
