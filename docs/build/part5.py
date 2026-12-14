"""Розділ 5, висновки, список джерел, додатки."""

from pathlib import Path

import part_new

ROOT = Path(__file__).resolve().parents[2]
SHOT = ROOT / "docs" / "screenshots"


def demo(b, m):
    b.h2("4.4 Демонстрація функціональних можливостей системи")
    b.h3("Робота на реальному смартфоні")
    b.par(f"Систему перевірено на смартфоні iPhone у браузері Safari через домашню мережу Wi-Fi 5 ГГц. "
          f"На рис. {b.next_fig()} показано головний екран із реальними даними ноутбука: процесор "
          f"завантажений на 8 % при температурі 58 °C і потужності 18,2 Вт, відеокарта — 0 % і 53 °C, "
          f"зайнято 63 % оперативної пам’яті.")
    b.figure(SHOT / "combo_iphone.jpg", "Застосунок на iPhone: плитки поточних показників (ліворуч) і графіки (праворуч)", 14.0, label=("iphone_tiles", "iphone_charts"))
    b.par(f"На рис. @fig:iphone_charts@ праворуч показано графіки за 5 хвилин на тому ж телефоні. На графіку "
          f"температур видно короткі піки до 97 °C під час запуску програм — характерна поведінка "
          f"ноутбучного процесора, що на короткий час підвищує частоту (Turbo Boost). Попередження "
          f"на такі піки не спрацювали, бо вони тривали менше 3 с, — це підтверджує доцільність "
          f"параметра мінімальної тривалості.")
    b.par(f"Застосунок також працює на ПК у звичайному браузері: на широкому екрані плитки і графіки "
          f"автоматично розташовуються в кілька колонок (рис. {b.next_fig()}).")
    b.figure(SHOT / "desktop_c.png", "Застосунок у браузері на ПК (широкий екран)", 11.5, label="desktop")

    b.h3("Сценарій демонстрації роботи системи")
    b.par("Для показу роботи системи (наприклад, на захисті) рекомендовано таку послідовність, що "
          "займає 5–7 хвилин:", keep_next=True)
    b.bullets([
        "запустити тести командою python -m pytest -v tests у папці agent — 21 тест проходить за "
        "≈ 25 с, що підтверджує працездатність усіх модулів",
        "показати консоль агента з адресою для телефона і джерелами даних, відкрити адресу на "
        "телефоні — плитки заповнюються даними, графіки одразу показують історію (retain)",
        "відкрити ту саму адресу на другому телефоні або ноутбуці — обидва пристрої показують "
        "однакові дані без додаткового навантаження на ПК",
        "запустити гру, рендеринг або стрес-тест (tools/bench.py stress) і показати, як "
        "температура перетинає пунктир порогу, з’являється червоний банер, лунає звук і "
        "з’являється запис у журналі",
        "показати блок «Діагностика зв’язку»: RTT у мілісекундах і нуль втрачених пакетів",
        "зупинити агент (Ctrl+C) — на телефоні з’являється «ПК офлайн»; запустити знову — дані "
        "відновлюються, а журнал попереджень зберігся",
    ], numbered=True)
    b.par("Для доступу поза домашньою мережею можна наперед створити безкоштовний кластер HiveMQ "
          "Cloud, вказати його адресу в config.json агента і в налаштуваннях застосунку та показати "
          "роботу через мобільний інтернет.")


def appendix_a(b):
    b.appendix("А", "Інструкція з запуску проєкту")
    b.par("Для запуску потрібні ПК з Windows 10/11, Python 3.10 або новіший (не потрібен для exe-версії "
          "агента), Docker Desktop або встановлений Mosquitto, LibreHardwareMonitor для температур і "
          "смартфон у тій самій мережі Wi-Fi. Розгортання складається з чотирьох кроків.")
    b.par("**Крок 1. Брокер.** У папці broker виконати команду:", keep_next=True)
    b.code("docker compose up -d")
    b.par("Docker завантажить образ eclipse-mosquitto:2 і запустить контейнер pcmon-mosquitto з "
          "портами 1883 і 9001. Параметр restart: unless-stopped забезпечує автоматичний запуск "
          "брокера разом із Docker Desktop.")
    b.par("**Крок 2. Датчики.** Запустити LibreHardwareMonitor від імені адміністратора, погодитися "
          "на встановлення драйвера PawnIO і ввімкнути Options → Remote Web Server → Run (порт 8085). "
          "Щоб не повторювати це щоразу, ввімкнути Run On Windows Startup і Start Minimized.")
    b.par("**Крок 3. Агент.** Створити віртуальне середовище й запустити агент:", keep_next=True)
    b.code('''cd agent
py -m venv .venv
.venv\\Scripts\\pip install -r requirements.txt
.venv\\Scripts\\python.exe agent.py''')
    b.par("Або двічі клацнути pcmon-agent.exe. Агент виводить у консоль версію, ідентифікатор ПК, "
          "адреси для телефона і доступні джерела даних:", keep_next=True)
    b.code('''PC Monitor agent 0.2.0  |  ПК: desktop-p2nn693  |  топіки: pcmon/desktop-p2nn693/…
[i] Веб-застосунок: відкрийте на телефоні (та сама Wi-Fi мережа):
      http://192.168.10.196:8080
    на цьому ПК: http://localhost:8080
[i] Джерела даних: psutil=так, LibreHardwareMonitor=так, NVML=так
[+] Підключено до брокера localhost:1883
[22:33:45] КРИТИЧНО: Температура CPU 100 °C (поріг 85 °C)
[22:33:54] Норма: Температура CPU 58 °C (нижче порогу 75 °C)''', size=9)
    b.par("**Крок 4. Брандмауер і телефон.** Дозволити вхідні з’єднання на порти 8080 і 9001 "
          "(один раз, від імені адміністратора) і відкрити на телефоні адресу з консолі агента:", keep_next=True)
    b.code('netsh advfirewall firewall add rule name="PC Monitor" dir=in action=allow ^\n'
           '      protocol=TCP localport=8080,9001')
    b.par("У Chrome на Android через меню «Додати на головний екран», а в Safari на iOS через "
          "«Поділитися → На початковий екран» застосунок встановлюється з іконкою як звичайна програма.")
    b.par("Для доступу поза домашньою мережею в config.json агента вказується хмарний брокер "
          "(host, port 8883, tls: true, username, password), а в налаштуваннях застосунку — адреса "
          "wss://<кластер>:8884/mqtt; сторінку застосунку тоді розміщують на будь-якому HTTPS-хостингу.")
    b.par("Щоб запустити агент на іншому ПК без Python, у папці agent виконати build_exe.ps1 і "
          "скопіювати pcmon-agent.exe разом із config.json. Тести запускаються командою "
          "python -m pytest -v tests у папці agent (інтеграційні — за працюючого брокера).")


def conclusions(b, m):
    b.h1("ВИСНОВКИ", chapter=False)
    b.par("У курсовій роботі спроєктовано та реалізовано IoT-систему, що в реальному часі збирає "
          "телеметрію персонального комп’ютера і бездротово передає її на смартфони для "
          "візуалізації з історією показників і попередженнями про критичні стани.")
    b.h2("Отримані результати")
    b.bullets([
        "Проаналізовано джерела телеметрії ПК, бездротові технології (Wi-Fi, BLE, Zigbee, LoRaWAN) і "
        "протоколи прикладного рівня (HTTP, CoAP, WebSocket, MQTT). Обґрунтовано вибір Wi-Fi і MQTT: "
        "лише ця комбінація дає низьку затримку, роботу з браузера без додаткового обладнання, "
        "розсилку багатьом клієнтам, збереження останнього стану і виявлення аварійного відключення",
        "Розроблено агент мовою Python, що щосекунди збирає понад 20 показників із трьох джерел "
        "(psutil, LibreHardwareMonitor, NVML), обчислює попередження з порогами, гістерезисом і "
        "мінімальною тривалістю, зберігає історію за 30 хв і журнал подій, публікує дані в MQTT та "
        "роздає веб-застосунок. Агент збирається в один exe-файл для інших користувачів",
        "Спроєктовано структуру топіків і формат повідомлень із використанням QoS, retain і Last Will: "
        "новий телефон миттєво отримує стан, історію та журнал, а вимкнення ПК виявляється навіть "
        "при аварії",
        "Розроблено веб-застосунок (PWA) для Android та iOS з плитками, власним модулем графіків, "
        "банером попереджень зі звуком і вібрацією, журналом, вибором ПК і діагностикою каналу на "
        "основі вимірювання «ping – pong»",
        f"Систему перевірено 21 автоматизованим тестом і вимірюваннями: медіана RTT з iPhone "
        f"через Wi-Fi — {m['phone']['p50']} мс (на ПК — {m['rtt_ws_p50']} мс), втрат пакетів за тривалого спостереження — {m['lost']}, агент "
        f"споживає {m['agent_cpu']} % CPU і {m['agent_rss']} МБ RAM, 50 одночасних клієнтів "
        f"обслуговуються без втрат, після перезапуску брокера зв’язок відновлюється автоматично "
        f"за кілька секунд, перегрів процесора під навантаженням коректно виявляється",
        "Під час тестування на реальному обладнанні виявлено й усунено три проблеми: неправильну "
        "частоту CPU з psutil у Windows, збої NVML на ноутбуці з перемиканням графіки та некоректний "
        "вимір затримки через розбіжність годинників ПК і телефона",
    ])
    part_new.advantages(b)
    b.h2("Напрями подальшого розвитку системи")
    b.par("Систему доцільно розвивати в таких напрямах:", keep_next=True)
    b.bullets([
        "читати датчики безпосередньо через бібліотеку LibreHardwareMonitorLib (pythonnet), щоб не "
        "запускати окрему програму",
        "додати системні push-сповіщення (Web Push) через HTTPS-хостинг застосунку, щоб отримувати "
        "попередження при закритій сторінці",
        "зберігати тривалу історію в базі часових рядів (InfluxDB) і будувати звіти за добу та тиждень",
        "додати агент для Linux і macOS та нативний застосунок для Android з віджетом на головному екрані",
        "додати керування ПК з телефона (вимкнення, перезапуск, профіль вентиляторів) із підтвердженням "
        "дії та окремими правами в ACL",
    ])
    b.h2("Перспективи практичного використання")
    b.par("Систему можна використовувати геймерам і розробникам для контролю нагріву під "
          "навантаженням, адміністраторам комп’ютерних класів і невеликих офісів для одночасного "
          "спостереження за кількома ПК, а також як навчальний приклад повного IoT-ланцюжка "
          "«датчик → мережа → брокер → візуалізація» на стандартних відкритих протоколах.")


REFS = [
    "Al-Fuqaha A., Guizani M., Mohammadi M., Aledhari M., Ayyash M. Internet of Things: A Survey on Enabling "
    "Technologies, Protocols, and Applications. IEEE Communications Surveys & Tutorials. 2015. Vol. 17, No. 4. "
    "P. 2347–2376. DOI: 10.1109/COMST.2015.2444095.",
    "Atzori L., Iera A., Morabito G. The Internet of Things: A survey. Computer Networks. 2010. Vol. 54, No. 15. "
    "P. 2787–2805. DOI: 10.1016/j.comnet.2010.05.010.",
    "Lin J., Yu W., Zhang N., Yang X., Zhang H., Zhao W. A Survey on Internet of Things: Architecture, Enabling "
    "Technologies, Security and Privacy, and Applications. IEEE Internet of Things Journal. 2017. Vol. 4, No. 5. "
    "P. 1125–1142.",
    "ISO/IEC 30141:2018. Internet of Things (IoT) — Reference Architecture. Geneva : ISO, 2018.",
    "MQTT Version 3.1.1 : OASIS Standard / ed. by A. Banks, R. Gupta. OASIS, 2014. URL: "
    "https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/mqtt-v3.1.1.html (дата звернення: 01.12.2026).",
    "psutil documentation. URL: https://psutil.readthedocs.io (дата звернення: 01.12.2026).",
    "Intel Core i7-10750H Processor : product specifications. Intel Corporation. URL: "
    "https://www.intel.com/content/www/us/en/products/sku/201837 (дата звернення: 01.12.2026).",
    "LibreHardwareMonitor : source code and releases. GitHub. URL: "
    "https://github.com/LibreHardwareMonitor/LibreHardwareMonitor (дата звернення: 01.12.2026).",
    "NVML API Reference Guide. NVIDIA Corporation. URL: https://docs.nvidia.com/deploy/nvml-api/ "
    "(дата звернення: 01.12.2026).",
    "IEEE 802.11ax-2021. IEEE Standard for Information Technology — Wireless LANs — Amendment 1: Enhancements "
    "for High-Efficiency WLAN. New York : IEEE, 2021.",
    "Bluetooth Core Specification Version 5.4. Bluetooth SIG, 2023. URL: "
    "https://www.bluetooth.com/specifications/specs/core-specification-5-4/ (дата звернення: 01.12.2026).",
    "IEEE 802.15.4-2020. IEEE Standard for Low-Rate Wireless Networks. New York : IEEE, 2020.",
    "LoRaWAN L2 1.0.4 Specification. LoRa Alliance, 2020. URL: https://resources.lora-alliance.org "
    "(дата звернення: 01.12.2026).",
    "Naik N. Choice of effective messaging protocols for IoT systems: MQTT, CoAP, AMQP and HTTP. 2017 IEEE "
    "International Systems Engineering Symposium (ISSE). Vienna, 2017. P. 1–7.",
    "Dizdarević J., Carpio F., Jukan A., Masip-Bruin X. A Survey of Communication Protocols for Internet of "
    "Things and Related Challenges of Fog and Cloud Computing Integration. ACM Computing Surveys. 2019. "
    "Vol. 51, No. 6. Article 116.",
    "Fielding R., Nottingham M., Reschke J. HTTP Semantics : RFC 9110. IETF, 2022. URL: "
    "https://www.rfc-editor.org/rfc/rfc9110 (дата звернення: 01.12.2026).",
    "Shelby Z., Hartke K., Bormann C. The Constrained Application Protocol (CoAP) : RFC 7252. IETF, 2014.",
    "Fette I., Melnikov A. The WebSocket Protocol : RFC 6455. IETF, 2011. URL: "
    "https://www.rfc-editor.org/rfc/rfc6455 (дата звернення: 01.12.2026).",
    "MQTT Version 5.0 : OASIS Standard / ed. by A. Banks, E. Briggs, K. Borgendale, R. Gupta. OASIS, 2019. "
    "URL: https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html (дата звернення: 01.12.2026).",
    "MQTT.js : the MQTT client for Node.js and the browser. GitHub. URL: https://github.com/mqttjs/MQTT.js "
    "(дата звернення: 01.12.2026).",
    "Progressive web apps. MDN Web Docs. Mozilla. URL: "
    "https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps (дата звернення: 01.12.2026).",
    "Rescorla E. The Transport Layer Security (TLS) Protocol Version 1.3 : RFC 8446. IETF, 2018.",
    "Light R. A. Mosquitto: server and client implementation of the MQTT protocol. Journal of Open Source "
    "Software. 2017. Vol. 2, No. 13. P. 265. DOI: 10.21105/joss.00265.",
    "Eclipse Mosquitto documentation: mosquitto.conf. Eclipse Foundation. URL: "
    "https://mosquitto.org/man/mosquitto-conf-5.html (дата звернення: 01.12.2026).",
    "Eclipse Paho MQTT Python Client documentation. URL: https://eclipse.dev/paho/files/paho.mqtt.python/html/ "
    "(дата звернення: 01.12.2026).",
    "PyInstaller Manual. URL: https://pyinstaller.org/en/stable/ (дата звернення: 01.12.2026).",
    "Docker Docs: Docker Compose. Docker Inc. URL: https://docs.docker.com/compose/ (дата звернення: 01.12.2026).",
    "HiveMQ Cloud documentation. HiveMQ GmbH. URL: https://docs.hivemq.com/hivemq-cloud/ "
    "(дата звернення: 01.12.2026).",
    "AIDA64 User’s Manual: SensorPanel and RemoteSensor. FinalWire Ltd. URL: https://www.aida64.com "
    "(дата звернення: 01.12.2026).",
    "HASS.Agent documentation. URL: https://hassagent.readthedocs.io (дата звернення: 01.12.2026).",
]


def references(b, order=None):
    """Джерела в порядку першої згадки в тексті (order — старі номери в новому порядку)."""
    b.h1("СПИСОК ВИКОРИСТАНИХ ДЖЕРЕЛ", chapter=False)
    order = order or list(range(1, len(REFS) + 1))
    for i, old in enumerate(order, 1):
        b.par(f"{i}. {REFS[old - 1]}")


def appendix_c(b):
    root = ROOT
    b.appendix("В", "Фрагменти програмного коду")
    b.par("Повний вихідний код розміщено в репозиторії проєкту. Нижче наведено модуль попереджень, "
          "фрагмент агента з обробниками MQTT і головним циклом та файл налаштувань.")
    b.listing_caption("Лістинг В.1 – Модуль попереджень (agent/alerts.py)")
    b.code((root / "agent" / "alerts.py").read_text(encoding="utf-8"), size=9)
    b.listing_caption("Лістинг В.2 – Обробники MQTT і головний цикл агента (фрагмент agent/agent.py)")
    src = (root / "agent" / "agent.py").read_text(encoding="utf-8")
    start = src.index("    # ---- MQTT ----")
    end = src.index("    def shutdown(self):")
    b.code(src[start:end], size=8.5)
    import json
    cfg = json.loads((root / "agent" / "config.json").read_text(encoding="utf-8-sig"))
    lines = ["{"]
    keys = list(cfg)
    for i, k in enumerate(keys):
        v = cfg[k]
        end_ = "," if i < len(keys) - 1 else ""
        if isinstance(v, dict) and all(isinstance(x, dict) for x in v.values()):
            lines.append(f'  "{k}": {{')
            sub = list(v)
            for j, sk in enumerate(sub):
                lines.append(f'    "{sk}": {json.dumps(v[sk], ensure_ascii=False)}' + ("," if j < len(sub) - 1 else ""))
            lines.append("  }" + end_)
        else:
            lines.append(f'  "{k}": {json.dumps(v, ensure_ascii=False)}{end_}')
    lines.append("}")
    b.listing_caption("Лістинг В.3 – Файл налаштувань агента (agent/config.json)")
    b.code("\n".join(lines), size=9)
    from moved_code import LISTINGS
    for num, title, code in LISTINGS:
        b.listing_caption(f"Лістинг {num} – {title}")
        b.code(code)
