# Fase 14 — Validación E2E

## Estado

APROBADA — Integración simulada.

## Línea base de pruebas

- Total: 67 pruebas aprobadas.
- Dashboard: 14.
- E2E: 12.
- Integración: 1.
- Unitarias: 40.
- Última ejecución registrada: 67 passed in 4.50s.

## Escenarios E2E

### Pipeline de alertas
- Generación de alerta por precio BTC/USD.
- Generación de alerta por spread.
- Evento inferior al umbral sin alerta.

### Supervisión de feeds
- Escritura del snapshot al apagar el supervisor.
- Publicación del estado de salud para el dashboard.

### Persistencia
- Exportación SQLite a CSV.
- Persistencia idempotente.

### Kraken
- Recepción simulada de ticker BTC/USD.
- Normalización y publicación en la cola.
- Procesamiento y persistencia de alerta.
- Rechazo de cotizaciones con spread excesivo.

### MetaTrader 5
- Recepción simulada de ticks.
- Normalización y persistencia de alertas.
- Conversión UTC utilizando time_msc.
- Conversión UTC utilizando tick.time.
- Rechazo de ticks inválidos.

## Alcance y limitaciones

Las pruebas de esta fase utilizan adaptadores simulados.

No certifican:
- Disponibilidad real de Kraken.
- Conectividad IPC con MetaTrader 5.
- Disponibilidad de símbolos en el broker.
- Latencia real de mercado.
- Antigüedad y sincronización de ticks reales.

## Criterios de aceptación

| Criterio | Resultado |
|---|---|
| Normalización de eventos | APROBADO |
| Publicación en cola | APROBADO |
| Evaluación de reglas | APROBADO |
| Persistencia SQLite | APROBADO |
| Rechazo de datos inválidos | APROBADO |
| Timestamps UTC simulados | APROBADO |
| Suite completa | 67/67 APROBADO |

## Siguiente bloque

Validación opcional de conectividad real de Kraken y MT5, control de antigüedad de cotizaciones, reconexión, latencia y sincronización temporal.

La validación real deberá mantenerse separada de las pruebas deterministas.
