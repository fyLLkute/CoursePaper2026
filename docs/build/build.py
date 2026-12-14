"""Збирання пояснювальної записки: python docs/build/build.py

1) рахує показники з docs/measurements/*.json;
2) готує обрізані скриншоти (*_c.png);
3) генерує .docx;
4) через Microsoft Word оновлює зміст і поля, зберігає .docx і PDF для перевірки.
"""

import json
import re
import statistics
import sys
import time
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
M = ROOT / "docs" / "measurements"
SHOT = ROOT / "docs" / "screenshots"
OUT_DOCX = ROOT / "docs" / "Курсова_Ясінський_2026.docx"
OUT_PDF = ROOT / "docs" / "Курсова_Ясінський_2026.pdf"

sys.path.insert(0, str(HERE))
from docbuilder import Builder  # noqa: E402
import part_front, part1, part2, part3, part4, part5, part_new  # noqa: E402,E401


def fmt(x, nd=1):
    return f"{x:.{nd}f}".replace(".", ",")


def pct(values, p):
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    f = int(k)
    return s[f] + (s[min(f + 1, len(s) - 1)] - s[f]) * (k - f)


def load(name):
    return json.loads((M / f"{name}.json").read_text(encoding="utf-8"))


def metrics():
    m = {}
    # тести
    txt = (M / "pytest.txt").read_text(encoding="utf-8", errors="replace")
    mm = re.search(r"(\d+) passed in ([\d.]+)s", txt)
    m["tests_total"] = int(mm.group(1))
    m["tests_time"] = fmt(float(mm.group(2)), 1)
    m["tests_unit"] = len(re.findall(r"test_units\.py::\S+ PASSED", txt))

    r = load("rtt")
    m["rtt"] = {"n": r["count"], "tcp": r["tcp"]["rtt_ms"], "ws": r["websockets"]["rtt_ms"],
                "tcp_lost": r["tcp"]["lost"], "ws_lost": r["websockets"]["lost"]}
    m["rtt_ws_p50"] = fmt(r["websockets"]["rtt_ms"]["p50"], 1)
    # вимірювання з iPhone через Wi-Fi 5 ГГц: блок «Діагностика зв’язку» застосунку
    # (скриншот docs/screenshots/iphone_diag.jpg, 50 вимірів ping кожні 2 с)
    m["phone"] = {"min": 7, "p50": 11, "max": 54, "n": 50, "recv": 336, "lost": 0, "minutes": 5}

    lr = load("longrun")
    ts = [p["t"] for p in lr["series"]]
    ia = [b - a for a, b in zip(ts, ts[1:])]
    usage = lr["agent_usage"]
    sizes = lr["sizes_bytes"]
    tel = sizes["telemetry"]["mean"]
    rows = []
    freq = {"telemetry": ("1 Гц", 1.0), "history": ("раз на 15 с", 1 / 15), "info": ("раз на 60 с", 1 / 60),
            "status": ("при зміні", 0), "alert": ("при події", 0), "alerts": ("при події", 0)}
    for k in ("telemetry", "history", "info", "alerts", "alert", "status"):
        if k in sizes:
            label, rate = freq[k]
            traffic = f"{fmt(sizes[k]['mean'] * rate, 0)} Б/с" if rate else "—"
            rows.append([k, fmt(sizes[k]["mean"], 0), label, traffic])
    total_Bps = tel + sizes.get("history", {"mean": 0})["mean"] / 15 + sizes.get("info", {"mean": 0})["mean"] / 60
    m["longrun"] = {
        "minutes": round(lr["seconds"] / 60), "received": lr["received"], "lost": lr["lost"],
        "loss_pct": lr["loss_pct"], "ia_p50": statistics.median(ia), "ia_p1": pct(ia, 1), "ia_p99": pct(ia, 99),
        "size_rows": rows, "traffic_kBps": total_Bps / 1024,
        "cpu_mean": statistics.fmean(u["cpu_pct"] for u in usage), "cpu_max": max(u["cpu_pct"] for u in usage),
        "rss_mean": statistics.fmean(u["rss_mb"] for u in usage),
    }
    m["lost"], m["received"] = lr["lost"], lr["received"]
    m["agent_cpu"] = fmt(m["longrun"]["cpu_mean"], 2)
    m["agent_rss"] = fmt(m["longrun"]["rss_mean"], 0)
    m["size_tel"] = fmt(tel, 0)

    fo = load("fanout")
    frows = [[str(x["clients"]), f"{x['delivered']} / {x['expected']}", fmt(x["latency_ms"]["p50"], 2),
              fmt(x["latency_ms"]["p95"], 2), fmt(x["latency_ms"]["max"], 1), fmt(x["loss_pct"], 2)]
             for x in fo["results"]]
    m["fanout"] = {"messages": fo["results"][0]["messages"], "payload": fo["payload_bytes"],
                   "rate": fmt(fo["results"][0]["rate_hz"], 0), "rows": frows,
                   "p50_max": fmt(fo["results"][-1]["latency_ms"]["p50"], 1)}

    st = load("stress")
    rws = st["rows"]
    load_rows = [x for x in rws if st["t_load_ms"] <= x["t"] <= st["t_unload_ms"]]
    idle_rows = [x for x in rws if x["t"] < st["t_load_ms"] and x["cpu_temp"]]
    ev = [e for e in st["events"]]
    ev_rows = [[time.strftime("%H:%M:%S", time.localtime(e["ts"] / 1000)), e["message"]] for e in ev]
    first_crit = next((e for e in ev if e["metric"] == "cpu_temp" and e["level"] in ("warn", "crit")), None)
    if first_crit:
        dt = (first_crit["ts"] - st["t_load_ms"]) / 1000
        text = (f"Перше попередження щодо температури CPU («{ {'warn': 'Увага', 'crit': 'Критично'}[first_crit['level']] }», "
                f"{fmt(first_crit['value'], 0)} °C) агент сформував через {fmt(dt, 0)} с після початку навантаження "
                f"— з урахуванням обов’язкових 3 с перевищення. Після зняття навантаження температура швидко "
                f"знизилась, і агент повідомив про повернення до норми. Усі події збережено в журналі (табл. @tab:events@).")
    else:
        text = "Попереджень щодо температури не виникло."
    early = [x for x in load_rows if x["t"] - st["t_load_ms"] <= 25000]
    late = [x for x in load_rows if x["t"] - st["t_load_ms"] > 30000]
    throttle = ""
    if early and late:
        p_hi = max(x["cpu_power"] or 0 for x in early)
        low = min(late, key=lambda x: x["cpu_power"] or 1e9)
        if p_hi and low["cpu_power"] and low["cpu_power"] < p_hi * 0.8:
            throttle = (f"Цікаво, що приблизно через {fmt((low['t'] - st['t_load_ms']) / 1000, 0)} с навантаження "
                        f"потужність процесора різко впала з {fmt(p_hi, 1)} до {fmt(low['cpu_power'], 1)} Вт, "
                        f"частота — до {fmt(low['cpu_freq'], 0)} МГц, а температура — до {fmt(low['cpu_temp'], 0)} °C. "
                        f"Це спрацювало обмеження тривалої потужності процесора (PL1): короткочасно Intel дозволяє "
                        f"підвищену потужність (PL2), а потім знижує її до тривалого рівня. Далі температура знову "
                        f"поступово зростала. Отже, система дозволяє спостерігати не лише перегрів, а й "
                        f"троттлінг процесора, — це корисно для діагностики систем охолодження.")
    m["stress"] = {
        "throttle_text": throttle,
        "threads": 12, "load_s": st["load_s"], "idle_s": st["idle_s"], "cool_s": st["cool_s"],
        "load_max": fmt(max(x["cpu_load"] for x in load_rows), 0),
        "temp_idle": fmt(statistics.median(x["cpu_temp"] for x in idle_rows), 0) if idle_rows else "—",
        "temp_max": fmt(max(x["cpu_temp"] or 0 for x in rws), 0),
        "freq_max": fmt(max(x["cpu_freq"] or 0 for x in rws), 0),
        "power_max": fmt(max(x["cpu_power"] or 0 for x in rws), 1),
        "events_text": text, "event_rows": ev_rows or [["—", "подій не було"]],
    }

    rs = load("restart")
    m["restart"] = {"restart_s": fmt(rs["broker_restart_s"], 1), "first_after_s": fmt(rs["first_telemetry_after_restart_s"], 1),
                    "gap_s": fmt(rs["gap_s"], 1)}
    return m


# ------------------------------------------------------------------ скриншоти

def trim_bottom(img, tol=6):
    """Обрізати знизу однотонний фон."""
    px = img.convert("RGB")
    w, h = px.size
    bg = px.getpixel((w // 2, h - 2))
    y = h - 1
    while y > 0:
        row = [px.getpixel((x, y)) for x in range(0, w, 7)]
        if any(max(abs(a - b) for a, b in zip(p, bg)) > tol for p in row):
            break
        y -= 1
    return img.crop((0, 0, w, min(h, y + 30)))


def prepare_screens():
    def save(img, name):
        img.convert("RGB").save(SHOT / name, quality=92)
    save(Image.open(SHOT / "phone_top.png"), "phone_top_c.png")
    ch = Image.open(SHOT / "phone_charts.png")
    save(ch.crop((0, 0, ch.width, min(ch.height, 1200))), "phone_charts_c.png")
    log, diag = Image.open(SHOT / "phone_log.png"), Image.open(SHOT / "phone_diag.png")
    both = Image.new("RGB", (max(log.width, diag.width), log.height + diag.height + 24), (11, 11, 11))
    both.paste(log, (0, 0))
    both.paste(diag, (0, log.height + 24))
    save(both, "phone_log_c.png")
    save(trim_bottom(Image.open(SHOT / "phone_settings.png")), "phone_settings_c.png")
    save(trim_bottom(Image.open(SHOT / "phone_offline.png")), "phone_offline_c.png")
    if (SHOT / "phone_alert.png").exists():
        save(Image.open(SHOT / "phone_alert.png"), "phone_alert_c.png")
    d = Image.open(SHOT / "desktop_full.png")
    save(d.crop((0, 0, d.width, min(d.height, int(d.width * 0.95)))), "desktop_c.png")
    for name in ("iphone_tiles", "iphone_charts"):
        im = Image.open(SHOT / f"{name}.jpg")
        w, h = im.size
        im.crop((0, int(h * 0.135), w, int(h * 0.90))).save(SHOT / f"{name}_c.jpg", quality=92)

    def pair(left, right, out, height=1300, gap=60):
        """Два скриншоти поруч однакової висоти (рисунок «ліворуч / праворуч»)."""
        ims = [Image.open(SHOT / left).convert("RGB"), Image.open(SHOT / right).convert("RGB")]
        ims = [im.resize((int(im.width * height / im.height), height)) for im in ims]
        canvas = Image.new("RGB", (ims[0].width + ims[1].width + gap, height), (255, 255, 255))
        canvas.paste(ims[0], (0, 0))
        canvas.paste(ims[1], (ims[0].width + gap, 0))
        canvas.save(SHOT / out, quality=92)
    pair("phone_top_c.png", "phone_charts_c.png", "combo_top_charts.png")
    pair("phone_settings_c.png", "phone_offline_c.png", "combo_settings_offline.png")
    pair("iphone_tiles_c.jpg", "iphone_charts_c.jpg", "combo_iphone.jpg", height=980)


# ------------------------------------------------------------------ Word

def word_finalize():
    import win32com.client as win32
    word = win32.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(OUT_DOCX))
        # стилі змісту як у зразку: TNR 14, інтервал 1,3, без відступів між рядками
        for wd_style, indent_cm in ((-20, 0.0), (-21, 0.75)):      # wdStyleTOC1, wdStyleTOC2
            s = doc.Styles(wd_style)
            s.Font.Name, s.Font.Size, s.Font.Bold = "Times New Roman", 14, False
            pf = s.ParagraphFormat
            pf.SpaceBefore, pf.SpaceAfter = 0, 0
            pf.LineSpacingRule, pf.LineSpacing = 5, 12 * 1.15         # wdLineSpaceMultiple
            pf.FirstLineIndent, pf.LeftIndent = 0, indent_cm * 28.3465
        doc.Fields.Update()
        for toc in doc.TablesOfContents:
            toc.Update()
        doc.Repaginate()
        pages = doc.ComputeStatistics(2)
        doc.Save()
        doc.ExportAsFixedFormat(str(OUT_PDF), 17)
        doc.Close(False)
        return pages
    finally:
        word.Quit()


def assemble(b, m, ref_order=None):
    part_front.title_page(b)
    part_front.abstract(b, m)
    b.toc()
    b.numbered_section()               # далі сторінки з номерами (наскрізна нумерація)
    part_front.abbreviations(b)
    part_front.intro(b)
    part1.chapter1(b)
    part2.chapter2(b)
    part3.chapter3(b, m)
    part4.chapter4(b, m)
    part5.conclusions(b, m)
    part_new.repository(b)
    part5.references(b, ref_order)
    part5.appendix_a(b)
    part_new.appendix_b(b)
    part5.appendix_c(b)


def main():
    m = metrics()
    prepare_screens()
    # прохід 1: номери рисунків/таблиць за мітками і порядок першої згадки джерел
    b1 = Builder()
    assemble(b1, m)
    order = list(b1.cite_order)
    unused = [i for i in range(1, len(part5.REFS) + 1) if i not in order]
    if unused:
        print("УВАГА: джерела без посилань у тексті:", unused)
    order += unused
    cite_map = {old: new for new, old in enumerate(order, 1)}
    # прохід 2: остаточний документ
    b = Builder(labels=b1.new_labels, cite_map=cite_map)
    assemble(b, m, order)
    missing = [k for k in ("req", "rtt", "events", "stress") if k not in b.new_labels]
    if missing:
        print("УВАГА: не знайдено міток:", missing)
    b.save(OUT_DOCX)
    print("docx:", OUT_DOCX)
    if "--no-word" not in sys.argv:
        pages = word_finalize()
        print("сторінок:", pages, "| pdf:", OUT_PDF)


if __name__ == "__main__":
    main()