"""Load and validate application configuration from YAML."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import yaml
from intraday_radar.application.alert_engine import AlertRule, RuleType

@dataclass(frozen=True, slots=True)
class RuntimeConfig:
    queue_maxsize: int = 1000
    queue_drop_oldest: bool = True
    database_path: str = "data/alerts.sqlite3"
    mode: str = "simulation"

@dataclass(frozen=True, slots=True)
class AppConfig:
    runtime: RuntimeConfig
    alert_rules: tuple[AlertRule, ...]

def load_config(path: str | Path) -> AppConfig:
    """Read YAML and validate runtime options and rule definitions."""
    with Path(path).open("r", encoding="utf-8") as file:
        raw: Any = yaml.safe_load(file) or {}
    if not isinstance(raw, dict):
        raise ValueError("configuration root must be a mapping")
    runtime_raw = raw.get("runtime", {})
    if not isinstance(runtime_raw, dict):
        raise ValueError("runtime must be a mapping")
    runtime = RuntimeConfig(
        queue_maxsize=int(runtime_raw.get("queue_maxsize", 1000)),
        queue_drop_oldest=bool(runtime_raw.get("queue_drop_oldest", True)),
        database_path=str(runtime_raw.get("database_path", "data/alerts.sqlite3")),
        mode=str(runtime_raw.get("mode", "simulation")).lower(),
    )
    if runtime.queue_maxsize < 1:
        raise ValueError("runtime.queue_maxsize must be >= 1")
    if runtime.mode not in {"simulation", "live"}:
        raise ValueError("runtime.mode must be 'simulation' or 'live'")
    if not runtime.database_path.strip():
        raise ValueError("runtime.database_path must be non-empty")
    rules_raw = raw.get("alert_rules", [])
    if not isinstance(rules_raw, list):
        raise ValueError("alert_rules must be a list")
    rules: list[AlertRule] = []
    for index, item in enumerate(rules_raw):
        if not isinstance(item, dict):
            raise ValueError(f"alert_rules[{index}] must be a mapping")
        try:
            rules.append(AlertRule(
                rule_id=str(item["rule_id"]), instrument=str(item["instrument"]),
                rule_type=RuleType(str(item["rule_type"]).upper()), threshold=item["threshold"],
                enabled=bool(item.get("enabled", True)),
                cooldown_seconds=float(item.get("cooldown_seconds", 60)),
            ))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid alert_rules[{index}]: {exc}") from exc
    if len({rule.rule_id for rule in rules}) != len(rules):
        raise ValueError("alert rule IDs must be unique")
    return AppConfig(runtime=runtime, alert_rules=tuple(rules))
