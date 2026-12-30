"""Einstellungen in data/config.json (API-Schlüssel bleiben lokal auf dem Laptop)."""
import copy
import json
import os
import threading

DEFAULTS = {
    "ai": {
        "provider": "none",  # none | anthropic | openai
        "anthropic": {"api_key": "", "model": "claude-opus-5-6", "effort": "medium"},
        "openai": {"base_url": "http://localhost:11434/v1", "api_key": "", "model": "llama3.1:8b"},
        "detail": "normal",  # kompakt | normal | ausführlich (Kontextgröße für lokale Modelle)
        "mask_vin": True,
    },
    "connection": {"adapter": "kkl", "port": "/dev/ttyUSB0", "mode": "vag", "address": "01", "baud": ""},
    "vehicle_id": "audi_a6_c5_20_alt",
}


def _merge(base, over):
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


class Config:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    _merge(self.data, json.load(f))
            except (OSError, ValueError):
                pass

    def get(self):
        return copy.deepcopy(self.data)

    def public(self):
        d = self.get()
        for p in ("anthropic", "openai"):
            key = d["ai"][p].get("api_key", "")
            d["ai"][p]["api_key"] = ("•••• " + key[-4:]) if key else ""
            d["ai"][p]["has_key"] = bool(key)
        d["ai"]["env_key"] = bool(os.environ.get("ANTHROPIC_API_KEY"))
        return d

    def update(self, patch):
        with self.lock:
            for p in ("anthropic", "openai"):  # maskierte Schlüssel nicht überschreiben
                k = patch.get("ai", {}).get(p, {}).get("api_key")
                if k is not None and k.startswith("••••"):
                    patch["ai"][p].pop("api_key")
            _merge(self.data, patch)
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
