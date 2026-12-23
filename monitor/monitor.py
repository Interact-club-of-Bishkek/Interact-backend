"""
Мониторинг сайта Interact: присылает в Telegram статус сайта, ошибки из логов
контейнеров и предупреждения о ресурсах сервера.

Работает в отдельном контейнере `monitor` (см. docker-compose.yml) и использует
только стандартную библиотеку Python. Документация: /admin/docs/monitoring/.

Переменные окружения:
  MONITOR_BOT_TOKEN   токен бота для уведомлений (если пусто, берётся BOT_TOKEN)
  MONITOR_CHAT_IDS    id чатов через запятую, куда слать уведомления
  MONITOR_COMMANDS    1 — отвечать на команды (/status, /logs ...). Включайте,
                      только если у мониторинга свой бот: иначе он будет
                      конфликтовать с основным ботом за обновления.
  MONITOR_SITE_URL    внешний адрес сайта, по умолчанию https://interact-club.kg/
  MONITOR_INTERVAL    период проверок в секундах, по умолчанию 60
  MONITOR_REPORT_HOUR час ежедневного отчёта (Бишкек), по умолчанию 9
  MONITOR_DISK_WARN   порог диска в %, по умолчанию 85
  MONITOR_MEM_WARN    порог занятой памяти в %, по умолчанию 90
"""
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timedelta, timezone

# ------------------------------------------------------------------ настройки

TOKEN = os.getenv("MONITOR_BOT_TOKEN") or os.getenv("BOT_TOKEN", "")
CHAT_IDS = [c.strip() for c in os.getenv("MONITOR_CHAT_IDS", "").split(",") if c.strip()]
COMMANDS_ENABLED = os.getenv("MONITOR_COMMANDS", "0") == "1"
SITE_URL = os.getenv("MONITOR_SITE_URL", "https://interact-club.kg/")
SITE_HOST = urllib.parse.urlparse(SITE_URL).hostname or "interact-club.kg"
BACKEND_URL = os.getenv("MONITOR_BACKEND_URL", "http://backend:8000/")
INTERVAL = int(os.getenv("MONITOR_INTERVAL", "60"))
REPORT_HOUR = int(os.getenv("MONITOR_REPORT_HOUR", "9"))
DISK_WARN = float(os.getenv("MONITOR_DISK_WARN", "85"))
MEM_WARN = float(os.getenv("MONITOR_MEM_WARN", "90"))
COMPOSE_PROJECT = os.getenv("MONITOR_COMPOSE_PROJECT", "")  # пусто = свой проект
HOST_FS = os.getenv("MONITOR_HOST_FS", "/backups")  # любой каталог с корневого диска сервера
BACKUP_DIR = os.getenv("MONITOR_BACKUP_DIR", "/backups/daily")
DOCKER_SOCK = "/var/run/docker.sock"

TZ = timezone(timedelta(hours=6))  # Asia/Bishkek, без перехода на летнее время
FAILS_BEFORE_ALERT = 2             # столько проверок подряд должно упасть
REMIND_EVERY = 6 * 3600            # повтор предупреждения о ресурсах
DEDUP_WINDOW = 15 * 60             # одинаковая ошибка не чаще раза в 15 минут
TG_LIMIT = 3900
RESTART_GRACE = 120                # секунд тишины об ошибках nginx после перезапуска бэкенда                    # запас до лимита Telegram в 4096 символов


def now():
    return datetime.now(TZ)


def log(msg):
    print(f"[{now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def human_duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} с"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} мин"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} ч {minutes} мин"
    days, hours = divmod(hours, 24)
    return f"{days} д {hours} ч"


# ------------------------------------------------------------------ Telegram

class Telegram:
    """Отправка с повторами: связь сервера с Telegram иногда пропадает."""

    def __init__(self, token, chat_ids):
        self.base = f"https://api.telegram.org/bot{token}/"
        self.chat_ids = chat_ids
        self.queue = deque(maxlen=100)
        self.lock = threading.Lock()

    def api(self, method, params, timeout=20):
        data = urllib.parse.urlencode(params).encode()
        req = urllib.request.Request(self.base + method, data=data)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())

    def send(self, text, chat_ids=None):
        for chunk in split_message(text):
            for chat_id in (chat_ids or self.chat_ids):
                with self.lock:
                    self.queue.append((chat_id, chunk))
        self.flush()

    def flush(self):
        with self.lock:
            while self.queue:
                chat_id, text = self.queue[0]
                if not self._send_one(chat_id, text):
                    return  # оставляем в очереди, попробуем при следующей проверке
                self.queue.popleft()

    def _send_one(self, chat_id, text):
        for attempt in range(3):
            try:
                self.api("sendMessage", {
                    "chat_id": chat_id, "text": text, "parse_mode": "HTML",
                    "disable_web_page_preview": "true",
                })
                return True
            except urllib.error.HTTPError as e:
                body = e.read().decode(errors="replace")
                log(f"Telegram HTTP {e.code}: {body[:300]}")
                if e.code == 429:
                    time.sleep(5 * (attempt + 1))
                    continue
                if 400 <= e.code < 500:
                    return True  # сообщение не уйдёт никогда (неверный чат или разметка), не держим очередь
            except Exception as e:  # сеть
                log(f"Telegram недоступен: {e}")
                time.sleep(3 * (attempt + 1))
        return False


def split_message(text):
    if len(text) <= TG_LIMIT:
        return [text]
    parts, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > TG_LIMIT:
            if current:
                parts.append(current)
            current = line[:TG_LIMIT]
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        parts.append(current)
    # если разрезали внутри <pre>, закрываем и открываем тег заново
    fixed = []
    for part in parts:
        if part.count("<pre>") > part.count("</pre>"):
            part += "</pre>"
        if part.count("</pre>") > part.count("<pre>"):
            part = "<pre>" + part
        fixed.append(part)
    return fixed


# ------------------------------------------------------------------ Docker API

class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout=15):
        super().__init__("localhost", timeout=timeout)
        self.unix_path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.unix_path)
        self.sock = sock


def docker_get(path, raw=False):
    conn = UnixHTTPConnection(DOCKER_SOCK)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        if resp.status >= 400:
            raise RuntimeError(f"Docker API {resp.status}: {body[:200]!r}")
        return body if raw else json.loads(body)
    finally:
        conn.close()


def demux_logs(raw):
    """Docker отдаёт логи кадрами: 8 байт заголовка + текст (если у контейнера нет TTY)."""
    out, i = [], 0
    if raw[:1] not in (b"\x00", b"\x01", b"\x02"):
        return raw.decode(errors="replace")
    while i + 8 <= len(raw):
        size = int.from_bytes(raw[i + 4:i + 8], "big")
        out.append(raw[i + 8:i + 8 + size])
        i += 8 + size
    return b"".join(out).decode(errors="replace")


def container_logs(container_id, since=None, tail=None):
    query = {"stdout": 1, "stderr": 1}
    if since is not None:
        query["since"] = int(since)
    if tail is not None:
        query["tail"] = tail
    raw = docker_get(f"/containers/{container_id}/logs?{urllib.parse.urlencode(query)}", raw=True)
    return demux_logs(raw)


def own_compose_project():
    try:
        info = docker_get(f"/containers/{socket.gethostname()}/json")
        return info["Config"]["Labels"].get("com.docker.compose.project", "")
    except Exception:
        return ""


def list_containers(project):
    flt = json.dumps({"label": [f"com.docker.compose.project={project}"]})
    items = docker_get(f"/containers/json?all=1&filters={urllib.parse.quote(flt)}")
    result = {}
    for c in items:
        service = c["Labels"].get("com.docker.compose.service", c["Names"][0].lstrip("/"))
        if service == "monitor":
            continue
        details = docker_get(f"/containers/{c['Id']}/json")
        state = details["State"]
        result[service] = {
            "id": c["Id"],
            "name": c["Names"][0].lstrip("/"),
            "status": state.get("Status"),
            "health": (state.get("Health") or {}).get("Status"),
            "restarts": details.get("RestartCount", 0),
            "started": state.get("StartedAt", ""),
            "exit_code": state.get("ExitCode"),
            "oom": state.get("OOMKilled", False),
        }
    return result


# ------------------------------------------------------------------ проверки

def http_check(url, host_header=None, timeout=15):
    """Возвращает (ok, описание, время ответа)."""
    started = time.time()
    req = urllib.request.Request(url, headers={"User-Agent": "InteractMonitor/1.0"})
    if host_header:
        req.add_header("Host", host_header)
        req.add_header("X-Forwarded-Proto", "https")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as resp:
            elapsed = time.time() - started
            return resp.status < 500, f"HTTP {resp.status}", elapsed
    except urllib.error.HTTPError as e:
        elapsed = time.time() - started
        return e.code < 500, f"HTTP {e.code}", elapsed
    except Exception as e:
        return False, f"{type(e).__name__}: {e}", time.time() - started


def disk_usage(path):
    st = os.statvfs(path)
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    used = total - st.f_bfree * st.f_frsize
    return used / total * 100 if total else 0, free, total


def memory_usage():
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            key, value = line.split(":", 1)
            info[key] = int(value.split()[0]) * 1024
    total, avail = info["MemTotal"], info.get("MemAvailable", info["MemFree"])
    swap_total, swap_free = info.get("SwapTotal", 0), info.get("SwapFree", 0)
    return (total - avail) / total * 100, avail, total, swap_total - swap_free, swap_total


def load_average():
    with open("/proc/loadavg") as f:
        return [float(x) for x in f.read().split()[:3]]


def host_uptime():
    with open("/proc/uptime") as f:
        return float(f.read().split()[0])


def fmt_bytes(n):
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit in ("Б", "КБ") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} ПБ"


def latest_backup():
    try:
        files = [os.path.join(BACKUP_DIR, f) for f in os.listdir(BACKUP_DIR) if f.endswith(".dump")]
    except FileNotFoundError:
        return None
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return newest, os.path.getmtime(newest), os.path.getsize(newest)


# ------------------------------------------------------------------ разбор логов

# Что считаем ошибкой в логах каждого сервиса
ERROR_PATTERNS = {
    "backend": re.compile(r"Traceback|\bERROR\b|\bCRITICAL\b|Internal Server Error|WORKER TIMEOUT|"
                          r"Worker .* (was sent|exited)|OperationalError|Error while"),
    "nginx": re.compile(r"\[(error|crit|alert|emerg)\]|\" 50[0-9] "),
    "db": re.compile(r"\b(FATAL|PANIC|ERROR)\b"),
}
IGNORE = re.compile(r"RequestsDependencyWarning|warnings\.warn|Not Found: |"
                    r"Invalid HTTP_HOST header|DisallowedHost|favicon\.ico|"
                    r"could not receive data from client|"
                    r"Forbidden \(CSRF|Bad Request: ")


def _is_traceback_body(line):
    return (not line.strip() or line.startswith((" ", "\t", "Traceback", "During handling",
                                                  "The above exception")))


BACKEND_RESTART_NOISE = re.compile(r"connect\(\) failed \(111|\" 502 |\" 504 |upstream timed out|"
                                   r"no live upstreams|could not be resolved")


def extract_events(service, text):
    """Разбивает лог на события: строка с ошибкой вместе с traceback, если он идёт следом."""
    pattern = ERROR_PATTERNS.get(service)
    if not pattern:
        return []
    lines = text.splitlines()
    events, i = [], 0
    while i < len(lines):
        line = lines[i]
        if IGNORE.search(line):
            # пропускаем и traceback, который идёт сразу за игнорируемой строкой
            i += 1
            if i < len(lines) and lines[i].startswith("Traceback"):
                i += 1
                while i < len(lines) and _is_traceback_body(lines[i]):
                    i += 1
                i += 1  # строка с самим исключением
            continue
        if not pattern.search(line):
            i += 1
            continue
        block = [line]
        j = i + 1
        has_tb = "Traceback" in line or (j < len(lines) and lines[j].startswith("Traceback"))
        if has_tb:
            # тело traceback: строки с отступом; заканчивается строкой с самим исключением
            while j < len(lines) and len(block) < 80:
                block.append(lines[j])
                j += 1
                if j < len(lines) and not _is_traceback_body(lines[j]):
                    block.append(lines[j])  # "ValueError: ..."
                    j += 1
                    if j < len(lines) and lines[j].startswith(("During handling", "The above exception")):
                        continue
                    break
        # traceback без заголовка: решаем по строке с исключением (например, DisallowedHost)
        if not any(IGNORE.search(b) for b in block[-3:]):
            events.append("\n".join(block).rstrip())
        i = j
    return events


def signature(service, event):
    last = event.strip().splitlines()[-1] if event.strip() else event
    # убираем числа, адреса и время, чтобы одинаковые ошибки склеивались
    norm = re.sub(r"\d+", "N", last)
    norm = re.sub(r"0x[0-9a-fA-F]+", "X", norm)
    return hashlib.sha1(f"{service}:{norm}".encode()).hexdigest()[:12]


# ------------------------------------------------------------------ монитор

class Monitor:
    def __init__(self):
        self.tg = Telegram(TOKEN, CHAT_IDS)
        self.project = COMPOSE_PROJECT or own_compose_project()
        self.site_fails = 0
        self.site_down_since = None
        self.site_last_error = ""
        self.containers = {}
        self.log_since = {}
        self.seen_errors = {}      # подпись -> (время последней отправки, сколько раз скрыто)
        self.recent_errors = deque(maxlen=30)
        self.resource_alerts = {}  # ключ -> время последнего предупреждения
        self.stats = self.empty_stats()
        self.last_report_day = now().date() if now().hour >= REPORT_HOUR else None
        self.started = time.time()
        self.restart_grace_until = 0  # пока бэкенд перезапускается, его 502 в nginx — не новость

    @staticmethod
    def empty_stats():
        return {"checks": 0, "fails": 0, "errors": 0, "downtime": 0.0, "slowest": 0.0, "since": time.time()}

    # ---------- уведомления
    def alert(self, text):
        log("ALERT " + text.replace("\n", " | ")[:300])
        self.tg.send(text)

    # ---------- сайт
    def check_site(self):
        ok_ext, desc_ext, t_ext = http_check(SITE_URL)
        ok_int, desc_int, t_int = http_check(BACKEND_URL, host_header=SITE_HOST)
        ok = ok_ext and ok_int
        self.stats["checks"] += 1
        self.stats["slowest"] = max(self.stats["slowest"], t_ext if ok_ext else 0)

        if ok:
            if self.site_down_since is not None:
                duration = time.time() - self.site_down_since
                self.stats["downtime"] += duration
                self.alert(f"🟢 <b>Сайт снова работает</b>\nПростой: {human_duration(duration)}\n"
                           f"Сейчас: {esc(desc_ext)}, ответ за {t_ext:.1f} с")
            self.site_fails, self.site_down_since = 0, None
            if t_ext > 10:
                self.resource_warning("slow", f"🐢 <b>Сайт отвечает медленно</b>: {t_ext:.1f} с")
            return

        self.stats["fails"] += 1
        self.site_fails += 1
        where = []
        if not ok_ext:
            where.append(f"снаружи ({esc(SITE_URL)}): {esc(desc_ext)}")
        if not ok_int:
            where.append(f"бэкенд внутри сервера: {esc(desc_int)}")
        self.site_last_error = "; ".join(where)
        if self.site_fails == FAILS_BEFORE_ALERT:
            self.site_down_since = time.time() - INTERVAL * (FAILS_BEFORE_ALERT - 1)
            hint = ""
            if ok_int and not ok_ext:
                hint = "\n\nБэкенд отвечает, значит проблема в nginx, Cloudflare, DNS или сети."
            elif not ok_int:
                hint = "\n\nНе отвечает сам бэкенд. Последние строки его лога ниже."
            text = f"🔴 <b>Сайт недоступен</b>\n" + "\n".join("• " + w for w in where) + hint
            if not ok_int and "backend" in self.containers:
                try:
                    tail = container_logs(self.containers["backend"]["id"], tail=25)
                    text += f"\n<pre>{esc(tail[-2500:])}</pre>"
                except Exception as e:
                    text += f"\n(лог недоступен: {esc(e)})"
            self.alert(text)

    # ---------- контейнеры
    def check_containers(self):
        try:
            current = list_containers(self.project)
        except Exception as e:
            self.resource_warning("docker", f"⚠️ Нет доступа к Docker: {esc(e)}")
            return
        for service, c in current.items():
            prev = self.containers.get(service)
            problems = []
            if c["status"] != "running":
                if not prev or prev["status"] == "running":
                    problems.append(f"остановлен (статус {c['status']}, код выхода {c['exit_code']})")
            if c["oom"] and (not prev or not prev["oom"]):
                problems.append("убит из-за нехватки памяти (OOM)")
            if c["health"] == "unhealthy" and (not prev or prev["health"] != "unhealthy"):
                problems.append("healthcheck не проходит")
            if prev and c["restarts"] > prev["restarts"]:
                problems.append(f"перезапустился сам (всего перезапусков: {c['restarts']})")
            elif prev and c["started"] != prev["started"] and c["status"] == "running":
                self.alert(f"🔄 Контейнер <b>{esc(c['name'])}</b> перезапущен (деплой или ручной перезапуск)")
            if service == "backend" and prev and (c["started"] != prev["started"] or c["status"] != "running"):
                self.restart_grace_until = time.time() + RESTART_GRACE
            if prev and prev["status"] != "running" and c["status"] == "running":
                self.alert(f"✅ Контейнер <b>{esc(c['name'])}</b> снова работает")
            if problems:
                text = f"🚨 <b>Контейнер {esc(c['name'])}</b>: " + "; ".join(problems)
                try:
                    tail = container_logs(c["id"], tail=30)
                    text += f"\n<pre>{esc(tail[-2500:])}</pre>"
                except Exception:
                    pass
                self.alert(text)
        for service in set(self.containers) - set(current):
            self.alert(f"🚨 Контейнер <b>{esc(service)}</b> пропал (удалён или не создан)")
        self.containers = current

    # ---------- логи
    def check_logs(self):
        batch = []
        for service, c in self.containers.items():
            if c["status"] != "running":
                continue
            since = self.log_since.get(service)
            until = time.time()
            if since is None:
                self.log_since[service] = until  # при старте старые логи не разбираем
                continue
            try:
                text = container_logs(c["id"], since=since)
            except Exception as e:
                log(f"Логи {service}: {e}")
                continue
            self.log_since[service] = until
            for event in extract_events(service, text):
                if (service == "nginx" and time.time() < self.restart_grace_until
                        and BACKEND_RESTART_NOISE.search(event)):
                    continue  # запросы, пришедшие в секунды перезапуска бэкенда
                self.stats["errors"] += 1
                self.recent_errors.append((now(), service, event))
                sig = signature(service, event)
                last_sent, hidden = self.seen_errors.get(sig, (0, 0))
                if time.time() - last_sent < DEDUP_WINDOW:
                    self.seen_errors[sig] = (last_sent, hidden + 1)
                    continue
                self.seen_errors[sig] = (time.time(), 0)
                repeat = f" (повторялась ещё {hidden} раз)" if hidden else ""
                batch.append(f"<b>{esc(service)}</b>{repeat}\n<pre>{esc(event[-1500:])}</pre>")
        if batch:
            header = "❗ <b>Ошибки в логах</b>\n\n"
            text = header
            for item in batch:
                if len(text) + len(item) > TG_LIMIT:
                    self.alert(text)
                    text = header
                text += item + "\n"
            self.alert(text)

    # ---------- ресурсы
    def resource_warning(self, key, text):
        last = self.resource_alerts.get(key)
        if last is None or time.time() - last > REMIND_EVERY:
            self.resource_alerts[key] = time.time()
            self.alert(text)

    def resource_ok(self, key, text):
        if self.resource_alerts.pop(key, None) is not None:
            self.alert(text)

    def check_resources(self):
        try:
            pct, free, total = disk_usage(HOST_FS)
            if pct >= DISK_WARN:
                self.resource_warning("disk", f"💾 <b>Диск заполнен на {pct:.0f}%</b>\n"
                                              f"Свободно {fmt_bytes(free)} из {fmt_bytes(total)}.\n"
                                              f"Что чистить: /admin/docs/server/#disk")
            elif pct < DISK_WARN - 5:
                self.resource_ok("disk", f"💾 Диск в норме: {pct:.0f}%")
        except Exception as e:
            log(f"Диск: {e}")
        try:
            pct, avail, total, swap_used, swap_total = memory_usage()
            if pct >= MEM_WARN:
                self.resource_warning("mem", f"🧠 <b>Память занята на {pct:.0f}%</b>\n"
                                             f"Доступно {fmt_bytes(avail)} из {fmt_bytes(total)}, "
                                             f"swap {fmt_bytes(swap_used)} из {fmt_bytes(swap_total)}")
            elif pct < MEM_WARN - 10:
                self.resource_ok("mem", f"🧠 Память в норме: {pct:.0f}%")
        except Exception as e:
            log(f"Память: {e}")
        try:
            load1, load5, _ = load_average()
            cpus = os.cpu_count() or 1
            if load5 > cpus * 2:
                self.resource_warning("load", f"🔥 <b>Высокая нагрузка на процессор</b>: "
                                              f"{load5:.1f} за 5 минут при {cpus} ядрах")
            elif load5 < cpus:
                self.resource_ok("load", "🔥 Нагрузка на процессор в норме")
        except Exception as e:
            log(f"Нагрузка: {e}")
        backup = latest_backup()
        if backup is None:
            self.resource_warning("backup", "🗄 <b>Не найдено ни одного бэкапа базы</b> в /root/backups/daily")
        else:
            age = time.time() - backup[1]
            if age > 26 * 3600:
                self.resource_warning("backup", f"🗄 <b>Бэкап базы устарел</b>: последний "
                                                f"{human_duration(age)} назад. Проверьте cron и "
                                                f"/root/backups/backup.log")
            else:
                self.resource_ok("backup", "🗄 Бэкапы базы снова создаются")

    # ---------- отчёты
    def status_text(self):
        ok_ext, desc_ext, t_ext = http_check(SITE_URL)
        lines = [f"📊 <b>Статус Interact</b> — {now():%d.%m %H:%M}",
                 f"{'🟢' if ok_ext else '🔴'} Сайт: {esc(desc_ext)}, {t_ext:.1f} с"]
        for service, c in sorted(self.containers.items()):
            icon = "🟢" if c["status"] == "running" and c["health"] != "unhealthy" else "🔴"
            health = f", {c['health']}" if c["health"] else ""
            started = ""
            try:
                started_at = datetime.fromisoformat(c["started"][:19]).replace(tzinfo=timezone.utc)
                started = f", работает {human_duration((datetime.now(timezone.utc) - started_at).total_seconds())}"
            except Exception:
                pass
            lines.append(f"{icon} {esc(c['name'])}: {c['status']}{health}{started}")
        try:
            pct, free, total = disk_usage(HOST_FS)
            lines.append(f"💾 Диск: {pct:.0f}% (свободно {fmt_bytes(free)})")
        except Exception:
            pass
        try:
            pct, avail, total, swap_used, swap_total = memory_usage()
            lines.append(f"🧠 Память: {pct:.0f}% (доступно {fmt_bytes(avail)}), swap {fmt_bytes(swap_used)}")
            l1, l5, l15 = load_average()
            lines.append(f"🔥 Нагрузка: {l1:.2f} / {l5:.2f} / {l15:.2f}")
            lines.append(f"⏱ Сервер работает {human_duration(host_uptime())}")
        except Exception:
            pass
        backup = latest_backup()
        if backup:
            lines.append(f"🗄 Бэкап: {human_duration(time.time() - backup[1])} назад, {fmt_bytes(backup[2])}")
        else:
            lines.append("🗄 Бэкапов нет")
        return "\n".join(lines)

    def daily_report(self):
        s = self.stats
        period = time.time() - s["since"]
        uptime = 100.0
        if s["checks"]:
            uptime = 100 * (1 - s["fails"] / s["checks"])
        text = (self.status_text() +
                f"\n\n<b>За последние {human_duration(period)}</b>\n"
                f"Доступность: {uptime:.2f}%\n"
                f"Простой: {human_duration(s['downtime'])}\n"
                f"Ошибок в логах: {s['errors']}\n"
                f"Самый медленный ответ: {s['slowest']:.1f} с")
        self.alert(text)
        self.stats = self.empty_stats()

    def maybe_daily_report(self):
        today = now().date()
        if now().hour >= REPORT_HOUR and self.last_report_day != today:
            self.last_report_day = today
            self.daily_report()

    # ---------- основной цикл
    def run(self):
        log(f"Мониторинг запущен. Проект: {self.project or '?'}, чатов: {len(CHAT_IDS)}, "
            f"команды: {'вкл' if COMMANDS_ENABLED else 'выкл'}")
        if not TOKEN:
            log("Нет MONITOR_BOT_TOKEN/BOT_TOKEN — уведомления отправляться не будут")
        if not CHAT_IDS:
            log("MONITOR_CHAT_IDS пуст — уведомления отправляться не будут. "
                "Напишите боту /start и посмотрите id в этом логе.")
        self.check_containers()
        self.alert("🤖 <b>Мониторинг запущен</b>\n\n" + self.status_text())
        if COMMANDS_ENABLED and TOKEN:
            threading.Thread(target=CommandLoop(self).run, daemon=True).start()
        while True:
            started = time.time()
            for step in (self.check_containers, self.check_site, self.check_logs,
                         self.check_resources, self.maybe_daily_report, self.tg.flush):
                try:
                    step()
                except Exception:
                    log(f"Ошибка в {step.__name__}:\n{traceback.format_exc()}")
            time.sleep(max(5, INTERVAL - (time.time() - started)))


# ------------------------------------------------------------------ команды

HELP = ("<b>Команды мониторинга</b>\n"
        "/status — состояние сайта и сервера\n"
        "/errors — последние ошибки из логов\n"
        "/logs backend 50 — последние строки лога (backend, nginx, db)\n"
        "/report — отчёт за период с последнего отчёта\n"
        "/id — показать id этого чата")


class CommandLoop:
    def __init__(self, monitor):
        self.m = monitor
        self.offset = None

    def reply(self, chat_id, text):
        self.m.tg.send(text, chat_ids=[str(chat_id)])

    def handle(self, chat_id, text, user):
        cmd, *args = text.strip().split()
        cmd = cmd.split("@")[0].lower()
        authorized = str(chat_id) in CHAT_IDS
        if cmd in ("/start", "/id"):
            if authorized:
                self.reply(chat_id, f"Этот чат подключён к мониторингу.\n\n{HELP}")
            else:
                log(f"Запрос от чата {chat_id} ({user}) — чтобы подключить, добавьте его в MONITOR_CHAT_IDS")
                self.reply(chat_id, f"id этого чата: <code>{chat_id}</code>\n"
                                    "Чтобы получать уведомления, администратор сервера должен добавить "
                                    "его в MONITOR_CHAT_IDS в файле .env.")
            return
        if not authorized:
            log(f"Команда {cmd} от неизвестного чата {chat_id} ({user}) — игнорирую")
            return
        if cmd == "/status":
            self.reply(chat_id, self.m.status_text())
        elif cmd == "/errors":
            if not self.m.recent_errors:
                self.reply(chat_id, "Ошибок в логах с момента запуска мониторинга нет 👍")
                return
            parts = [f"<b>{t:%d.%m %H:%M}</b> {esc(s)}\n<pre>{esc(e[-700:])}</pre>"
                     for t, s, e in list(self.m.recent_errors)[-8:]]
            self.reply(chat_id, "\n".join(parts))
        elif cmd == "/logs":
            service = args[0] if args else "backend"
            try:
                lines = min(int(args[1]), 200) if len(args) > 1 else 40
            except ValueError:
                lines = 40
            c = self.m.containers.get(service)
            if not c:
                self.reply(chat_id, f"Нет сервиса {esc(service)}. Есть: {', '.join(sorted(self.m.containers))}")
                return
            text = container_logs(c["id"], tail=lines)
            text = "\n".join(l for l in text.splitlines() if not IGNORE.search(l))
            self.reply(chat_id, f"<b>{esc(c['name'])}</b>, последние {lines} строк\n<pre>{esc(text[-3500:])}</pre>")
        elif cmd == "/report":
            self.m.daily_report()
        elif cmd == "/help":
            self.reply(chat_id, HELP)
        else:
            self.reply(chat_id, "Не знаю такой команды.\n\n" + HELP)

    def run(self):
        while True:
            try:
                params = {"timeout": 50, "allowed_updates": json.dumps(["message"])}
                if self.offset is not None:
                    params["offset"] = self.offset
                data = self.m.tg.api("getUpdates", params, timeout=65)
                for upd in data.get("result", []):
                    self.offset = upd["update_id"] + 1
                    msg = upd.get("message") or {}
                    text = msg.get("text", "")
                    if text.startswith("/"):
                        frm = msg.get("from", {})
                        user = frm.get("username") or frm.get("first_name", "")
                        try:
                            self.handle(msg["chat"]["id"], text, user)
                        except Exception:
                            log(f"Ошибка команды {text}:\n{traceback.format_exc()}")
            except urllib.error.HTTPError as e:
                if e.code == 409:
                    log("Telegram 409: этим токеном уже пользуется другой бот (основной бот?). "
                        "Команды отключены, уведомления продолжают работать.")
                    return
                log(f"getUpdates HTTP {e.code}")
                time.sleep(10)
            except Exception as e:
                log(f"getUpdates: {e}")
                time.sleep(10)


if __name__ == "__main__":
    Monitor().run()
