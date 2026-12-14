"""Збір телеметрії ПК.

Джерела даних:
  * psutil — завантаження CPU, оперативна пам'ять, диски, мережа (усі ОС);
  * LibreHardwareMonitor (HTTP-сервер, data.json) — температури CPU/GPU,
    завантаження GPU, потужність (Windows);
  * NVML (пакет nvidia-ml-py) — резервне джерело для відеокарт NVIDIA.
"""

from __future__ import annotations

import json
import platform
import re
import socket
import time
import urllib.request
from dataclasses import dataclass

import psutil

try:  # NVML необов'язковий: працює лише з відеокартами NVIDIA
    import pynvml  # type: ignore
except ImportError:  # pragma: no cover
    pynvml = None


# --------------------------------------------------------------------------
# LibreHardwareMonitor
# --------------------------------------------------------------------------

@dataclass
class LhmSensor:
    sensor_id: str      # наприклад "/intelcpu/0/temperature/0"
    name: str           # наприклад "CPU Package"
    type: str           # Temperature / Load / Power / SmallData / ...
    value: float | None
    hardware: str       # назва пристрою, наприклад "Intel Core i7-9750H"


_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def parse_lhm_value(text: str) -> float | None:
    """'61,0 °C' -> 61.0;  '6 144,0 MB' -> 6144.0;  '6,144.0 MB' -> 6144.0"""
    if not text:
        return None
    s = text.replace(" ", "").replace(" ", "").replace(" ", "")
    if "," in s and "." in s:  # один із символів — роздільник тисяч
        thousands = "," if s.index(",") < s.index(".") else "."
        s = s.replace(thousands, "")
    m = _NUM_RE.search(s)
    if not m:
        return None
    return float(m.group(0).replace(",", "."))


class LhmSource:
    """Читає дані з вбудованого веб-сервера LibreHardwareMonitor."""

    RETRY_AFTER_S = 10.0

    def __init__(self, url: str, timeout: float = 0.5):
        self.url = url
        self.timeout = timeout
        self.available = False
        self._next_try = 0.0

    def read(self) -> list[LhmSensor] | None:
        now = time.monotonic()
        if not self.available and now < self._next_try:
            return None
        try:
            with urllib.request.urlopen(self.url, timeout=self.timeout) as resp:
                tree = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception:
            self.available = False
            self._next_try = now + self.RETRY_AFTER_S
            return None
        self.available = True
        sensors: list[LhmSensor] = []
        self._walk(tree, [], sensors)
        return sensors

    def _walk(self, node: dict, path: list[str], out: list[LhmSensor]) -> None:
        children = node.get("Children") or []
        sensor_id = node.get("SensorId")
        if sensor_id and not children:
            # шлях: [..., пристрій, група ("Temperatures"), датчик]
            hardware = path[-2] if len(path) >= 2 else ""
            out.append(LhmSensor(
                sensor_id=str(sensor_id),
                name=str(node.get("Text", "")),
                type=str(node.get("Type", "")),
                value=parse_lhm_value(str(node.get("Value", ""))),
                hardware=hardware,
            ))
            return
        for child in children:
            self._walk(child, path + [str(node.get("Text", ""))], out)


_CPU_ID = re.compile(r"^/(intelcpu|amdcpu|cpu)/")
_GPU_ID = re.compile(r"^/(gpu-nvidia|gpu-amd|gpu-intel[\w-]*|nvidiagpu|atigpu)/")


def _kind(sensor: LhmSensor) -> str:
    """Тип датчика: з поля Type, або з SensorId для старих версій LHM."""
    if sensor.type:
        return sensor.type.lower()
    parts = sensor.sensor_id.strip("/").split("/")
    return parts[2].lower() if len(parts) >= 3 else ""


def _pick(sensors: list[LhmSensor], kind: str, preferred: list[str],
          fallback_max: bool = True) -> float | None:
    candidates = [s for s in sensors if _kind(s) == kind and s.value is not None]
    by_name = {s.name.lower(): s.value for s in candidates}
    for name in preferred:
        if name.lower() in by_name:
            return by_name[name.lower()]
    if fallback_max and candidates:
        return max(s.value for s in candidates)  # type: ignore[arg-type]
    return None


def extract_cpu(sensors: list[LhmSensor]) -> dict:
    cpu = [s for s in sensors if _CPU_ID.match(s.sensor_id)]
    # реальна частота ядер (psutil у Windows показує лише базову частоту)
    clocks = [s.value for s in cpu if _kind(s) == "clock" and s.value
              and re.match(r"^(CPU )?Core #\d+$", s.name)]
    return {
        "temp": _pick(cpu, "temperature",
                      ["CPU Package", "Core (Tctl/Tdie)", "Core (Tctl)", "Tdie",
                       "Core Average", "Core Max"]),
        "power": _pick(cpu, "power", ["CPU Package", "Package"], fallback_max=False),
        "freq": round(sum(clocks) / len(clocks)) if clocks else None,
        "name": cpu[0].hardware if cpu else None,
    }


def extract_gpu(sensors: list[LhmSensor]) -> dict | None:
    gpu_all = [s for s in sensors if _GPU_ID.match(s.sensor_id)]
    if not gpu_all:
        return None
    # дискретна відеокарта важливіша за вбудовану
    discrete = [s for s in gpu_all if "intel" not in s.sensor_id]
    gpu_sensors = discrete or gpu_all
    first_id = "/".join(gpu_sensors[0].sensor_id.split("/")[:3])
    gpu = [s for s in gpu_sensors if s.sensor_id.startswith(first_id + "/")]
    return {
        "name": gpu[0].hardware,
        "load": _pick(gpu, "load", ["GPU Core"], fallback_max=False),
        "temp": _pick(gpu, "temperature", ["GPU Core", "GPU Hot Spot"]),
        "mem_used": _pick(gpu, "smalldata", ["GPU Memory Used", "D3D Dedicated Memory Used"],
                          fallback_max=False),
        "mem_total": _pick(gpu, "smalldata", ["GPU Memory Total"], fallback_max=False),
        "power": _pick(gpu, "power", ["GPU Package", "GPU Power"], fallback_max=False),
    }


# --------------------------------------------------------------------------
# NVML (NVIDIA)
# --------------------------------------------------------------------------

class NvmlSource:
    """Відеокарта NVIDIA через NVML.

    На ноутбуках з перемиканням графіки (Optimus), коли відеокарта переходить
    в енергоощадний стан, драйвер починає повертати NVMLError_Unknown для
    завантаження, а запит потужності займає ~350 мс. Перепідключення до NVML
    відновлює читання, але саме триває ~500 мс, тому:
      * перепідключаємося не частіше ніж раз на REINIT_EVERY_S секунд;
      * якщо завантаження не прочиталося, потужність не запитуємо.
    Так один замір ніколи не займає більше кількох мілісекунд у звичайному режимі.
    """

    REINIT_EVERY_S = 30.0

    def __init__(self):
        self.available = False
        self.handle = None
        self.name = None
        self._last_init = 0.0
        self.present = False   # чи була відеокарта NVIDIA взагалі
        if pynvml is None:
            return
        self.present = self._init()

    def _init(self) -> bool:
        self._last_init = time.monotonic()
        try:
            if self.handle is not None:
                try:
                    pynvml.nvmlShutdown()
                except Exception:
                    pass
            pynvml.nvmlInit()
            self.handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(self.handle)
            self.name = name.decode() if isinstance(name, bytes) else name
            self.available = True
        except Exception:
            self.available = False
        return self.available

    def read(self) -> dict | None:
        if not self.present:
            return None
        reinit_allowed = time.monotonic() - self._last_init >= self.REINIT_EVERY_S
        if not self.available:
            if not reinit_allowed or not self._init():
                return None
            reinit_allowed = False
        out = self._read_once()
        if (out["load"] is None or out["temp"] is None) and reinit_allowed and self._init():
            out = self._read_once()  # драйвер «завис» — перепідключилися і читаємо ще раз
        return out

    def _read_once(self) -> dict:
        h = self.handle
        out: dict = {"name": self.name}
        try:
            out["load"] = float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)
        except Exception:
            out["load"] = None
        try:
            out["temp"] = float(pynvml.nvmlDeviceGetTemperature(h, pynvml.NVML_TEMPERATURE_GPU))
        except Exception:
            out["temp"] = None
        try:
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            out["mem_used"] = round(mem.used / 2**20, 1)
            out["mem_total"] = round(mem.total / 2**20, 1)
        except Exception:
            out["mem_used"] = out["mem_total"] = None
        out["power"] = None
        if out["load"] is not None:   # у «сплячому» стані цей запит дуже повільний
            try:
                out["power"] = round(pynvml.nvmlDeviceGetPowerUsage(h) / 1000.0, 1)
            except Exception:
                pass
        return out


# --------------------------------------------------------------------------
# Збирач
# --------------------------------------------------------------------------

def cpu_model_name() -> str:
    if platform.system() == "Windows":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                 r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    elif platform.system() == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or "CPU"


def _r(x: float | None, nd: int = 1) -> float | None:
    return None if x is None else round(float(x), nd)


class Collector:
    def __init__(self, lhm_url: str | None, use_nvml: bool = True):
        self.lhm = LhmSource(lhm_url) if lhm_url else None
        if self.lhm:
            self.lhm.read()  # перевірка доступності, щоб info() одразу була правильною
        self.nvml = NvmlSource() if use_nvml else None
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)
        self._net_prev = (time.monotonic(), psutil.net_io_counters())
        self._parts: list[str] = []
        self._parts_at = 0.0
        self._cpu_name = cpu_model_name()
        self._gpu_name: str | None = None

    # ---- статична інформація (публікується з retain) ----
    def info(self) -> dict:
        vm = psutil.virtual_memory()
        return {
            "hostname": socket.gethostname(),
            "os": f"{platform.system()} {platform.release()}",
            "cpu": self._cpu_name,
            "cores": psutil.cpu_count(logical=False),
            "threads": psutil.cpu_count(logical=True),
            "ram_total": vm.total,
            "gpu": self._gpu_name or (self.nvml.name if self.nvml and self.nvml.available else None),
            "sources": {
                "psutil": True,
                "lhm": bool(self.lhm and self.lhm.available),
                "nvml": bool(self.nvml and self.nvml.available),
            },
        }

    # ---- один замір ----
    def sample(self) -> dict:
        now = time.monotonic()

        cpu_load = psutil.cpu_percent(interval=None)
        cores = psutil.cpu_percent(interval=None, percpu=True)
        freq = psutil.cpu_freq()
        cpu = {
            "load": _r(cpu_load),
            "temp": None,
            "freq": round(freq.current) if freq else None,
            "power": None,
            "cores": [_r(c, 0) for c in cores],
        }

        gpu: dict | None = None
        sensors = self.lhm.read() if self.lhm else None
        if sensors:
            lhm_cpu = extract_cpu(sensors)
            cpu["temp"] = _r(lhm_cpu["temp"])
            cpu["power"] = _r(lhm_cpu["power"])
            if lhm_cpu["freq"]:
                cpu["freq"] = lhm_cpu["freq"]
            gpu = extract_gpu(sensors)
        if cpu["temp"] is None:
            cpu["temp"] = _r(self._linux_cpu_temp())
        if gpu is None and self.nvml:
            gpu = self.nvml.read()
        if gpu:
            gpu = {k: (_r(v) if isinstance(v, (int, float)) else v) for k, v in gpu.items()}
            self._gpu_name = gpu.get("name") or self._gpu_name

        vm = psutil.virtual_memory()
        ram = {"used": vm.total - vm.available, "total": vm.total, "percent": _r(vm.percent)}

        net_now = psutil.net_io_counters()
        t0, n0 = self._net_prev
        dt = max(now - t0, 1e-3)
        net = {
            "up": round(max(net_now.bytes_sent - n0.bytes_sent, 0) / dt),
            "down": round(max(net_now.bytes_recv - n0.bytes_recv, 0) / dt),
        }
        self._net_prev = (now, net_now)

        return {
            "cpu": cpu,
            "gpu": gpu,
            "ram": ram,
            "disks": self._disks(now),
            "net": net,
            "uptime": round(time.time() - psutil.boot_time()),
        }

    def _disks(self, now: float) -> list[dict]:
        if now - self._parts_at > 60 or not self._parts:
            self._parts = [p.mountpoint for p in psutil.disk_partitions(all=False)
                           if p.fstype and "cdrom" not in p.opts]
            self._parts_at = now
        out = []
        for mount in self._parts:
            try:
                u = psutil.disk_usage(mount)
            except (PermissionError, OSError):
                continue
            out.append({"mount": mount, "used": u.used, "total": u.total, "percent": _r(u.percent)})
        return out

    @staticmethod
    def _linux_cpu_temp() -> float | None:
        fn = getattr(psutil, "sensors_temperatures", None)
        if not fn:
            return None
        try:
            temps = fn()
        except Exception:
            return None
        for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
            if key in temps and temps[key]:
                return max(t.current for t in temps[key])
        return None
