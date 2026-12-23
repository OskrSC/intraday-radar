"""Intraday Radar operational dashboard (read-only). Run with Streamlit."""
from __future__ import annotations

import io
import os
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

import pandas as pd
import streamlit as st
import yaml
from streamlit_autorefresh import st_autorefresh

# Enable execution from repository root without requiring an editable install.
SRC = Path(__file__).resolve().parent / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from intraday_radar.adapters.alert_repository import SQLiteAlertRepository  # noqa: E402
from intraday_radar.application.dashboard_service import dashboard_summary, fetch_alerts  # noqa: E402

st.set_page_config(page_title="Intraday Radar | Monitor", page_icon="ðŸ“¡", layout="wide")
st.title("ðŸ“¡ Intraday Radar â€” Dashboard operativo")
st.caption("Monitoreo de feeds y alertas persistidas. Vista de solo lectura; no ejecuta Ã³rdenes.")
if os.getenv("INTRADAY_RADAR_DISABLE_AUTOREFRESH") != "1":
    st_autorefresh(interval=5000, key="intraday_radar_refresh")

config_path = Path(st.sidebar.text_input("ConfiguraciÃ³n YAML", "config/phase0.yaml"))
if not config_path.exists():
    st.error(f"No se encontrÃ³ configuraciÃ³n: {config_path}")
    st.stop()

with config_path.open("r", encoding="utf-8") as file:
    config = yaml.safe_load(file) or {}
runtime = config.get("runtime", {})
db_path = Path(str(runtime.get("database_path", "data/alerts.sqlite3")))
if not db_path.is_absolute():
    db_path = config_path.resolve().parent.parent / db_path
st.sidebar.caption(f"SQLite: {db_path}")

st.sidebar.header("Filtros de alertas")
instrument_values = sorted(
    {str(r.get("instrument", "")) for r in config.get("alert_rules", []) if r.get("instrument")}
)
instrument_filter = st.sidebar.selectbox("Instrumento", ["Todos", *instrument_values])
source_filter = st.sidebar.text_input("Fuente (opcional)").strip() or None
rule_values = sorted(
    {str(r.get("rule_id", "")) for r in config.get("alert_rules", []) if r.get("rule_id")}
)
rule_filter = st.sidebar.selectbox("Regla", ["Todas", *rule_values])

limit = st.sidebar.slider("Alertas por pÃ¡gina", min_value=50, max_value=1000, value=250, step=50)
offset = st.sidebar.number_input("Offset", min_value=0, value=0, step=50)
refresh = st.sidebar.button("Actualizar datos", type="primary")

instrument = None if instrument_filter == "Todos" else instrument_filter
rule_id = None if rule_filter == "Todas" else rule_filter
try:
    rows = fetch_alerts(
        db_path,
        instrument=instrument,
        source=source_filter,
        rule_id=rule_id,
        limit=int(limit),
        offset=int(offset),
    )
    summary = dashboard_summary(rows)
except Exception as exc:
    st.error(f"No fue posible consultar la base SQLite: {exc}")
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Alertas cargadas", summary["loaded_alerts"])
m2.metric("Instrumentos", summary["unique_instruments"])
m3.metric("Fuentes", summary["unique_sources"])
m4.metric("Reglas", summary["unique_rules"])

st.subheader("Estado live de conectividad de feeds")
health_path = Path(str(runtime.get("health_snapshot_path", "data/feed_health.json")))
if not health_path.is_absolute():
    health_path = config_path.resolve().parent.parent / health_path
try:
    health_payload = json.loads(health_path.read_text(encoding="utf-8"))
    generated = health_payload.get("generated_at_utc", "desconocido")
    st.caption(f"Snapshot actualizado: {generated} Â· refresco del dashboard: 5 segundos")
    feed_rows = health_payload.get("feeds", [])
    if feed_rows:
        feed_frame = pd.DataFrame(feed_rows)
        st.dataframe(feed_frame, width="stretch", hide_index=True)
        cols = st.columns(len(feed_rows))
        for col, feed in zip(cols, feed_rows):
            state = str(feed.get("state", "UNKNOWN")).upper()
            col.metric(
                f"{feed.get('source', 'Feed')} Â· estado",
                state,
                delta=(
                    f"edad {feed['quote_age_seconds']:.1f}s"
                    if isinstance(feed.get("quote_age_seconds"), (int, float))
                    else "sin cotizaciÃ³n registrada"
                ),
            )
            if feed.get("last_error"):
                col.warning(str(feed["last_error"]))
    else:
        st.warning("El snapshot existe, pero todavÃ­a no contiene feeds.")
except FileNotFoundError:
    st.warning(
        f"No se encontrÃ³ snapshot de salud: {health_path}. "
        "Inicia run_feed_supervisor.py para publicar estado live."
    )
except (json.JSONDecodeError, OSError) as exc:
    st.error(f"No fue posible leer el snapshot de salud: {exc}")

st.subheader("Historial de alertas")
if rows:
    frame = pd.DataFrame(rows)
    if "generated_time_utc" in frame.columns:
        frame = frame.sort_values("generated_time_utc", ascending=False)
    st.dataframe(frame, width="stretch", hide_index=True)

    # Export all records matching active filters, independently of page limit/offset.
    export_repository = SQLiteAlertRepository(db_path)
    export_rows = export_repository.list_alerts(
        instrument=instrument,
        source=source_filter,
        rule_id=rule_id,
        limit=1_000_000,
        offset=0,
    )
    export_frame = pd.DataFrame(export_rows)
    if "generated_time_utc" in export_frame.columns:
        export_frame = export_frame.sort_values("generated_time_utc", ascending=False)

    csv_buffer = io.StringIO()
    export_frame.to_csv(csv_buffer, index=False)
    st.download_button(
        label=f"Descargar CSV completo ({len(export_frame)} alertas)",
        data=csv_buffer.getvalue().encode("utf-8-sig"),
        file_name="intraday_radar_alerts.csv",
        mime="text/csv",
    )
    st.caption(
        f"Vista actual: {len(frame)} alertas Â· "
        f"ExportaciÃ³n completa: {len(export_frame)} alertas."
    )
else:
    st.warning(
        "No hay alertas que coincidan con los filtros. "
        "Ejecuta una simulaciÃ³n o inicia feeds para generar registros."
    )

st.caption(
    "El dashboard es observacional y de solo lectura. "
    "No incluye API de trading ni envÃ­o de Ã³rdenes."
)

