from pathlib import Path

import yaml

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "app.yaml"
with _CONFIG_PATH.open(encoding="utf-8") as config_file:
    APP_CONFIG = yaml.safe_load(config_file)

if not isinstance(APP_CONFIG, dict):
    raise ValueError(f"Invalid application config: {_CONFIG_PATH}")


def positive_float(name: str) -> float:
    value = APP_CONFIG.get(name)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value <= 0
    ):
        raise ValueError(f"{name} must be a positive number in {_CONFIG_PATH}")
    return float(value)


def positive_int(name: str) -> int:
    value = APP_CONFIG.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer in {_CONFIG_PATH}")
    return value
