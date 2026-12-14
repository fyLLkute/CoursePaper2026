"""Автоматична перевірка документа за вимогами кафедри 2026.

python docs/build/check_requirements.py <файл.docx> <файл.pdf>
"""

import re
import sys

import docx
import pymupdf as fitz
from docx.shared import Cm

DOCX, PDF = sys.argv[1], sys.argv[2]
d = docx.Document(DOCX)
pdf = fitz.open(PDF)
pages = [p.get_text() for p in pdf]
full = "\n".join(pages)
paras = [p.text for p in d.paragraphs]
ok_all = True


def check(name, ok, detail=""):
    global ok_all
    ok_all &= bool(ok)
    print(("OK   " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))


# 1. поля
s = d.sections[-1]
check("поля 20/20/20 мм, праве 10 мм",
      all(abs(x - y) < 0.02 for x, y in ((s.top_margin.cm, 2), (s.bottom_margin.cm, 2),
                                          (s.left_margin.cm, 2), (s.right_margin.cm, 1))),
      f"{s.top_margin.cm:.1f}/{s.bottom_margin.cm:.1f}/{s.left_margin.cm:.1f}/{s.right_margin.cm:.1f} см")

# 2. шрифт
from collections import Counter
fonts = Counter()
for pg in pdf:
    for blk in pg.get_text("dict")["blocks"]:
        for ln in blk.get("lines", []):
            for sp in ln["spans"]:
                fonts[(sp["font"].split("-")[0].replace("PSMT", "").replace("PS", ""), round(sp["size"]))] += len(sp["text"])
main_font = fonts.most_common(1)[0][0]
st = d.styles["Normal"]
check("основний шрифт Times New Roman 14 пт, інтервал 1,5",
      main_font == ("TimesNewRoman", 14) and st.paragraph_format.line_spacing == 1.5, str(main_font))

# 3. номери сторінок: немає на титульній, анотації, змісті; є далі
def page_number_shown(i):
    first_line = pages[i].strip().split("\n")[0].strip()
    return first_line == str(i + 1)
abbr_p = next(i for i, p in enumerate(pages) if "СПИСОК УМОВНИХ СКОРОЧЕНЬ" in p)
toc_end = abbr_p - 1
unnumbered = [i + 1 for i in range(0, abbr_p) if page_number_shown(i)]
numbered_missing = [i + 1 for i in range(abbr_p, len(pages)) if not page_number_shown(i)]
check("без номерів на титульній, анотації і змісті", not unnumbered, f"номер є на с. {unnumbered}" if unnumbered else "")
check("номери на решті сторінок угорі праворуч", not numbered_missing,
      f"немає на с. {numbered_missing[:10]}" if numbered_missing else "")

# 4. довгі тире
long_dash = [p[:60] for p in paras if "—" in p]
check("немає довгих тире «—»", not long_dash and "—" not in full, f"{len(long_dash)} абзаців")

# 5. заголовки без крапки в кінці, розділи великими літерами
heads = [p for p in d.paragraphs if p.style.name in ("Heading 1", "Heading 2")]
dot = [h.text for h in heads if h.text.rstrip().endswith(".")]
check("заголовки без крапки в кінці", not dot, str(dot[:3]))
h1_lower = [h.text for h in heads if h.style.name == "Heading 1" and h.text.split("\n")[0] != h.text.split("\n")[0].upper()]
check("заголовки розділів великими літерами", not h1_lower, str(h1_lower[:3]))

# 6. структура за вимогами
need = ["ЗМІСТ", "СПИСОК УМОВНИХ СКОРОЧЕНЬ", "ВСТУП", "ПОСТАНОВКА ЗАВДАННЯ",
        "1.1 Вхідні дані для виконання проєкту", "1.2 Аналіз предметної області та існуючих рішень",
        "1.3 Формулювання мети та завдань проєкту", "1.4 Архітектура програмного рішення",
        "1.5 Вибір та обґрунтування технологій і засобів розробки", "ТЕОРЕТИЧНІ ВІДОМОСТІ",
        "2.1 Теоретичні основи предметної області", "2.2 Огляд використаних технологій та інструментів",
        "2.3 Особливості застосованих алгоритмів і методів", "2.4 Опис мов програмування та середовищ розробки",
        "РЕАЛІЗАЦІЯ ПРОЄКТУ", "3.1 Проєктування структури системи", "3.2 Опис процесу розробки",
        "3.3 Реалізація основних модулів системи", "3.4 Опис структури даних", "3.5 Документування програмного коду",
        "ТЕСТУВАННЯ ТА АНАЛІЗ РЕЗУЛЬТАТІВ", "4.1 Методика тестування", "4.2 Результати тестування",
        "4.3 Аналіз відповідності поставленому завданню", "4.4 Демонстрація функціональних можливостей системи",
        "ВИСНОВКИ", "Отримані результати", "Переваги та можливості розробленого проєкту",
        "Напрями подальшого розвитку системи", "Перспективи практичного використання",
        "ПОСИЛАННЯ НА РЕПОЗИТОРІЙ ПРОЄКТУ", "СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ",
        "ДОДАТОК А", "Інструкція з запуску проєкту", "ДОДАТОК Б", "Опис структури файлів і модулів проєкту",
        "ДОДАТОК В", "Фрагменти програмного коду"]
alltext = "\n".join(paras)
miss = [n for n in need if n not in alltext]
check("структура і назви підрозділів за вимогами", not miss, str(miss))
pos = {p: i for i, p in reversed(list(enumerate(paras)))}
order_ok = pos["ЗМІСТ"] < pos["СПИСОК УМОВНИХ СКОРОЧЕНЬ"] < max(i for i, p in enumerate(paras) if p == "ВСТУП")
check("список скорочень після змісту", order_ok)

# 7. анотація ≤ 250 слів кожною мовою
def words_between(a, b):
    i, j = alltext.index(a), alltext.index(b)
    return len(re.findall(r"\w+", alltext[i + len(a):j]))
ua, en = words_between("АНОТАЦІЯ", "ABSTRACT"), words_between("ABSTRACT", "ЗМІСТ")
check("анотація ≤ 250 слів (укр. і англ.)", ua <= 250 and en <= 250, f"укр. {ua}, англ. {en}")

# 8. рисунки й таблиці: підписи і посилання в тексті
figs = re.findall(r"^Рисунок (\S+) – (.+)$", alltext, re.M)
tabs = re.findall(r"^Таблиця (\S+) – (.+)$", alltext, re.M)
body = re.sub(r"^(Рисунок|Таблиця) \S+ – .*$", "", alltext, flags=re.M)
for t_ in d.tables:
    for row in t_.rows:
        body += "\n" + " ".join(c.text for c in row.cells)
nofig = [n for n, _ in figs if not re.search(r"рис\.\s*(\S+,\s*)*" + re.escape(n) + r"(?!\d)", body)]
notab = [n for n, _ in tabs if not re.search(r"(табл\.|таблиц\w+)\s*(\S+,\s*)*" + re.escape(n) + r"(?!\d)", body)]
check(f"на всі рисунки є посилання ({len(figs)} шт.)", not nofig, str(nofig))
check(f"на всі таблиці є посилання ({len(tabs)} шт.)", not notab, str(notab))
check("підписи без крапки в кінці", not [c for _, c in figs + tabs if c.rstrip().endswith(".")])
check("немає нерозв’язаних міток (?)", "рис. ?" not in alltext and "табл. ?" not in alltext and "@fig:" not in alltext
      and "@tab:" not in alltext)

# 9. джерела: кожне згадане, порядок першої згадки
refs_start = alltext.rindex("СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ")
text_part = alltext[alltext.rindex("\nВСТУП"):refs_start]
nrefs = len(re.findall(r"^\d+\. ", alltext[refs_start:alltext.rindex("ДОДАТОК А")], re.M))
cited = []
for m in re.finditer(r"\[(\d+(?:,\s*\d+)*)(?:,\s*с\.[^\]]*)?\]", text_part):
    for n in m.group(1).split(","):
        n = int(n)
        if n not in cited:
            cited.append(n)
check(f"усі {nrefs} джерел згадано в тексті", set(cited) == set(range(1, nrefs + 1)),
      f"не згадано: {sorted(set(range(1, nrefs + 1)) - set(cited))}")
check("джерела в порядку першої згадки", cited == sorted(cited), str(cited[:12]))

# 10. обсяг основного тексту
intro_p = next(i for i, p in enumerate(pages) if re.search(r"^\s*ВСТУП\s*$", p, re.M) and i > toc_end)
app_p = next(i for i, p in enumerate(pages) if re.search(r"^\s*ДОДАТОК А\s*$", p, re.M))
refs_p = next(i for i, p in enumerate(pages) if re.search(r"^\s*СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ\s*$", p, re.M) and i > toc_end)
main_pages = refs_p - intro_p
check("основний текст 30–50 сторінок (без додатків)", 30 <= main_pages <= 50,
      f"вступ–висновки: {main_pages} с.; усього {len(pages)} с., додатки з с. {app_p + 1}")
print("\nПІДСУМОК:", "усе відповідає" if ok_all else "є невідповідності")
