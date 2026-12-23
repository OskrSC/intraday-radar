# Intraday Radar — Fase 13: contexto económico, calendario y noticias

Entrega incremental sobre v12.1. Añade modelos normalizados de eventos económicos y noticias, normalización de un mapping de proveedor, relevancia heurística para grupos de activos, filtrado cronológico por horizonte y generación de ID determinista de noticias.

**Alcance:** núcleo de dominio y demostración con datos sintéticos. No contiene integración real de API/proveedor ni determina dirección de precio. No envía órdenes, no implementa trading.

## PowerShell
Desde la raíz del repositorio:
```powershell
$env:PYTHONPATH = "src"
python -m pytest tests\unit\test_economic_context.py -v
python scripts\demo_economic_context.py
Get-Content reports\phase13\economic_context_demo.json
```

Para correr suite completa:
```powershell
$env:PYTHONPATH = "src"
python -m pytest tests\unit -v
python -m compileall src\intraday_radar scripts\demo_economic_context.py
```
