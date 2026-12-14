"""Модульні тести агента: розбір даних датчиків, попередження, історія, налаштування."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402
from alerts import AlertEngine  # noqa: E402
from sensors import LhmSource, extract_cpu, extract_gpu, parse_lhm_value  # noqa: E402


# ---------------------------------------------------------------- розбір значень LHM

def test_parse_lhm_value_formats():
    assert parse_lhm_value("61,0 °C") == 61.0          # українська локаль
    assert parse_lhm_value("61.5 °C") == 61.5          # англійська локаль
    assert parse_lhm_value("6 144,0 MB") == 6144.0     # пробіл як роздільник тисяч
    assert parse_lhm_value("6,144.0 MB") == 6144.0     # кома як роздільник тисяч
    assert parse_lhm_value("4 187,1 MHz") == 4187.1  # нерозривний пробіл
    assert parse_lhm_value("") is None
    assert parse_lhm_value("n/a") is None


def _sensor(sid, name, typ, value):
    return {"Text": name, "Value": value, "SensorId": sid, "Type": typ, "Children": []}


SAMPLE_TREE = {"Text": "Sensor", "Children": [{"Text": "PC", "Children": [
    {"Text": "Intel Core i7-10750H", "Children": [
        {"Text": "Clocks", "Children": [
            _sensor("/intelcpu/0/clock/0", "Bus Speed", "Clock", "99,7 MHz"),
            _sensor("/intelcpu/0/clock/1", "CPU Core #1", "Clock", "4 200,0 MHz"),
            _sensor("/intelcpu/0/clock/2", "CPU Core #2", "Clock", "4 000,0 MHz")]},
        {"Text": "Temperatures", "Children": [
            _sensor("/intelcpu/0/temperature/0", "Core Max", "Temperature", "79,0 °C"),
            _sensor("/intelcpu/0/temperature/8", "CPU Package", "Temperature", "81,0 °C")]},
        {"Text": "Powers", "Children": [
            _sensor("/intelcpu/0/power/0", "CPU Package", "Power", "31,4 W")]}]},
    {"Text": "Intel UHD Graphics", "Children": [{"Text": "Load", "Children": [
        _sensor("/gpu-intel-integrated/0/load/0", "D3D 3D", "Load", "5,0 %")]}]},
    {"Text": "NVIDIA GeForce GTX 1660 Ti", "Children": [
        {"Text": "Temperatures", "Children": [
            _sensor("/gpu-nvidia/0/temperature/0", "GPU Core", "Temperature", "53,0 °C")]},
        {"Text": "Load", "Children": [_sensor("/gpu-nvidia/0/load/0", "GPU Core", "Load", "37,0 %")]},
        {"Text": "Data", "Children": [
            _sensor("/gpu-nvidia/0/smalldata/1", "GPU Memory Used", "SmallData", "1 024,0 MB"),
            _sensor("/gpu-nvidia/0/smalldata/2", "GPU Memory Total", "SmallData", "6 144,0 MB")]}]},
]}]}


def _sensors():
    out = []
    LhmSource("http://unused")._walk(SAMPLE_TREE, [], out)
    return out


def test_extract_cpu_prefers_package_and_averages_core_clocks():
    cpu = extract_cpu(_sensors())
    assert cpu["temp"] == 81.0           # CPU Package, а не Core Max
    assert cpu["power"] == 31.4
    assert cpu["freq"] == 4100           # середнє ядер, Bus Speed не враховано
    assert cpu["name"] == "Intel Core i7-10750H"


def test_extract_gpu_prefers_discrete_card():
    gpu = extract_gpu(_sensors())
    assert gpu["name"] == "NVIDIA GeForce GTX 1660 Ti"
    assert (gpu["load"], gpu["temp"]) == (37.0, 53.0)
    assert (gpu["mem_used"], gpu["mem_total"]) == (1024.0, 6144.0)


def test_extract_gpu_absent():
    assert extract_gpu([]) is None


# ---------------------------------------------------------------- NVML: обмеження перепідключень

class FakeNvml:
    """Імітація драйвера, що «засинає»: завантаження не читається, поки не перепідключитися."""
    NVML_TEMPERATURE_GPU = 0

    def __init__(self):
        self.inits = 0
        self.util_ok = True
        self.power_calls = 0

    def nvmlInit(self):
        self.inits += 1
        self.util_ok = True

    def nvmlShutdown(self):
        pass

    def nvmlDeviceGetHandleByIndex(self, i):
        return object()

    def nvmlDeviceGetName(self, h):
        return "Fake GPU"

    def nvmlDeviceGetUtilizationRates(self, h):
        if not self.util_ok:
            raise RuntimeError("Unknown Error")
        self.util_ok = False            # після першого виклику «засинає»
        return type("U", (), {"gpu": 7})()

    def nvmlDeviceGetTemperature(self, h, s):
        return 50

    def nvmlDeviceGetMemoryInfo(self, h):
        return type("M", (), {"used": 2**30, "total": 6 * 2**30})()

    def nvmlDeviceGetPowerUsage(self, h):
        self.power_calls += 1
        return 15000


def test_nvml_reinit_is_rate_limited(monkeypatch):
    import sensors
    fake = FakeNvml()
    monkeypatch.setattr(sensors, "pynvml", fake)
    clock = [1000.0]
    monkeypatch.setattr(sensors.time, "monotonic", lambda: clock[0])
    src = sensors.NvmlSource()
    assert src.read()["load"] == 7.0              # перший замір успішний
    clock[0] += 1
    out = src.read()                              # драйвер «заснув», 1 с < 30 с
    assert out["load"] is None and out["temp"] == 50.0
    assert out["power"] is None                   # повільний запит потужності пропущено
    assert fake.inits == 1                        # без перепідключення
    clock[0] += 30
    assert src.read()["load"] == 7.0              # минуло 30 с — перепідключилися
    assert fake.inits == 2


# ---------------------------------------------------------------- попередження

TH = {"cpu_temp": {"warn": 75, "crit": 85, "hysteresis": 3, "sustain_s": 3}}


def _s(temp):
    return {"cpu": {"temp": temp}, "ram": {}}


def test_alert_requires_sustain_time():
    e = AlertEngine(TH)
    assert e.update(_s(90), now=0) == []        # пік щойно почався
    assert e.update(_s(90), now=2) == []        # ще не 3 с
    ev = e.update(_s(90), now=3)
    assert len(ev) == 1 and ev[0]["level"] == "crit" and ev[0]["prev"] == "ok"


def test_short_spike_is_ignored():
    e = AlertEngine(TH)
    e.update(_s(95), now=0)
    e.update(_s(95), now=1)
    assert e.update(_s(60), now=2) == []        # пік тривав < 3 с
    assert e.active() == {}


def test_hysteresis_keeps_level_near_threshold():
    e = AlertEngine({"cpu_temp": {**TH["cpu_temp"], "sustain_s": 0}})
    e.update(_s(86), now=0)
    assert e.active() == {"cpu_temp": "crit"}
    assert e.update(_s(83), now=1) == []        # 83 > 85 − 3: рівень тримається
    ev = e.update(_s(81), now=2)                # 81 ≤ 82: знижується до warn
    assert ev[0]["level"] == "warn"
    ev = e.update(_s(70), now=3)
    assert ev[0]["level"] == "ok" and ev[0]["message"].startswith("Норма:")


def test_disabled_and_missing_metrics():
    e = AlertEngine({"gpu_temp": {"warn": 1, "crit": 2, "enabled": False},
                     "cpu_temp": {"warn": 75, "crit": 85, "sustain_s": 0}})
    assert e.update({"cpu": {"temp": None}, "gpu": {"temp": 99}, "ram": {}}, now=0) == []


def test_disk_metric_uses_fullest_disk():
    e = AlertEngine({"disk_percent": {"warn": 90, "crit": 97, "sustain_s": 0}})
    ev = e.update({"cpu": {}, "ram": {}, "disks": [{"percent": 20}, {"percent": 93}]}, now=0)
    assert ev[0]["level"] == "warn" and ev[0]["value"] == 93


# ---------------------------------------------------------------- історія та налаштування

def test_downsample_averages_buckets_and_skips_none():
    pts = [[0, 10, None, 1, 1, 50, 0, 0], [1000, 20, 60, 3, 3, 50, 0, 0], [5000, 30, 70, 5, 5, 60, 10, 10]]
    out = agent.downsample(pts, 5000)
    assert len(out) == 2
    assert out[0][1] == 15.0 and out[0][2] == 60.0   # (10+20)/2; None пропущено
    assert out[1][0] == 5000


def test_make_pc_id():
    assert agent.make_pc_id("DESKTOP-P2NN693") == "desktop-p2nn693"
    assert agent.make_pc_id("Мій ПК #1") == "1"
    assert agent.make_pc_id("!!!") == "pc"


def test_load_config_merges_defaults(tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"interval_s": 2, "mqtt": {"host": "broker.local"},
                                    "alerts": {"cpu_temp": {"warn": 70}}}), encoding="utf-8")
    monkeypatch.setattr(agent, "CONFIG_PATH", cfg_path)
    cfg = agent.load_config()
    assert cfg["interval_s"] == 2
    assert cfg["mqtt"]["host"] == "broker.local" and cfg["mqtt"]["port"] == 1883
    assert cfg["alerts"]["cpu_temp"] == {"warn": 70, "crit": 85, "hysteresis": 3, "sustain_s": 3}
    assert "ram_percent" not in cfg["alerts"]        # лише пороги, які задав користувач


def test_load_config_creates_default_file(tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.json"
    monkeypatch.setattr(agent, "CONFIG_PATH", cfg_path)
    cfg = agent.load_config()
    assert cfg_path.exists() and cfg["mqtt"]["topic_prefix"] == "pcmon"
