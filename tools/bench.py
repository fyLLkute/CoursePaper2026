"""Вимірювання характеристик системи PC Monitor (для розділу «Тестування»).

Команди:
  rtt      — затримка «туди-назад» ping→агент→pong (як у телефона), TCP і WebSocket
  fanout   — затримка доставки й втрати при N одночасних клієнтах (1…50)
  longrun  — тривале спостереження: втрати, джитер, розмір повідомлень, ресурси агента
  stress   — навантаження CPU і реакція попереджень
  restart  — перезапуск брокера: час відновлення зв'язку агента

Результати записуються у docs/measurements/<команда>.json.
Запуск:  agent\\.venv\\Scripts\\python.exe tools\\bench.py rtt
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import statistics
import subprocess
import threading
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt
import psutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "measurements"
PREFIX = "pcmon"


def client(transport="tcp", host="localhost"):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"bench-{uuid.uuid4().hex[:8]}",
                    transport=transport)
    port = 9001 if transport == "websockets" else 1883
    c.connect(host, port, keepalive=30)
    return c


def pct(values, p):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    f = int(k)
    return s[f] + (s[min(f + 1, len(s) - 1)] - s[f]) * (k - f)


def summary(values):
    return {"n": len(values), "min": min(values), "p50": pct(values, 50), "mean": statistics.fmean(values),
            "p95": pct(values, 95), "p99": pct(values, 99), "max": max(values)} if values else {"n": 0}


def save(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"збережено {OUT / (name + '.json')}")


def find_pc(timeout=5) -> str:
    """ID ПК, агент якого зараз онлайн."""
    found = []
    c = client()
    c.on_message = lambda c_, u, m: found.append(m.topic.split("/")[1]) if m.payload == b"online" else None
    c.subscribe(f"{PREFIX}/+/status")
    c.loop_start()
    end = time.time() + timeout
    while not found and time.time() < end:
        time.sleep(0.1)
    c.loop_stop()
    c.disconnect()
    if not found:
        raise SystemExit("Немає агента онлайн — запустіть agent.py")
    return found[0]


# ---------------------------------------------------------------------- rtt

def cmd_rtt(a):
    pc = a.pc or find_pc()
    res = {"pc": pc, "host": a.host, "count": a.count, "interval_s": a.interval}
    for transport in ("tcp", "websockets"):
        c = client(transport, a.host)
        me = uuid.uuid4().hex[:8]
        rtts, lock = [], threading.Lock()

        def on_msg(c_, u, m):
            d = json.loads(m.payload)
            if d.get("c") == me:
                with lock:
                    rtts.append((time.perf_counter() - d["t"]) * 1000)
        c.on_message = on_msg
        c.subscribe(f"{PREFIX}/{pc}/pong")
        c.loop_start()
        time.sleep(0.5)
        for _ in range(a.count):
            c.publish(f"{PREFIX}/{pc}/ping", json.dumps({"c": me, "t": time.perf_counter()}))
            time.sleep(a.interval)
        time.sleep(1)
        c.loop_stop()
        c.disconnect()
        res[transport] = {"rtt_ms": summary(rtts), "lost": a.count - len(rtts), "samples": rtts}
        print(transport, {k: round(v, 2) if isinstance(v, float) else v for k, v in summary(rtts).items()})
    save("rtt", res)


# ---------------------------------------------------------------------- fanout

def cmd_fanout(a):
    sample = (OUT / "sample_telemetry.json").read_bytes() if (OUT / "sample_telemetry.json").exists() else b"x" * 700
    topic = f"{PREFIX}/bench-fanout/telemetry"
    results = []
    for n in a.clients:
        subs, recv = [], [[] for _ in range(n)]
        for i in range(n):
            c = client("websockets", a.host)

            def on_msg(c_, u, m, i=i):
                t_recv = time.perf_counter()
                seq, t_sent = m.payload[:40].split(b"|")[:2]
                recv[i].append((int(seq), (t_recv - float(t_sent)) * 1000))
            c.on_message = on_msg
            c.subscribe(topic, qos=0)
            c.loop_start()
            subs.append(c)
        time.sleep(1.5)
        pub = client("tcp", a.host)
        pub.loop_start()
        for seq in range(a.messages):
            head = f"{seq}|{time.perf_counter():.6f}|".encode()
            pub.publish(topic, head + sample[len(head):], qos=0)
            time.sleep(1 / a.rate)
        time.sleep(2)
        for c in subs:
            c.loop_stop()
            c.disconnect()
        pub.loop_stop()
        pub.disconnect()
        lat = [l for r in recv for _, l in r]
        delivered = sum(len(r) for r in recv)
        expected = n * a.messages
        row = {"clients": n, "messages": a.messages, "rate_hz": a.rate, "delivered": delivered,
               "expected": expected, "loss_pct": 100 * (expected - delivered) / expected, "latency_ms": summary(lat)}
        results.append(row)
        print(n, "клієнтів:", round(row["latency_ms"]["p50"], 2), "мс p50,", round(row["latency_ms"]["p95"], 2),
              "мс p95, втрати", round(row["loss_pct"], 3), "%")
    save("fanout", {"payload_bytes": len(sample), "results": results})


# ---------------------------------------------------------------------- longrun

def find_agent_process():
    """Процес агента. Python з venv у Windows — це «запускач», що створює дочірній
    процес справжнього інтерпретатора, тому беремо процес з найбільшою пам'яттю."""
    found = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "memory_info"]):
        cmd = " ".join(p.info["cmdline"] or [])
        name = (p.info["name"] or "").lower()
        if (("agent.py" in cmd and "python" in name) or "pcmon-agent" in name) \
                and "bench.py" not in cmd and "pytest" not in cmd:
            found.append(p)
    return max(found, key=lambda p: p.info["memory_info"].rss) if found else None


def cmd_longrun(a):
    pc = a.pc or find_pc()
    proc = find_agent_process()
    msgs = []
    c = client()
    c.on_message = lambda c_, u, m: msgs.append((time.time(), m.topic.rsplit("/", 1)[1], len(m.payload), m.payload))
    c.subscribe(f"{PREFIX}/{pc}/#", qos=1)
    c.loop_start()
    usage = []
    if proc:
        proc.cpu_percent(None)
    t_end = time.time() + a.seconds
    while time.time() < t_end:
        time.sleep(5)
        if proc:
            try:
                usage.append({"t": time.time(), "cpu_pct": proc.cpu_percent(None) / psutil.cpu_count(),
                              "rss_mb": proc.memory_info().rss / 2**20})
            except psutil.Error:
                pass
        print(f"\r{int(t_end - time.time())} с…", end="", flush=True)
    c.loop_stop()
    c.disconnect()
    tel = [json.loads(m[3]) for m in msgs if m[1] == "telemetry"]
    arrivals = [m[0] for m in msgs if m[1] == "telemetry"]
    seqs = [t["seq"] for t in tel]
    gaps = sum(max(0, b - a_ - 1) for a_, b in zip(seqs, seqs[1:]))
    inter = [(b - a_) * 1000 for a_, b in zip(arrivals, arrivals[1:])]
    sizes = {}
    for _, kind, size, _ in msgs:
        sizes.setdefault(kind, []).append(size)
    if tel:
        (OUT).mkdir(parents=True, exist_ok=True)
        (OUT / "sample_telemetry.json").write_text(json.dumps(tel[-1], ensure_ascii=False), encoding="utf-8")
    dur = (arrivals[-1] - arrivals[0]) if len(arrivals) > 1 else 0
    tel_bytes = sum(sizes.get("telemetry", []))
    res = {
        "pc": pc, "seconds": a.seconds, "received": len(seqs), "seq_first": seqs[0] if seqs else None,
        "seq_last": seqs[-1] if seqs else None, "lost": gaps,
        "loss_pct": 100 * gaps / (len(seqs) + gaps) if seqs else None,
        "interarrival_ms": summary(inter),
        "sizes_bytes": {k: {"mean": statistics.fmean(v), "max": max(v), "count": len(v)} for k, v in sizes.items()},
        "telemetry_traffic_Bps": tel_bytes / dur if dur else None,
        "agent_usage": usage,
        "agent_cpu_pct_mean": statistics.fmean(u["cpu_pct"] for u in usage) if usage else None,
        "agent_rss_mb_mean": statistics.fmean(u["rss_mb"] for u in usage) if usage else None,
        "series": [{"t": t["ts"], "cpu_load": t["cpu"]["load"], "cpu_temp": t["cpu"]["temp"],
                    "gpu_temp": (t.get("gpu") or {}).get("temp"), "ram": t["ram"]["percent"]} for t in tel],
    }
    print()
    print("отримано", res["received"], "втрачено", gaps, "інтервал p50/p99",
          round(res["interarrival_ms"].get("p50") or 0, 1), round(res["interarrival_ms"].get("p99") or 0, 1),
          "CPU агента", res["agent_cpu_pct_mean"], "RAM", res["agent_rss_mb_mean"])
    save("longrun", res)


# ---------------------------------------------------------------------- stress

def _burn(stop_at):
    x = 0
    while time.time() < stop_at:
        x = (x * 1103515245 + 12345) & 0xFFFFFFFF


def cmd_stress(a):
    pc = a.pc or find_pc()
    rows, events = [], []

    def on_msg(c_, u, m):
        kind = m.topic.rsplit("/", 1)[1]
        d = json.loads(m.payload)
        if kind == "telemetry":
            rows.append({"t": d["ts"], "cpu_load": d["cpu"]["load"], "cpu_temp": d["cpu"]["temp"],
                         "cpu_freq": d["cpu"]["freq"], "cpu_power": d["cpu"]["power"],
                         "gpu_temp": (d.get("gpu") or {}).get("temp"), "alerts": d.get("alerts")})
        elif kind == "alert":
            events.append(d)
    c = client()
    c.on_message = on_msg
    c.subscribe([(f"{PREFIX}/{pc}/telemetry", 0), (f"{PREFIX}/{pc}/alert", 1)])
    c.loop_start()
    # чекаємо, поки процесор охолоне і попередження щодо температури зникне
    end = time.time() + 600
    while time.time() < end:
        time.sleep(2)
        if rows and "cpu_temp" not in (rows[-1]["alerts"] or {}) and len(rows) > 5:
            break
    print("температура в нормі, спокій", a.idle, "с…")
    rows.clear()
    events.clear()
    time.sleep(a.idle)
    t_load = time.time()
    print(f"навантаження всіх ядер {a.load} с…")
    ps = [mp.Process(target=_burn, args=(time.time() + a.load,)) for _ in range(psutil.cpu_count())]
    for p in ps:
        p.start()
    for p in ps:
        p.join()
    t_unload = time.time()
    print(f"охолодження {a.cool} с…")
    time.sleep(a.cool)
    c.loop_stop()
    c.disconnect()
    for e in events:
        print(time.strftime("%H:%M:%S", time.localtime(e["ts"] / 1000)), e["message"])
    save("stress", {"pc": pc, "idle_s": a.idle, "load_s": a.load, "cool_s": a.cool,
                    "t_load_ms": int(t_load * 1000), "t_unload_ms": int(t_unload * 1000),
                    "rows": rows, "events": events})


# ---------------------------------------------------------------------- restart

def cmd_restart(a):
    pc = a.pc or find_pc()
    log = []
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"bench-{uuid.uuid4().hex[:8]}")
    c.on_message = lambda c_, u, m: log.append((time.time(), m.topic.rsplit("/", 1)[1], m.payload[:60]))
    c.on_connect = lambda c_, u, f, rc, p: c_.subscribe([(f"{PREFIX}/{pc}/status", 1), (f"{PREFIX}/{pc}/telemetry", 0)])
    c.reconnect_delay_set(0.2, 0.5)
    c.connect("localhost", 1883)
    c.loop_start()
    time.sleep(3)
    t0 = time.time()
    subprocess.run(["docker", "restart", "pcmon-mosquitto"], check=True, capture_output=True)
    t_back = time.time()
    time.sleep(a.wait)
    c.loop_stop()
    c.disconnect()
    before = [t for t, k, _ in log if k == "telemetry" and t < t0]
    after = [t for t, k, _ in log if k == "telemetry" and t > t0]
    res = {"pc": pc, "broker_restart_s": t_back - t0,
           "last_telemetry_before_s": (t0 - before[-1]) if before else None,
           "first_telemetry_after_restart_s": (after[0] - t0) if after else None,
           "gap_s": (after[0] - before[-1]) if before and after else None}
    print(res)
    save("restart", res)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["rtt", "fanout", "longrun", "stress", "restart"])
    ap.add_argument("--pc")
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--interval", type=float, default=0.1)
    ap.add_argument("--clients", type=int, nargs="+", default=[1, 5, 10, 25, 50])
    ap.add_argument("--messages", type=int, default=300)
    ap.add_argument("--rate", type=float, default=10)
    ap.add_argument("--seconds", type=int, default=600)
    ap.add_argument("--idle", type=int, default=30)
    ap.add_argument("--load", type=int, default=90)
    ap.add_argument("--cool", type=int, default=60)
    ap.add_argument("--wait", type=int, default=25)
    a = ap.parse_args()
    {"rtt": cmd_rtt, "fanout": cmd_fanout, "longrun": cmd_longrun, "stress": cmd_stress,
     "restart": cmd_restart}[a.cmd](a)


if __name__ == "__main__":
    main()
