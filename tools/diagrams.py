"""Схеми для пояснювальної записки (PNG, 200 dpi) -> docs/figures/."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parents[1] / "docs" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.family": "Times New Roman", "font.size": 11})

INK = "#1a1a1a"
FILL = {"pc": "#e8f1fc", "broker": "#fdf0e6", "phone": "#e6f6f1", "ext": "#f2f2f2", "cloud": "#f4effc"}


def box(ax, x, y, w, h, text, kind="ext", bold_first=True, fs=11, dashed=False):
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=FILL[kind], ec=INK,
                       lw=1.1, ls="--" if dashed else "-")
    ax.add_patch(p)
    lines = text.split("\n")
    if bold_first and len(lines) > 1:
        ax.text(x + w / 2, y + h - 0.22, lines[0], ha="center", va="top", fontsize=fs, weight="bold")
        ax.text(x + w / 2, y + h - 0.55, "\n".join(lines[1:]), ha="center", va="top", fontsize=fs - 1,
                linespacing=1.35)
    else:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
                weight="bold" if bold_first else "normal", linespacing=1.3)
    return (x, y, w, h)


def arrow(ax, p1, p2, text="", both=False, dashed=False, fs=9.5, off=(0, 0.12), rad=0.0):
    a = FancyArrowPatch(p1, p2, arrowstyle="<|-|>" if both else "-|>", mutation_scale=12, lw=1.1, color=INK,
                        ls="--" if dashed else "-", connectionstyle=f"arc3,rad={rad}")
    ax.add_patch(a)
    if text:
        ax.text((p1[0] + p2[0]) / 2 + off[0], (p1[1] + p2[1]) / 2 + off[1], text, ha="center", va="bottom",
                fontsize=fs, linespacing=1.2, bbox=dict(fc="white", ec="none", pad=1.0))


def canvas(w, h):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w * 1.0)
    ax.set_ylim(0, h * 1.0)
    ax.axis("off")
    return fig, ax


def save(fig, name):
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", pad_inches=0.05, facecolor="white")
    plt.close(fig)
    print("->", name)


# ------------------------------------------------------------------ 1. структурна схема
def structure():
    fig, ax = canvas(10.5, 6.2)
    # ПК
    ax.add_patch(FancyBboxPatch((0.2, 0.3), 4.6, 5.6, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc="white", ec=INK, lw=1.3))
    ax.text(2.5, 5.7, "Персональний комп'ютер (Windows)", ha="center", fontsize=12, weight="bold")
    box(ax, 0.45, 4.15, 1.3, 1.1, "psutil\nCPU, RAM,\nдиски, мережа", "ext", fs=10)
    box(ax, 1.85, 4.15, 1.3, 1.1, "LHM\nтемпература,\nчастота, Вт", "ext", fs=10)
    box(ax, 3.25, 4.15, 1.3, 1.1, "NVML\nвідеокарта\nNVIDIA", "ext", fs=10)
    box(ax, 0.45, 1.3, 4.1, 2.3,
        "Агент PC Monitor (Python)\n"
        "збір замірів щосекунди\n"
        "модуль попереджень (пороги, гістерезис)\n"
        "історія 30 хв, журнал подій, CSV\n"
        "MQTT-клієнт (paho-mqtt), відповідь на ping\n"
        "веб-сервер застосунку (порт 8080)", "pc", fs=11)
    for x in (1.1, 2.5, 3.9):
        arrow(ax, (x, 4.15), (x, 3.62))
    # Брокер
    box(ax, 5.45, 2.35, 2.35, 1.9, "Брокер MQTT\nMosquitto\n\n1883 — MQTT/TCP\n9001 — MQTT/WebSocket", "broker", fs=11)
    arrow(ax, (4.57, 2.9), (5.43, 2.9), "MQTT", fs=9.5)
    # Телефони
    for i, y in enumerate((4.35, 2.55, 0.75)):
        box(ax, 8.55, y, 1.85, 1.15, ["Телефон 1\nбраузер / PWA", "Телефон 2\nбраузер / PWA",
                                      "Телефон N\nбраузер / PWA"][i], "phone", fs=10.5)
    arrow(ax, (7.82, 3.6), (8.53, 4.9), "Wi-Fi", fs=9.5, off=(-0.15, 0.05))
    arrow(ax, (7.82, 3.3), (8.53, 3.1))
    arrow(ax, (7.82, 3.0), (8.53, 1.35))
    arrow(ax, (4.57, 1.6), (8.53, 1.15), "HTTP: сторінка застосунку (порт 8080)", dashed=True, fs=9.5, off=(0.3, -0.5))
    box(ax, 0.45, 0.5, 4.1, 0.6, "Фонові програми: LHM, Docker (Mosquitto)", "ext",
        bold_first=False, fs=10)
    ax.text(6.6, 5.55, "Альтернатива: хмарний брокер\n(HiveMQ Cloud, MQTT over TLS, wss)", ha="center", fontsize=10,
            style="italic", bbox=dict(fc=FILL["cloud"], ec=INK, ls="--", boxstyle="round,pad=0.35"))
    save(fig, "fig_structure.png")


# ------------------------------------------------------------------ 2. модель publish/subscribe
def pubsub():
    fig, ax = canvas(9.5, 3.6)
    box(ax, 0.2, 1.3, 2.1, 1.1, "Видавець\n(агент на ПК)", "pc", fs=11)
    box(ax, 3.7, 1.0, 2.2, 1.7, "Брокер\nфільтрує за\nтопіками", "broker", fs=11)
    for i, y in enumerate((2.55, 1.35, 0.15)):
        box(ax, 7.3, y, 2.0, 0.95, f"Підписник {i + 1}\n(телефон)", "phone", fs=10.5)
    arrow(ax, (2.32, 1.85), (3.68, 1.85), "PUBLISH\npcmon/pc1/telemetry", fs=9.5)
    for y in (3.0, 1.82, 0.62):
        arrow(ax, (5.92, 1.85), (7.28, y))
    ax.text(6.6, 3.35, "SUBSCRIBE pcmon/+/telemetry", ha="center", fontsize=9.5)
    save(fig, "fig_pubsub.png")


# ------------------------------------------------------------------ 3. діаграма послідовності
def sequence():
    fig, ax = canvas(10, 9.2)
    cols = {"Агент (ПК)": 1.4, "Брокер Mosquitto": 5.0, "Телефон (браузер)": 8.6}
    fills = ["pc", "broker", "phone"]
    for (name, x), f in zip(cols.items(), fills):
        box(ax, x - 1.15, 8.45, 2.3, 0.6, name, f, fs=11)
        ax.plot([x, x], [0.2, 8.45], color="#777", lw=1, ls=(0, (4, 3)))
    A, B, P = cols.values()
    steps = [
        (A, B, "CONNECT (Last Will: status = «offline», retain)", 7.95),
        (A, B, "PUBLISH status «online», info, history, alerts (retain)", 7.45),
        (P, B, "CONNECT через WebSocket :9001", 6.95),
        (P, B, "SUBSCRIBE pcmon/+/+", 6.5),
        (B, P, "збережені (retain) status, info, history, alerts", 6.05),
        (A, B, "PUBLISH telemetry (seq, ts, CPU, GPU, RAM…), щосекунди", 5.45),
        (B, P, "telemetry → оновлення плиток і графіків", 5.0),
        (A, B, "PUBLISH alert (рівень змінився) + alerts (retain)", 4.4),
        (B, P, "alert → банер, звук, вібрація, журнал", 3.95),
        (P, B, "PUBLISH ping {c, t} (кожні 2 с)", 3.35),
        (B, A, "ping", 2.9),
        (A, B, "PUBLISH pong {c, t}", 2.45),
        (B, P, "pong → RTT = now − t", 2.0),
        (B, P, "status «offline» (Last Will при аварії агента)", 1.2),
    ]
    for x1, x2, text, y in steps:
        dashed = "Last Will" in text and x1 == B
        arrow(ax, (x1, y), (x2, y), dashed=dashed)
        ax.text((x1 + x2) / 2, y + 0.06, text, ha="center", va="bottom", fontsize=9.5,
                bbox=dict(fc="white", ec="none", pad=0.6))
    ax.text(0.1, 1.55, "аварія\nагента", fontsize=9.5, color="#b00", ha="left")
    ax.plot([A - 0.25, A + 0.25], [1.4, 1.9], color="#b00", lw=2)
    ax.plot([A - 0.25, A + 0.25], [1.9, 1.4], color="#b00", lw=2)
    save(fig, "fig_sequence.png")


# ------------------------------------------------------------------ 4. стани попередження
def states():
    fig, ax = canvas(10, 3.9)
    pos = {"ok": (0.4, 1.3), "warn": (4.0, 1.3), "crit": (7.6, 1.3)}
    names = {"ok": "Норма (ok)", "warn": "Увага (warn)", "crit": "Критично (crit)"}
    colors = {"ok": "#e6f6e9", "warn": "#fff3d6", "crit": "#fde3e3"}
    for k, (x, y) in pos.items():
        ax.add_patch(FancyBboxPatch((x, y), 2.0, 1.0, boxstyle="round,pad=0.02,rounding_size=0.3",
                                    fc=colors[k], ec=INK, lw=1.2))
        ax.text(x + 1.0, y + 0.5, names[k], ha="center", va="center", fontsize=12, weight="bold")
    arrow(ax, (2.42, 2.05), (3.98, 2.05), "x ≥ warn\nпротягом sustain_s", rad=-0.0, fs=10)
    arrow(ax, (3.98, 1.55), (2.42, 1.55), "x ≤ warn − h", fs=10, off=(0, -0.62))
    arrow(ax, (6.02, 2.05), (7.58, 2.05), "x ≥ crit\nпротягом sustain_s", fs=10)
    arrow(ax, (7.58, 1.55), (6.02, 1.55), "x ≤ crit − h", fs=10, off=(0, -0.62))
    a = FancyArrowPatch((1.6, 2.33), (8.4, 2.33), arrowstyle="-|>", mutation_scale=12, lw=1.1, color=INK,
                        connectionstyle="arc3,rad=-0.25")
    ax.add_patch(a)
    ax.text(5.0, 3.35, "x ≥ crit протягом sustain_s (різкий стрибок)", ha="center", fontsize=10)
    ax.text(5.0, 0.35, "h — гістерезис, sustain_s — мінімальна тривалість; кожна зміна стану → подія alert",
            ha="center", fontsize=10, style="italic")
    save(fig, "fig_states.png")


# ------------------------------------------------------------------ 5. дерево топіків
def topics():
    fig, ax = canvas(10, 4.6)
    box(ax, 0.2, 2.0, 1.4, 0.65, "pcmon", "broker", fs=11)
    box(ax, 2.3, 2.0, 1.9, 0.65, "<pc_id>", "pc", fs=11)
    arrow(ax, (1.62, 2.32), (2.28, 2.32))
    leaves = [("status", "online / offline · retain · Last Will"), ("info", "модель CPU/GPU, ОС, пороги · retain"),
              ("telemetry", "поточний замір JSON · 1 Гц"), ("history", "30 хв, крок 5 с · retain"),
              ("alert", "подія зміни рівня · QoS 1"), ("alerts", "останні 20 подій · retain"),
              ("ping / pong", "вимір затримки «туди-назад»")]
    for i, (name, desc) in enumerate(leaves):
        y = 4.1 - i * 0.62
        box(ax, 5.0, y - 0.25, 1.6, 0.5, name, "ext", fs=10.5)
        ax.text(6.75, y, desc, va="center", fontsize=10.5)
        a = FancyArrowPatch((4.22, 2.32), (4.98, y), arrowstyle="-|>", mutation_scale=10, lw=1, color=INK)
        ax.add_patch(a)
    save(fig, "fig_topics.png")


# ------------------------------------------------------------------ 6. цикл агента
def loop():
    fig, ax = canvas(7.4, 8.6)
    steps = ["Старт: читання config.json,\nпідключення до брокера, веб-сервер",
             "Замір: psutil + LibreHardwareMonitor\n+ NVML (≈ 10–40 мс)",
             "Модуль попереджень:\nпороги, гістерезис, sustain",
             "PUBLISH telemetry (seq, ts, …);\nподії alert, журнал alerts",
             "Історія в пам'яті (30 хв),\nCSV-журнал (за бажанням)",
             "Раз на 15 с — history (retain),\nраз на 60 с — info (retain)",
             "Очікування до наступної\nсекунди (stop.wait)"]
    ys = [7.6, 6.45, 5.3, 4.15, 3.0, 1.85, 0.7]
    for t, y in zip(steps, ys):
        box(ax, 1.4, y, 4.6, 0.85, t, "pc" if y < 7 else "ext", bold_first=False, fs=10.5)
    for y1, y2 in zip(ys, ys[1:]):
        arrow(ax, (3.7, y1 - 0.01), (3.7, y2 + 0.87))
    ax.plot([6.0, 6.6, 6.6], [1.12, 1.12, 6.87], color=INK, lw=1.1)
    arrow(ax, (6.6, 6.87), (6.02, 6.87))
    ax.text(6.75, 4.0, "кожну\nсекунду", fontsize=10, ha="left", va="center")
    save(fig, "fig_loop.png")


if __name__ == "__main__":
    structure()
    pubsub()
    sequence()
    states()
    topics()
    loop()
