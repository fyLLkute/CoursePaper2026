"""Модуль попереджень: порогові значення з гістерезисом і затримкою спрацювання.

Рівні: "ok" -> "warn" -> "crit".
  * гістерезис — щоб рівень не «мерехтів», коли значення коливається біля порогу;
  * sustain_s — значення має протриматися N секунд, перш ніж рівень зміниться
    (короткі піки навантаження не викликають тривогу).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

LEVELS = ("ok", "warn", "crit")

# Як отримати значення метрики з заміру + підпис для повідомлення.
METRICS: dict[str, tuple[str, str, Callable[[dict], float | None]]] = {
    "cpu_temp": ("Температура CPU", "°C", lambda s: s["cpu"].get("temp")),
    "cpu_load": ("Завантаження CPU", "%", lambda s: s["cpu"].get("load")),
    "gpu_temp": ("Температура GPU", "°C", lambda s: (s.get("gpu") or {}).get("temp")),
    "gpu_load": ("Завантаження GPU", "%", lambda s: (s.get("gpu") or {}).get("load")),
    "ram_percent": ("Оперативна пам'ять", "%", lambda s: s["ram"].get("percent")),
    "disk_percent": ("Заповненість диска", "%",
                     lambda s: max((d["percent"] for d in s.get("disks") or []), default=None)),
}


@dataclass
class _State:
    level: str = "ok"
    pending: str | None = None
    since: float = 0.0
    value: float | None = None


@dataclass
class AlertEngine:
    thresholds: dict
    states: dict[str, _State] = field(default_factory=dict)

    def _target(self, value: float, th: dict, current: str) -> str:
        h = float(th.get("hysteresis", 3))
        warn, crit = float(th["warn"]), float(th["crit"])
        if value >= crit or (current == "crit" and value > crit - h):
            return "crit"
        if value >= warn or (current in ("warn", "crit") and value > warn - h):
            return "warn"
        return "ok"

    def update(self, sample: dict, now: float | None = None) -> list[dict]:
        """Повертає список подій зміни рівня (порожній, якщо нічого не змінилося)."""
        now = time.monotonic() if now is None else now
        events = []
        for key, th in self.thresholds.items():
            if key not in METRICS or not th.get("enabled", True):
                continue
            title, unit, getter = METRICS[key]
            try:
                value = getter(sample)
            except (KeyError, TypeError):
                value = None
            st = self.states.setdefault(key, _State())
            st.value = value
            if value is None:
                continue
            target = self._target(value, th, st.level)
            if target == st.level:
                st.pending = None
                continue
            if st.pending != target:
                st.pending, st.since = target, now
            if now - st.since >= float(th.get("sustain_s", 3)):
                prev, st.level, st.pending = st.level, target, None
                limit = th.get(target) if target != "ok" else th.get("warn")
                events.append({
                    "metric": key,
                    "title": title,
                    "level": target,
                    "prev": prev,
                    "value": value,
                    "unit": unit,
                    "threshold": limit,
                    "message": self._message(title, unit, target, value, limit),
                })
        return events

    @staticmethod
    def _message(title: str, unit: str, level: str, value: float, limit) -> str:
        if level == "ok":
            return f"Норма: {title} {value:.0f} {unit} (нижче порогу {limit} {unit})"
        word = "КРИТИЧНО" if level == "crit" else "Увага"
        return f"{word}: {title} {value:.0f} {unit} (поріг {limit} {unit})"

    def active(self) -> dict[str, str]:
        return {k: s.level for k, s in self.states.items() if s.level != "ok"}
