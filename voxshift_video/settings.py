"""Settings persistence — saved to ~/.voxshift_video/settings.json"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Dict, Optional

_DEFAULTS: Dict[str, Any] = {
    "active_preset":     "deep_male",
    "extra_pitch":       0,
    "reverb_mix":        -1.0,     # -1 = use preset default
    "output_volume_db":  0.0,
    "output_folder":     "",        # empty = same as input video
    "suffix_preset_name": True,     # e.g. video_deep_male.mp4
    "theme":             "dark",
    "last_folder":       "",
    "window_geometry":   "",
}


class SettingsManager:
    def __init__(self):
        self._path = Path.home() / ".voxshift_video" / "settings.json"
        self._data: Dict[str, Any] = dict(_DEFAULTS)
        self._lock = threading.Lock()
        self._load()

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, _DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        with self._lock:
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            loaded = json.loads(self._path.read_text(encoding="utf-8"))
            with self._lock:
                self._data.update(loaded)
        except Exception:
            pass


settings = SettingsManager()
