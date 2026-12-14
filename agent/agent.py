"""PC Monitor — агент телеметрії ПК.

Щосекунди збирає показники ПК і публікує їх у MQTT-брокер.
Додатково роздає веб-застосунок для телефона (папка ../web) на порту 8080.

Топіки MQTT (prefix за замовчуванням "pcmon"):
  <prefix>/<pc_id>/status     "online" / "offline"   (retain, Last Will)
  <prefix>/<pc_id>/info       статична інформація     (retain)
  <prefix>/<pc_id>/telemetry  поточний замір, JSON    (щосекунди)
  <prefix>/<pc_id>/history    історія за 30 хв        (retain, раз на 15 с)
  <prefix>/<pc_id>/alert      події попереджень       (QoS 1)
  <prefix>/<pc_id>/alerts     останні 20 подій        (retain)
  <prefix>/<pc_id>/ping       ← телефон надсилає мітку часу
  <prefix>/<pc_id>/pong       → агент одразу повертає її (вимір затримки «туди-назад»)

Запуск:  py agent.py            (налаштування — у config.json поруч)
"""

from __future__ import annotations

import copy
import csv
import json
import os
import re
import signal
import socket
import sys
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import paho.mqtt.client as mqtt
import psutil

from alerts import AlertEngine
from sensors import Collector

AGENT_VERSION = "0.2.0"

FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
WEB_DIR = (Path(getattr(sys, "_MEIPASS", BASE_DIR)) / "web") if FROZEN else BASE_DIR.parent / "web"
CONFIG_PATH = Path(os.environ.get("PCMON_CONFIG") or BASE_DIR / "config.json")
ALERT_LOG_PATH = CONFIG_PATH.with_name("alerts_log.json")  # поруч із config.json
ALERT_LOG_SIZE = 20

DEFAULT_CONFIG: dict = {
    "pc_id": "",                       # порожньо = ім'я комп'ютера
    "display_name": "",                # як показувати ПК у застосунку
    "interval_s": 1.0,
    "mqtt": {
        "host": "localhost",
        "port": 1883,
        "username": "",
        "password": "",
        "tls": False,                  # true для хмарного брокера (порт 8883)
        "topic_prefix": "pcmon",
        "keepalive": 30,
    },
    "lhm_url": "http://localhost:8085/data.json",
    "use_nvml": True,
    "web": {
        "enabled": True,
        "port": 8080,
        "broker_ws_url": "",           # порожньо = ws://<адреса ПК>:9001
    },
    "history": {
        "minutes": 30,
        "publish_every_s": 15,
        "step_s": 5,
    },
    "csv_log": {
        "enabled": False,
        "dir": "logs",
    },
    "alerts": {
        "cpu_temp":     {"warn": 75, "crit": 85, "hysteresis": 3, "sustain_s": 3},
        "gpu_temp":     {"warn": 75, "crit": 85, "hysteresis": 3, "sustain_s": 3},
        "cpu_load":     {"warn": 90, "crit": 98, "hysteresis": 5, "sustain_s": 10},
        "gpu_load":     {"warn": 95, "crit": 99, "hysteresis": 5, "sustain_s": 10, "enabled": False},
        "ram_percent":  {"warn": 85, "crit": 95, "hysteresis": 3, "sustain_s": 5},
        "disk_percent": {"warn": 90, "crit": 97, "hysteresis": 1, "sustain_s": 5},
    },
}


# --------------------------------------------------------------------------
# Налаштування
# --------------------------------------------------------------------------

def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False),
                               encoding="utf-8")
        print(f"[i] Створено файл налаштувань: {CONFIG_PATH}")
        return copy.deepcopy(DEFAULT_CONFIG)
    user = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
    if not isinstance(user.get("alerts"), dict):
        user.pop("alerts", None)
    cfg = _merge(DEFAULT_CONFIG, user)
    if "alerts" in user:  # пороги беремо лише ті, що вказав користувач
        cfg["alerts"] = _merge({k: v for k, v in DEFAULT_CONFIG["alerts"].items()
                                if k in user["alerts"]}, user["alerts"])
    return cfg


def make_pc_id(raw: str) -> str:
    pc_id = re.sub(r"[^a-z0-9_-]+", "-", (raw or socket.gethostname()).lower()).strip("-")
    return pc_id or "pc"


def lan_addresses() -> list[str]:
    addrs = []
    try:  # основна адреса: UDP-«з'єднання» нічого не надсилає
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        addrs.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    for name, items in psutil.net_if_addrs().items():
        for a in items:
            if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                if a.address not in addrs:
                    addrs.append(a.address)
    return addrs


# --------------------------------------------------------------------------
# Вбудований веб-сервер (роздає застосунок для телефона)
# --------------------------------------------------------------------------

class WebHandler(SimpleHTTPRequestHandler):
    agent_config: dict = {}
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".webmanifest": "application/manifest+json",
                      ".js": "text/javascript", ".svg": "image/svg+xml"}

    def do_GET(self):  # noqa: N802
        if self.path.split("?")[0] == "/agent-config.json":
            body = json.dumps(self.agent_config, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):  # тиша в консолі
        pass


def start_web_server(cfg: dict, pc_id: str) -> ThreadingHTTPServer | None:
    if not WEB_DIR.exists():
        print(f"[!] Папку веб-застосунку не знайдено: {WEB_DIR}")
        return None
    WebHandler.agent_config = {
        "pc_id": pc_id,
        "topic_prefix": cfg["mqtt"]["topic_prefix"],
        "broker_ws_url": cfg["web"]["broker_ws_url"],
        "broker_ws_port": 9001,
    }
    handler = partial(WebHandler, directory=str(WEB_DIR))
    port = int(cfg["web"]["port"])
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    except OSError as e:
        print(f"[!] Не вдалося запустити веб-сервер на порту {port}: {e}")
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[i] Веб-застосунок: відкрийте на телефоні (та сама Wi-Fi мережа):")
    for ip in lan_addresses():
        print(f"      http://{ip}:{port}")
    print(f"    на цьому ПК: http://localhost:{port}")
    return server


# --------------------------------------------------------------------------
# Історія та CSV-журнал
# --------------------------------------------------------------------------

HISTORY_FIELDS = ["t", "cpu_load", "cpu_temp", "gpu_load", "gpu_temp", "ram", "net_up", "net_down"]


def history_point(ts_ms: int, s: dict) -> list:
    g = s.get("gpu") or {}
    return [ts_ms, s["cpu"]["load"], s["cpu"]["temp"], g.get("load"), g.get("temp"),
            s["ram"]["percent"], s["net"]["up"], s["net"]["down"]]


def downsample(points: list[list], step_ms: int) -> list[list]:
    """Усереднює точки по інтервалах step_ms (None-значення пропускаються)."""
    buckets: dict[int, list[list]] = {}
    for p in points:
        buckets.setdefault(p[0] // step_ms, []).append(p)
    out = []
    for key in sorted(buckets):
        group = buckets[key]
        row = [group[-1][0]]
        for i in range(1, len(HISTORY_FIELDS)):
            vals = [g[i] for g in group if g[i] is not None]
            row.append(round(sum(vals) / len(vals), 1) if vals else None)
        out.append(row)
    return out


class CsvLogger:
    HEADER = ["time", "cpu_load", "cpu_temp", "cpu_power", "gpu_load", "gpu_temp",
              "gpu_power", "ram_percent", "net_up_Bps", "net_down_Bps"]

    def __init__(self, folder: Path):
        self.folder = folder
        self.folder.mkdir(parents=True, exist_ok=True)
        self._day = None
        self._file = None
        self._writer = None

    def write(self, ts: datetime, s: dict) -> None:
        day = ts.strftime("%Y-%m-%d")
        if day != self._day:
            if self._file:
                self._file.close()
            path = self.folder / f"telemetry_{day}.csv"
            new = not path.exists()
            self._file = open(path, "a", newline="", encoding="utf-8")
            self._writer = csv.writer(self._file)
            if new:
                self._writer.writerow(self.HEADER)
            self._day = day
        g = s.get("gpu") or {}
        self._writer.writerow([ts.isoformat(timespec="seconds"), s["cpu"]["load"], s["cpu"]["temp"],
                               s["cpu"]["power"], g.get("load"), g.get("temp"), g.get("power"),
                               s["ram"]["percent"], s["net"]["up"], s["net"]["down"]])
        self._file.flush()

    def close(self):
        if self._file:
            self._file.close()


# --------------------------------------------------------------------------
# Агент
# --------------------------------------------------------------------------

class Agent:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.pc_id = make_pc_id(cfg["pc_id"])
        m = cfg["mqtt"]
        self.base = f"{m['topic_prefix'].strip('/')}/{self.pc_id}"
        self.interval = max(float(cfg["interval_s"]), 0.2)
        self.collector = Collector(cfg.get("lhm_url") or None, bool(cfg.get("use_nvml", True)))
        self.alerts = AlertEngine(cfg.get("alerts") or {})
        h = cfg["history"]
        self.history: deque[list] = deque(maxlen=int(h["minutes"] * 60 / self.interval) + 10)
        self.csv = CsvLogger(BASE_DIR / cfg["csv_log"]["dir"]) if cfg["csv_log"]["enabled"] else None
        self.seq = 0
        self.connected = threading.Event()
        self.stop = threading.Event()
        self.alert_log: deque[dict] = deque(self._load_alert_log(), maxlen=ALERT_LOG_SIZE)

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"pcmon-agent-{self.pc_id}-{uuid.uuid4().hex[:6]}")
        if m["username"]:
            self.client.username_pw_set(m["username"], m["password"] or None)
        if m["tls"]:
            self.client.tls_set()
        self.client.will_set(f"{self.base}/status", "offline", qos=1, retain=True)
        self.client.reconnect_delay_set(min_delay=1, max_delay=15)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    # ---- журнал попереджень (зберігається між перезапусками) ----
    @staticmethod
    def _load_alert_log() -> list[dict]:
        try:
            data = json.loads(ALERT_LOG_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _remember_alert(self, event: dict):
        self.alert_log.append(event)
        try:
            ALERT_LOG_PATH.write_text(json.dumps(list(self.alert_log), ensure_ascii=False, indent=1),
                                      encoding="utf-8")
        except OSError as e:
            print(f"[!] Не вдалося зберегти журнал попереджень: {e}")

    def publish_alert_log(self):
        # retain: телефон, відкритий пізніше, одразу бачить останні події
        self._pub("alerts", {"v": 1, "events": list(self.alert_log)}, qos=1, retain=True)

    # ---- MQTT ----
    def _on_message(self, client, userdata, msg):
        # ping -> pong: телефон міряє час «туди-назад» за своїм годинником
        if msg.topic == f"{self.base}/ping":
            client.publish(f"{self.base}/pong", msg.payload, qos=0)
    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"[!] Брокер відхилив підключення: {reason_code}")
            return
        print(f"[+] Підключено до брокера {self.cfg['mqtt']['host']}:{self.cfg['mqtt']['port']}")
        client.publish(f"{self.base}/status", "online", qos=1, retain=True)
        client.subscribe(f"{self.base}/ping", qos=0)
        self.publish_info()
        self.publish_history()
        self.publish_alert_log()
        self.connected.set()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        if self.connected.is_set():
            print(f"[-] Зв'язок з брокером втрачено ({reason_code}), перепідключення…")
        self.connected.clear()

    def _pub(self, sub: str, payload: dict, qos: int = 0, retain: bool = False):
        self.client.publish(f"{self.base}/{sub}",
                            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                            qos=qos, retain=retain)

    def publish_info(self):
        info = self.collector.info()
        info.update({
            "v": 1,
            "pc_id": self.pc_id,
            "display_name": self.cfg["display_name"] or info["hostname"],
            "interval": self.interval,
            "thresholds": self.cfg.get("alerts") or {},
            "agent_version": AGENT_VERSION,
        })
        self._pub("info", info, qos=1, retain=True)

    def publish_history(self):
        h = self.cfg["history"]
        pts = downsample(list(self.history), int(h["step_s"] * 1000))
        self._pub("history", {"v": 1, "fields": HISTORY_FIELDS, "step": h["step_s"], "points": pts},
                  qos=0, retain=True)

    # ---- головний цикл ----
    def run(self):
        m = self.cfg["mqtt"]
        print(f"PC Monitor agent {AGENT_VERSION}  |  ПК: {self.pc_id}  |  топіки: {self.base}/…")
        self.client.connect_async(m["host"], int(m["port"]), keepalive=int(m["keepalive"]))
        self.client.loop_start()
        if self.cfg["web"]["enabled"]:
            start_web_server(self.cfg, self.pc_id)

        src = self.collector.info()["sources"]
        print(f"[i] Джерела даних: psutil=так, LibreHardwareMonitor={'так' if src['lhm'] else 'ні'}, "
              f"NVML={'так' if src['nvml'] else 'ні'}")
        if not src["lhm"]:
            print("    (температура CPU недоступна без LibreHardwareMonitor — див. README)")

        last_info = last_hist = time.monotonic()
        lhm_was = src["lhm"]
        next_tick = time.monotonic()
        while not self.stop.is_set():
            next_tick += self.interval
            sample = self.collector.sample()
            now_dt = datetime.now()
            ts_ms = int(time.time() * 1000)
            self.seq += 1

            events = self.alerts.update(sample)
            telemetry = {"v": 1, "seq": self.seq, "ts": ts_ms, "interval": self.interval,
                         **sample, "alerts": self.alerts.active()}
            for ev in events:
                self._remember_alert({"ts": ts_ms, **ev})
                print(f"[{now_dt:%H:%M:%S}] {ev['message']}")
            if self.connected.is_set():
                self._pub("telemetry", telemetry)
                for ev in events:
                    self._pub("alert", {"ts": ts_ms, **ev}, qos=1)
                if events:
                    self.publish_alert_log()

            self.history.append(history_point(ts_ms, sample))
            if self.csv:
                self.csv.write(now_dt, sample)

            mono = time.monotonic()
            lhm_now = bool(self.collector.lhm and self.collector.lhm.available)
            if self.connected.is_set() and (mono - last_info > 60 or lhm_now != lhm_was):
                self.publish_info()
                last_info, lhm_was = mono, lhm_now
            if self.connected.is_set() and mono - last_hist > self.cfg["history"]["publish_every_s"]:
                self.publish_history()
                last_hist = mono

            delay = next_tick - time.monotonic()
            if delay < -self.interval:  # відстали (сон ПК тощо) — не наздоганяємо
                next_tick = time.monotonic()
            self.stop.wait(max(delay, 0))

    def shutdown(self):
        self.stop.set()
        if self.connected.is_set():
            info = self.client.publish(f"{self.base}/status", "offline", qos=1, retain=True)
            info.wait_for_publish(timeout=2)
        self.connected.clear()  # штатне відключення — без повідомлення про «втрату зв'язку»
        self.client.loop_stop()
        self.client.disconnect()
        if self.csv:
            self.csv.close()


def main():
    if os.name == "nt":  # коректний вивід кирилиці у консолі Windows
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    cfg = load_config()
    agent = Agent(cfg)
    signal.signal(signal.SIGINT, lambda *_: agent.stop.set())
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *_: agent.stop.set())
    try:
        agent.run()
    finally:
        print("\nЗупинка агента…")
        agent.shutdown()


if __name__ == "__main__":
    main()
