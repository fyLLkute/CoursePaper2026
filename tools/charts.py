"""Графіки результатів вимірювань (docs/measurements/*.json -> docs/figures/chart_*.png)."""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "docs" / "measurements"
OUT = ROOT / "docs" / "figures"

BLUE, ORANGE, AQUA, RED, YELLOW, GREY = "#257de0", "#f47230", "#00a888", "#dc3c3d", "#e0a000", "#666666"
plt.rcParams.update({
    "font.family": "Times New Roman", "font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e5e5e5", "grid.linewidth": 0.8, "axes.edgecolor": "#999999",
    "legend.frameon": False,
})


def load(name):
    p = M / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save(fig, name):
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("->", name)


def rtt():
    d = load("rtt")
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    hi = max(max(d["tcp"]["samples"]), max(d["websockets"]["samples"]))
    bins = [x * 0.25 for x in range(int(hi / 0.25) + 2)]
    ax.hist(d["tcp"]["samples"], bins=bins, color=BLUE, histtype="step", lw=2, label="MQTT / TCP")
    ax.hist(d["websockets"]["samples"], bins=bins, color=ORANGE, histtype="step", lw=2, ls="--",
            label="MQTT / WebSocket")
    ax.set_xlabel("Затримка «туди-назад», мс")
    ax.set_ylabel("Кількість вимірів")
    ax.legend()
    save(fig, "chart_rtt.png")


def interarrival():
    d = load("longrun")
    ts = [p["t"] for p in d["series"]]
    diffs = [b - a for a, b in zip(ts, ts[1:])]
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    ax.hist(diffs, bins=40, color=BLUE, edgecolor="white", lw=0.5)
    ax.axvline(1000, color=GREY, ls="--", lw=1)
    ax.text(1000, ax.get_ylim()[1] * 0.92, " номінал 1000 мс", color=GREY, fontsize=10)
    ax.set_xlabel("Інтервал між сусідніми замірами, мс")
    ax.set_ylabel("Кількість")
    save(fig, "chart_interarrival.png")


def usage():
    d = load("longrun")
    u = d["agent_usage"]
    t0 = u[0]["t"]
    x = [(r["t"] - t0) / 60 for r in u]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 4.6), sharex=True)
    a1.plot(x, [r["cpu_pct"] for r in u], color=BLUE, lw=1.8)
    a1.set_ylabel("CPU, %")
    a1.set_ylim(bottom=0)
    a2.plot(x, [r["rss_mb"] for r in u], color=AQUA, lw=1.8)
    a2.set_ylabel("Пам’ять, МБ")
    a2.set_ylim(bottom=0)
    a2.set_xlabel("Час спостереження, хв")
    save(fig, "chart_usage.png")


def fanout():
    d = load("fanout")
    r = d["results"]
    n = [x["clients"] for x in r]
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    ax.plot(n, [x["latency_ms"]["p50"] for x in r], "-o", color=BLUE, lw=2, ms=6, label="медіана")
    ax.plot(n, [x["latency_ms"]["p95"] for x in r], "-s", color=ORANGE, lw=2, ms=6, label="95-й процентиль")
    ax.set_xlabel("Кількість одночасних клієнтів (WebSocket)")
    ax.set_ylabel("Затримка доставки, мс")
    ax.set_ylim(bottom=0)
    ax.legend()
    save(fig, "chart_fanout.png")


def stress():
    d = load("stress")
    rows = d["rows"]
    t0 = rows[0]["t"]
    x = [(r["t"] - t0) / 1000 for r in rows]
    l0, l1 = (d["t_load_ms"] - t0) / 1000, (d["t_unload_ms"] - t0) / 1000
    fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(7.8, 7.0), sharex=True)
    for a in (a1, a2, a3):
        a.axvspan(l0, l1, color="#f2f2f2", zorder=0)
    a1.plot(x, [r["cpu_load"] for r in rows], color=BLUE, lw=1.8)
    a1.set_ylabel("Завантаження, %")
    a1.set_ylim(0, 105)
    a1.text((l0 + l1) / 2, 55, "навантаження всіх ядер", fontsize=10, color=GREY, ha="center")
    temps = [r["cpu_temp"] for r in rows]
    a2.plot(x, temps, color=RED, lw=1.8, label="CPU")
    if any(r["gpu_temp"] for r in rows):
        a2.plot(x, [r["gpu_temp"] for r in rows], color=ORANGE, lw=1.5, label="GPU")
    a2.axhline(75, color=YELLOW, ls="--", lw=1.2)
    a2.axhline(85, color=RED, ls="--", lw=1.2)
    box = dict(fc="white", ec="none", pad=0.5)
    a2.text(1, 74.5, "Увага 75 °C", ha="left", va="top", fontsize=9.5, color=GREY, bbox=box)
    a2.text(1, 84.5, "Критично 85 °C", ha="left", va="top", fontsize=9.5, color=GREY, bbox=box)
    for e in d["events"]:
        if e["metric"] != "cpu_temp":
            continue
        ex = (e["ts"] - t0) / 1000
        a2.axvline(ex, color=GREY, lw=0.8, ls=":")
        a2.annotate({"warn": "Увага", "crit": "Критично", "ok": "Норма"}[e["level"]], (ex, e["value"]),
                    xytext=(4, 6), textcoords="offset points", fontsize=9.5)
    a2.set_ylabel("Температура, °C")
    a2.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=10, borderaxespad=0.2)
    a3.plot(x, [r["cpu_freq"] for r in rows], color=AQUA, lw=1.8)
    a3.set_ylabel("Частота, МГц")
    a3.set_xlabel("Час від початку тесту, с")
    save(fig, "chart_stress.png")


if __name__ == "__main__":
    for f in (rtt, interarrival, usage, fanout, stress):
        try:
            f()
        except Exception as e:  # немає даних для графіка
            print("пропущено", f.__name__, e)
