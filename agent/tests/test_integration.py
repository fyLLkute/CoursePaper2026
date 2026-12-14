"""Інтеграційні тести: агент як окремий процес + брокер Mosquitto + MQTT-клієнт.

Потрібен запущений брокер на localhost:1883 (docker compose up -d у папці broker),
інакше тести пропускаються.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt
import pytest

AGENT_DIR = Path(__file__).resolve().parents[1]
BROKER = ("localhost", 1883)


def _broker_up() -> bool:
    try:
        socket.create_connection(BROKER, timeout=1).close()
        return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _broker_up(), reason="брокер MQTT не запущено")


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Collector:
    """MQTT-клієнт, що збирає всі повідомлення тестового ПК (імітує телефон)."""

    def __init__(self, base: str):
        self.base = base
        self.msgs: list[tuple[float, str, bytes, bool]] = []
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"test-{uuid.uuid4().hex[:6]}")
        self.c.on_message = lambda c, u, m: self.msgs.append((time.time(), m.topic, m.payload, m.retain))
        self.c.connect(*BROKER)
        self.c.subscribe(f"{base}/#", qos=1)
        self.c.loop_start()

    def of(self, sub):
        return [m for m in self.msgs if m[1] == f"{self.base}/{sub}"]

    def wait(self, sub, pred=lambda m: True, timeout=8.0):
        end = time.time() + timeout
        while time.time() < end:
            hit = [m for m in self.of(sub) if pred(m)]
            if hit:
                return hit[-1]
            time.sleep(0.05)
        raise AssertionError(f"не дочекалися {self.base}/{sub}")

    def close(self):
        self.c.loop_stop()
        self.c.disconnect()


@pytest.fixture()
def running_agent(tmp_path):
    pc_id = f"itest-{uuid.uuid4().hex[:6]}"
    port = _free_port()
    cfg = {
        "pc_id": pc_id, "display_name": "Integration test", "interval_s": 0.5,
        "mqtt": {"host": BROKER[0], "port": BROKER[1], "keepalive": 5},
        "lhm_url": "", "use_nvml": False,
        "web": {"enabled": True, "port": port},
        "history": {"minutes": 5, "publish_every_s": 2, "step_s": 1},
        "alerts": {"ram_percent": {"warn": 1, "crit": 2, "sustain_s": 0}},   # спрацює одразу
    }
    (tmp_path / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    env = {**os.environ, "PCMON_CONFIG": str(tmp_path / "config.json"), "PYTHONIOENCODING": "utf-8"}
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    base = f"pcmon/{pc_id}"
    col = Collector(base)
    proc = subprocess.Popen([sys.executable, "-u", str(AGENT_DIR / "agent.py")], cwd=AGENT_DIR, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags)
    yield {"proc": proc, "col": col, "base": base, "port": port, "dir": tmp_path}
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=5)
    # прибираємо retained-повідомлення тестового ПК
    for sub in ("status", "info", "history", "alerts"):
        col.c.publish(f"{base}/{sub}", b"", qos=1, retain=True).wait_for_publish(2)
    col.close()


def test_agent_publishes_all_topics(running_agent):
    col = running_agent["col"]
    col.wait("status", lambda m: m[2] == b"online")
    info = json.loads(col.wait("info")[2])
    for key in ("hostname", "cpu", "threads", "ram_total", "thresholds", "agent_version"):
        assert key in info
    tel = json.loads(col.wait("telemetry")[2])
    assert {"seq", "ts", "cpu", "ram", "disks", "net", "alerts"} <= tel.keys()
    assert 0 <= tel["cpu"]["load"] <= 100 and tel["ram"]["total"] > 0
    hist = json.loads(col.wait("history", lambda m: b'"points":[[' in m[2])[2])
    assert hist["fields"][0] == "t" and len(hist["points"][0]) == len(hist["fields"])


def test_telemetry_sequence_has_no_gaps(running_agent):
    col = running_agent["col"]
    time.sleep(5)
    seqs = [json.loads(m[2])["seq"] for m in col.of("telemetry")]
    assert len(seqs) >= 8
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))


def test_alert_event_and_retained_log(running_agent):
    col = running_agent["col"]
    ev = json.loads(col.wait("alert")[2])
    assert ev["metric"] == "ram_percent" and ev["level"] == "crit"
    log = json.loads(col.wait("alerts", lambda m: b"ram_percent" in m[2])[2])
    assert log["events"][-1]["metric"] == "ram_percent"
    tel = json.loads(col.wait("telemetry", lambda m: b'"alerts":{"ram' in m[2])[2])
    assert tel["alerts"] == {"ram_percent": "crit"}
    assert (running_agent["dir"] / "alerts_log.json").exists()   # журнал збережено на диск


def test_ping_pong_round_trip(running_agent):
    col = running_agent["col"]
    col.wait("status", lambda m: m[2] == b"online")
    time.sleep(0.5)
    payload = json.dumps({"c": "itest", "t": time.perf_counter()})
    col.c.publish(f"{running_agent['base']}/ping", payload)
    pong = col.wait("pong")
    assert json.loads(pong[2])["c"] == "itest"
    rtt_ms = (time.perf_counter() - json.loads(pong[2])["t"]) * 1000
    assert rtt_ms < 200


def test_web_server_serves_app_and_config(running_agent):
    col = running_agent["col"]
    col.wait("status", lambda m: m[2] == b"online")
    port = running_agent["port"]
    html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3).read().decode("utf-8")
    assert "PC Monitor" in html
    cfg = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/agent-config.json", timeout=3).read())
    assert cfg["pc_id"] == running_agent["base"].split("/")[1] and cfg["topic_prefix"] == "pcmon"


def test_graceful_stop_publishes_offline(running_agent):
    col, proc = running_agent["col"], running_agent["proc"]
    col.wait("status", lambda m: m[2] == b"online")
    proc.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
    proc.wait(timeout=10)
    col.wait("status", lambda m: m[2] == b"offline", timeout=5)


def test_last_will_on_crash(running_agent):
    col, proc = running_agent["col"], running_agent["proc"]
    col.wait("status", lambda m: m[2] == b"online")
    t0 = time.time()
    proc.kill()                                   # аварійне завершення без «offline» від агента
    msg = col.wait("status", lambda m: m[2] == b"offline", timeout=15)
    assert msg[0] - t0 < 10                       # брокер опублікував Last Will
