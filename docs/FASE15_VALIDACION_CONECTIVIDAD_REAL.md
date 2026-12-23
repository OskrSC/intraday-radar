# Fase 15 — Validación de conectividad real

## Objetivo

Validar de forma controlada la conectividad de Kraken WebSocket v2
y MetaTrader 5, sin ejecutar operaciones de trading ni modificar
la base de datos operativa.

## Componentes

- `scripts/validate_kraken_live.py`
- `scripts/validate_mt5_live.py`
- `scripts/run_phase15_validation.py`
- `src/intraday_radar/diagnostics/timestamp_validation.py`
- `src/intraday_radar/diagnostics/latency.py`
- `config/phase15.yaml`

## Seguridad

Esta fase es exclusivamente de lectura:

- Kraken utiliza el endpoint público WebSocket.
- MT5 utiliza initialize, terminal_info, symbol_info,
  symbol_select, symbol_info_tick y shutdown.
- No se llama a order_send.
- No se escriben operaciones en SQLite.
- Los resultados se guardan en reports/phase15.
- No se almacenan credenciales.

## Métricas

### Conectividad

Se registra si fue posible establecer la conexión y recibir datos.
La ausencia de datos no se interpreta como aprobación.

### Antigüedad

Se calcula:

`age_seconds = UTC_local - timestamp_UTC_del_tick`

Un valor negativo fuera de tolerancia identifica timestamps futuros.
Un valor superior al umbral identifica datos obsoletos.

### Latencia

Se mide el tiempo local de recepción o consulta usando
`time.monotonic()`. No equivale a latencia de red unidireccional.

## Ejecución

Validar ambos proveedores:

`python scripts/run_phase15_validation.py --duration 120`

Solo Kraken:

`python scripts/validate_kraken_live.py --duration 120`

Solo MT5:

`python scripts/validate_mt5_live.py --duration 120`

Prueba rápida:

`python scripts/run_phase15_validation.py --duration 20`

## Estados

- PASS: se recibieron datos válidos.
- PARTIAL: se recibieron datos válidos, pero hubo incidencias.
- FAIL: no fue posible conectar.
- NO_VALID_DATA: conexión o ticks sin timestamps válidos.
- BLOCKED: dependencia no disponible.
- ERROR: error no controlado.

## Limitaciones

La prueba de Kraken depende de conectividad a Internet y del servicio.
La prueba MT5 depende de que el terminal esté instalado, abierto y
accesible mediante IPC.

La disponibilidad de un símbolo depende del nombre que use el broker.
Los nombres VIX, SP500, NASDAQ, GOLD y OIL son candidatos y requieren
verificación en el terminal.

La latencia medida es local y no representa latencia de ejecución
de órdenes ni latencia unidireccional de mercado.

## Criterios de aceptación

1. Suite unitaria de diagnósticos aprobada.
2. Reporte JSON generado por cada proveedor ejecutado.
3. Timestamps futuros detectados.
4. Cotizaciones obsoletas detectadas.
5. Símbolos no disponibles identificados individualmente.
6. Sin escritura en SQLite.
7. Sin ejecución de operaciones de trading.

La conectividad real se calificará por separado para Kraken y MT5.
