# Intraday Radar — Starter de validación Fase 0

Kit inicial para Windows + Python 3.12 x64 + MetaTrader 5. Los scripts son de inspección/lectura; no ejecutan órdenes.

## Requisitos
- Windows 10/11 x64.
- Python 3.12 x64.
- MetaTrader 5 instalado, abierto y autenticado en cuenta demo.
- Conexión de Internet.

## Preparación (PowerShell)
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Ejecución
```powershell
python scripts\validate_environment.py
python scripts\inspect_mt5_symbols.py
```

Si la terminal MT5 no se detecta automáticamente:
```powershell
python scripts\inspect_mt5_symbols.py --terminal-path "C:\Program Files\MetaTrader 5\terminal64.exe"
```

Después, copiar los nombres exactos observados del reporte e inspeccionar cotizaciones:
```powershell
python scripts\validate_mt5_quotes.py --symbols EURUSD USDJPY GBPUSD USDCAD USDSEK USDCHF
```
Si los símbolos tienen sufijos, usar sus nombres exactos, por ejemplo:
```powershell
python scripts\validate_mt5_quotes.py --symbols EURUSDm USDJPYm GBPUSDm USDCADm USDSEKm USDCHFm
```

## Evidencias
Los scripts guardan resultados en `reports\phase0\`. Revisar y redactar cualquier dato sensible antes de compartir archivos.

## Códigos de salida
- `0`: validación principal satisfactoria.
- `1`: resultados con WARN/FAIL (en el script de ticks).
- `2+`: error de entorno/inicialización.

## Nota
Los nombres de símbolos y la frescura de cotizaciones dependen del bróker y del estado de sesión. Fuera de horario de mercado, los ticks pueden estar antiguos; eso debe interpretarse como `WARN`, no necesariamente como símbolo inválido.

## BTC Spot — feed único Kraken

Coinbase se excluye del alcance actual. BTC/USD Spot se consume únicamente desde
Kraken WebSocket v2, sin credenciales ni ejecución de órdenes.

Desde la raíz del repositorio:

```powershell
python -m pip install -r requirements.txt
python scripts\btc_spot_kraken_feed.py --duration-sec 600
```

El reporte se genera en `reports/phase0/btc_spot_kraken_feed.json`.
`PASS` significa que hubo al menos una cotización válida; `health_at_end`
distingue si la última cotización seguía fresca al terminar. El cliente intenta
reconectar si el socket se cierra o deja de entregar mensajes.

## Canonical event queue (next component)

The application layer now contains `src/intraday_radar/application/market_event.py`:
- canonical `MarketEvent` schema (quote/news/economic release/feed status/alert);
- bounded async FIFO queue with explicit drop-oldest or reject-new policy;
- source health states (`CONNECTED`, `DEGRADED`, `DISCONNECTED`, `RECOVERING`);
- latency calculation and stale-feed detection.

Run focused unit tests from repository root (if pytest is installed):
```powershell
python -m pytest tests\unit\test_market_event.py -q
```

## Phase adapter layer — Kraken + MT5

- `src/intraday_radar/adapters/market_data_adapters.py`
  - `KrakenBtcSpotAdapter`: Kraken public BTC/USD ticker to canonical events.
  - `Mt5MarketDataAdapter`: selected MT5 symbols to canonical events (read-only quote methods).
  - `consume_event_queue`: example event consumer.
- Adapters publish into the same `BoundedMarketEventQueue`; Coinbase is intentionally not implemented.

Run focused tests:
```powershell
$env:PYTHONPATH = "src"
python -m pytest tests\unit\test_market_event.py tests\unit\test_market_data_adapters.py -q
```

## Fase 0 — Motor de reglas y alertas (v6)

Se incorpora `application/alert_engine.py`, un evaluador determinista de alertas informativas sobre eventos normalizados. Reglas soportadas:

- `PRICE_ABOVE` / `PRICE_BELOW`: precio `last` (o `price`) supera/cruza el umbral de comparación.
- `SPREAD_ABOVE`: spread (`spread_usd` o `spread`) excede el umbral.
- `CHANGE_PERCENT_ABOVE` / `CHANGE_PERCENT_BELOW`: cambio porcentual entre el último precio observado y el previo del instrumento (requiere baseline).
- `FEED_STATE`: compara el estado recibido en un evento `FEED_STATUS` contra el estado configurado.

Cada regla admite `enabled` y `cooldown_seconds`. Las alertas contienen IDs, instrumento, fuente, evento origen, valor observado, umbral y marcas de tiempo UTC. La implementación no coloca órdenes ni conecta a brokers para ejecutar operaciones.

Ejemplo mínimo:

```python
from intraday_radar.application.alert_engine import AlertEngine, AlertRule, RuleType

rules = [AlertRule("btc-price", "BTC/USD", RuleType.PRICE_ABOVE, 95000, cooldown_seconds=30)]
engine = AlertEngine(rules)
alerts = engine.evaluate(market_event)
```

Validación de esta entrega: `PYTHONPATH=src pytest -q` — 14 pruebas aprobadas.

## Paso 7 — Persistencia de alertas (SQLite)

El adaptador `SQLiteAlertRepository` guarda alertas informativas con `alert_id` como clave primaria, lo que vuelve idempotente el guardado (alertas repetidas se ignoran). Permite filtrar el historial por instrumento, fuente, regla y ventana UTC, paginar resultados, contar alertas y exportar CSV en UTF-8 con BOM para compatibilidad con Excel.

Ejemplo de uso:

```python
from intraday_radar.adapters.alert_repository import SQLiteAlertRepository

repo = SQLiteAlertRepository("data/alerts.sqlite")
repo.save(alert)  # True si se insertó; False si alert_id ya existía
rows = repo.list_alerts(instrument="BTC/USD", limit=100)
repo.export_csv("reports/alerts.csv", instrument="BTC/USD")
```

Pruebas del repositorio:

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests/unit -v
```

## Paso 8 — Orquestación del pipeline de mercado

Se incorpora `MarketEventPipeline` (`src/intraday_radar/application/market_pipeline.py`), coordinador asíncrono de la cadena:

`MarketEvent queue -> AlertEngine -> SQLiteAlertRepository`

Capacidades:
- `process_next()` consume un evento de la cola y garantiza `task_done()` incluso ante errores.
- `process_event()` permite procesamiento directo y replay de eventos.
- Persistencia fuera del event loop mediante `asyncio.to_thread`.
- Manejo de errores por evento, con logging y métricas acumuladas.
- Métricas: eventos procesados, alertas generadas/persistidas, duplicados y errores.
- `run()` ejecuta consumidor continuo y `stop()` solicita detenerlo.
- Solo genera y registra alertas informativas; no contiene métodos de envío de órdenes.

### Pruebas del pipeline

```powershell
$env:PYTHONPATH = "src"
python -m pytest tests/unit -v
```

Las pruebas cubren generación y persistencia de alertas, consumo de cola y balance `task_done`, evento sin coincidencias, duplicidad persistente y contención de fallos.

## Paso 9 — Configuración, bootstrap y simulación

El runtime y las reglas del motor se configuran en `config/phase0.yaml` bajo las secciones `runtime` y `alert_rules`. El composition root `build_services()` conecta cola, motor de alertas, repositorio SQLite y pipeline. No inicia conexiones live por sí mismo.

Para validar la cadena de procesamiento con un evento sintético, desde PowerShell:

```powershell
$env:PYTHONPATH = "src"
python scripts/run_pipeline_simulation.py --config config/phase0.yaml
python -m pytest tests/unit -v
```

El modo de simulación es seguro para pruebas; no se implementa ni expone envío de órdenes.


## Paso 10 — Supervisor de feeds y pipeline

Se agrega `application/feed_supervisor.py`, que supervisa el ciclo de vida de adaptadores Kraken BTC/USD Spot y MT5, realiza polling MT5, evalúa la frescura mediante `FeedHealth`, expone snapshots de estado y coordina el shutdown de feeds y del consumidor del pipeline. El supervisor también inicia `MarketEventPipeline` cuando se le entrega al constructor.

El script live de datos es `scripts/run_feed_supervisor.py`. Kraken es el feed predeterminado; se puede seleccionar MT5 o ambos. **El script requiere entorno con Kraken conectado y/o terminal MT5 instalado y autenticado; no ejecuta órdenes.** Símbolos MT5 de referencia en el script: EURUSD y USDJPY; ajustar con nombres exactos del bróker antes de ejecutar.

```powershell
$env:PYTHONPATH = "src"
# Solo Kraken BTC/USD Spot
python scripts\run_feed_supervisor.py --config config/phase0.yaml --feeds kraken
# Solo MT5 (requiere terminal MT5)
python scripts\run_feed_supervisor.py --config config/phase0.yaml --feeds mt5
# Ambos feeds
python scripts\run_feed_supervisor.py --config config/phase0.yaml --feeds kraken,mt5

python -m pytest tests\unit -v
```

Pruebas unitarias agregadas: `tests/unit/test_feed_supervisor.py` (snapshots, lifecycle start/stop y validación de feeds requeridos). Validación del conjunto: 29 pruebas aprobadas en el entorno de desarrollo.


## Paso 11: Dashboard operativo

Instala dependencias (`python -m pip install -r requirements.txt`) y ejecuta desde la raíz:

```powershell
$env:PYTHONPATH = "src"
python -m streamlit run dashboard.py
```

Dashboard de solo lectura con consulta del historial SQLite, filtros por instrumento/fuente/regla, métricas de registros cargados y exportación CSV. La conectividad live no se representa hasta que el supervisor exponga snapshots compartidos/persistentes.


## Paso 12: snapshots live de salud de feeds

El supervisor publica un archivo JSON atómico con estado, último error, cotizaciones publicadas, errores, edad de la última cotización y umbral de stale. El Dashboard lee ese archivo y se refresca cada 5 segundos (Streamlit Autorefresh).

Ejecución recomendada en dos terminales PowerShell:

Terminal 1 — iniciar feed/supervisor (datos únicamente):
```powershell
$env:PYTHONPATH = "src"
python scripts\run_feed_supervisor.py --config config\phase0.yaml --feeds kraken
```

Terminal 2 — dashboard:
```powershell
$env:PYTHONPATH = "src"
python -m streamlit run dashboard.py
```

El snapshot se escribe en `data/feed_health.json` y se actualiza en el ciclo de health check. Si MT5 se selecciona, los símbolos se mantienen definidos en el script; valida los nombres específicos del bróker. La pantalla sigue siendo read-only, sin trading.
