import os
from pathlib import Path
from typing import Any, Dict

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Durée minimale stricte de chaque vidéo (secondes).
MIN_VIDEO_SECONDS = 50

_config_cache: Dict[str, Any] = {}


def load_config(path: str = None) -> Dict[str, Any]:
    global _config_cache
    if _config_cache:
        return _config_cache
    p = Path(path) if path else ROOT / "config.yaml"
    with open(p, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    _config_cache = cfg
    return cfg


def get(key: str, default=None):
    cfg = load_config()
    cur = cfg
    for part in key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def env(name: str, default=None):
    return os.getenv(name, default)


def data_dir() -> Path:
    d = Path(get("app.data_dir", "./data"))
    if not d.is_absolute():
        d = ROOT / d
    d.mkdir(parents=True, exist_ok=True)
    return d


def base_url() -> str:
    """URL publique de l'application, utilisée pour les callbacks OAuth."""
    configured = (os.getenv("APP_BASE_URL", "") or "").strip()
    if configured:
        return configured.rstrip("/")
    return f"http://localhost:{get('app.port', 3000)}"


def clamp_duration(value, default: int = 60) -> int:
    """Force une durée >= 50 s, quelle que soit la valeur reçue."""
    try:
        seconds = int(float(value))
    except (TypeError, ValueError):
        seconds = default
    return max(seconds, MIN_VIDEO_SECONDS)
