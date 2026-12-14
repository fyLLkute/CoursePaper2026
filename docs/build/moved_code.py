"""Лістинги, перенесені з розділу 3 до додатка В (генерується скриптом)."""

LISTINGS = [
    ('В.4', 'Читання NVML з повторним підключенням (agent/sensors.py)', '''def read(self) -> dict | None:
    if not self.present:
        return None
    if not self.available and not self._init():
        return None
    out = self._read_once()
    if (out["load"] is None or out["temp"] is None) and self._init():
        out = self._read_once()   # драйвер «завис» — перепідключились і читаємо ще раз
    return out'''),
    ('В.5', 'Конфігурація брокера для локальної мережі (broker/mosquitto.conf)', '''listener 1883 0.0.0.0
protocol mqtt

listener 9001 0.0.0.0
protocol websockets

allow_anonymous true
persistence false'''),
    ('В.6', 'Права доступу до топіків (broker/acl.txt)', '''user agent
topic readwrite pcmon/#

# телефон лише читає дані; писати може тільки ping для виміру затримки
user phone
topic read pcmon/#
topic write pcmon/+/ping'''),
    ('В.7', 'Надсилання ping і обробка pong (web/app.js)', '''// app.js: надсилання ping кожні 2 с
c.publish(`${state.prefix}/${state.current}/ping`,
          JSON.stringify({ c: state.clientId, t: performance.now() }));

// отримання pong: відповідь іншому телефону ігнорується
function onPong(p, d) {
  if (d.c !== state.clientId) return;
  p.rtt.push(performance.now() - d.t);
}'''),
    ('В.8', 'Збирання виконуваного файлу агента (agent/build_exe.ps1)', '''py -m venv .venv
.venv\\Scripts\\python.exe -m pip install -r requirements.txt pyinstaller
.venv\\Scripts\\python.exe -m PyInstaller --onefile --name pcmon-agent ^
        --add-data "..\\web;web" agent.py'''),
]
