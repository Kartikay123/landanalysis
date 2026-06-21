"""Load and represent the constraint/setback configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
DEFAULT_CONFIG_PATH = BACKEND_DIR / "config.yaml"
DEFAULT_DATA_DIR = REPO_DIR / "data"


@dataclass
class Setback:
    key: str
    buffer_m: float
    label: str
    source: str = ""


@dataclass
class AppConfig:
    setbacks: dict[str, Setback]
    priority: list[str]
    options: dict[str, bool] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | str | None = None) -> "AppConfig":
        path = Path(path or os.environ.get("BLA_CONFIG", DEFAULT_CONFIG_PATH))
        raw = yaml.safe_load(path.read_text())
        setbacks = {
            key: Setback(key=key, buffer_m=float(v["buffer_m"]),
                         label=v.get("label", key), source=v.get("source", ""))
            for key, v in raw.get("setbacks", {}).items()
        }
        return cls(
            setbacks=setbacks,
            priority=list(raw.get("priority", [])),
            options=dict(raw.get("options", {})),
        )

    def with_overrides(self, buffer_overrides: dict[str, float] | None,
                       option_overrides: dict[str, bool] | None) -> "AppConfig":
        """Return a copy with per-request buffer/option overrides applied."""
        setbacks = {k: Setback(s.key, s.buffer_m, s.label, s.source)
                    for k, s in self.setbacks.items()}
        for key, val in (buffer_overrides or {}).items():
            if key in setbacks and val is not None:
                setbacks[key].buffer_m = float(val)
        options = {**self.options, **(option_overrides or {})}
        return AppConfig(setbacks=setbacks, priority=list(self.priority), options=options)


def data_dir() -> Path:
    return Path(os.environ.get("BLA_DATA_DIR", DEFAULT_DATA_DIR))
