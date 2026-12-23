from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports" / "phase0"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

FIELDS = [
    "name", "description", "path", "currency_base", "currency_profit",
    "currency_margin", "visible", "select", "trade_mode", "digits",
    "point", "spread", "bid", "ask", "volume", "time"
]
SEARCH_TERMS = [
    "EURUSD", "USDJPY", "GBPUSD", "USDCAD", "USDSEK", "USDCHF",
    "VIX", "US500", "SP500", "S&P", "NAS", "USTEC", "US100",
    "XAU", "GOLD", "OIL", "WTI", "BRENT", "BTC"
]

def safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)

def main() -> int:
    parser = argparse.ArgumentParser(description="Inspecciona símbolos del terminal MT5 (solo lectura).")
    parser.add_argument("--terminal-path", help="Ruta opcional a terminal64.exe")
    parser.add_argument("--all", action="store_true", help="Exporta todos los símbolos, no solo candidatos.")
    args = parser.parse_args()

    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("ERROR: paquete MetaTrader5 no instalado. Ejecuta: pip install -r requirements.txt")
        return 2

    initialized = mt5.initialize(path=args.terminal_path) if args.terminal_path else mt5.initialize()
    if not initialized:
        print(f"ERROR: MT5 initialize falló: {mt5.last_error()}")
        return 3

    try:
        terminal = mt5.terminal_info()
        account = mt5.account_info()
        all_symbols = mt5.symbols_get()
        if all_symbols is None:
            print(f"ERROR: symbols_get falló: {mt5.last_error()}")
            return 4

        records = []
        for symbol in all_symbols:
            record = {field: safe_value(getattr(symbol, field, None)) for field in FIELDS}
            record["candidate_match"] = any(term.lower() in str(record.get("name","")).lower()
                                             or term.lower() in str(record.get("description","")).lower()
                                             for term in SEARCH_TERMS)
            if args.all or record["candidate_match"]:
                records.append(record)

        stamp = datetime.now(timezone.utc).isoformat()
        payload = {
            "generated_at_utc": stamp,
            "terminal": {
                "name": getattr(terminal, "name", None),
                "path": getattr(terminal, "path", None),
                "connected": getattr(terminal, "connected", None),
                "trade_allowed": getattr(terminal, " trade_allowed", getattr(terminal, "trade_allowed", None)),
                "build": getattr(terminal, " build", getattr(terminal, "build", None)),
            },
            "account": {
                "server": getattr(account, "server", None),
                "trade_mode": getattr(account, "trade_mode", None),
                "currency": getattr(account, "currency", None),
                # Account login is deliberately omitted/redacted.
                "login": "REDACTED",
            },
            "total_symbols": len(all_symbols),
            "exported_symbols": len(records),
            "symbols": records,
        }
        json_path = REPORT_DIR / "mt5_symbols.json"
        csv_path = REPORT_DIR / "mt5_symbols.csv"
        json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS + ["candidate_match"], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(records)
        print(f"Terminal conectado: {payload['terminal']['connected']}")
        print(f"Símbolos encontrados: {len(all_symbols)}; candidatos exportados: {len(records)}")
        print(f"JSON: {json_path}\nCSV:  {csv_path}")
        print("\nCandidatos (nombre | descripción):")
        for row in records:
            print(f"- {row['name']} | {row['description']}")
        return 0
    finally:
        mt5.shutdown()

if __name__ == "__main__":
    raise SystemExit(main())
