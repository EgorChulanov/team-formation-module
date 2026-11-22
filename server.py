"""Local web application and HTTP integration for the team comparison module."""

import argparse
import json
import signal
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

import engine
import neural
import selection
from language_model import LocalDiscussion, discussion_facts

VERSION = "1.3.1"
APP_ID = "team-roles-socionics"
ROOT = Path(__file__).resolve().parent
STATIC_FILES = {
    "/assets/team-mark.svg": ("assets/team-mark.svg", "image/svg+xml"),
    "/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
}
MODEL = LocalDiscussion()
EXPLANATION_SLOTS = threading.BoundedSemaphore(2)
MAX_JSON = 131072


def analyze_request(data):
    members = data.get("members", [])
    if not isinstance(members, list) or len(members) > 48:
        raise ValueError("В одном составе может быть до 48 участников.")
    return engine.analyze(data.get("required_roles", []), members, data.get("required_skills", []))


def explain_request(data):
    selected = data.get("model")
    if selected is not None and (not isinstance(selected, str) or not (0 < len(selected) <= 255)):
        raise ValueError("Укажите имя установленной модели из списка.")
    analysis = analyze_request(data)
    report = neural.explain(analysis)
    cards = report["insights"]
    if not cards:
        report["discussion"] = {"mode": "ranked", "model": report["model"], "question": "",
                                "source_title": "", "note": "Сначала добавьте данные для обсуждения."}
        return report
    lead = cards[0]
    # Only controlled category IDs are translated into the prompt. Card titles
    # can contain user text, so they are displayed locally but never forwarded.
    role_labels = {row["id"]: row["label"] for row in engine.catalog()["roles"]}
    topic = TOPICS.get(lead["kind"], "Какая договорённость поможет команде на этом этапе?")
    facts = discussion_facts(analysis, role_labels, topic)
    try:
        model, question = MODEL.question(facts, selected)
        report["discussion"] = {"mode": "generated", "model": model, "question": question,
                                "source_title": lead["title"], "note": "Сформулировано локально по фактам расчёта."}
    except (OSError, RuntimeError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as exc:
        if isinstance(exc, (RuntimeError, TimeoutError, ValueError)):
            note = str(exc)
        else:
            note = "Свободную формулировку получить не удалось."
        report["discussion"] = {"mode": "ranked", "model": report["model"], "question": lead["question"],
                                "source_title": lead["title"], "note": note}
    return report


TOPICS = {
    "stage": "какие роли нужны на текущем этапе",
    "roles": "распределение незакрытых ролей",
    "skills": "как обеспечить необходимый навык",
    "availability": "уточнение доступности на этапе",
    "profiles": "как прояснить опыт совместной работы при неполных профилях",
    "pairs": "согласование порядка обсуждения решений в паре",
    "reserve": "как разделить ответственность при повторяющихся ролях",
    "coverage": "как проверить загрузку при полном покрытии ролей",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "TeamModule/" + VERSION

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, fmt, *args):
        # Requests may contain a dataset in their body. Log only internal failures.
        pass

    def send_bytes(self, status, data, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
                         "connect-src 'self'; frame-ancestors 'self'")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, body):
        self.send_bytes(status, json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                        "application/json")

    def local_request(self):
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host not in hosts or (origin is not None and origin != "http://" + host):
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Допускаются только локальные запросы."})
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        route = urlsplit(self.path).path
        if route == "/api/health":
            self.send_json(200, {"app": APP_ID, "version": VERSION})
        elif route == "/api/models":
            self.send_json(200, MODEL.model_status())
        elif route == "/api/catalog":
            self.send_json(200, engine.catalog())
        elif route in STATIC_FILES:
            filename, mime = STATIC_FILES[route]
            self.send_bytes(200, (ROOT / filename).read_bytes(), mime)
        elif route == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self.send_json(404, {"error": "Страница не найдена."})

    def do_POST(self):
        if not self.local_request():
            return
        route = urlsplit(self.path).path
        if route not in {"/api/assess", "/api/analyze", "/api/explain", "/api/suggest", "/api/projects/match"}:
            self.send_json(404, {"error": "Метод не найден."})
            return
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "Требуется JSON."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_JSON:
                self.send_json(413, {"error": "Запрос пуст или превышает 128 КиБ."})
                return
            data = json.loads(self.rfile.read(size).decode("utf-8"),
                              parse_constant=lambda value: invalid_constant())
            if not isinstance(data, dict):
                raise ValueError("Требуется объект JSON.")
            if route == "/api/assess":
                result = engine.assess(data.get("role_scores", {}), data.get("axis_scores", {}))
            elif route == "/api/suggest":
                result = selection.suggest(data.get("required_roles", []), data.get("required_skills", []),
                                          data.get("members", []), data.get("size"), data.get("fixed_members", []))
            elif route == "/api/projects/match":
                result = selection.match_projects(data.get("person_id"), data.get("members", []), data.get("projects", []))
            elif route == "/api/analyze":
                result = analyze_request(data)
            elif EXPLANATION_SLOTS.acquire(blocking=False):
                try:
                    result = explain_request(data)
                finally:
                    EXPLANATION_SLOTS.release()
            else:
                self.send_json(429, {"error": "Дождитесь окончания текущего разбора."})
                return
        except (ValueError, TypeError, KeyError) as exc:
            self.send_json(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception as exc:
            print("Ошибка обработки запроса:", type(exc).__name__, file=sys.stderr, flush=True)
            self.send_json(500, {"error": "Внутренняя ошибка обработки запроса."})
        else:
            self.send_json(200, result)


def invalid_constant():
    raise ValueError("Число должно быть конечным.")


def main():
    parser = argparse.ArgumentParser(description="Локальный модуль формирования проектных команд")
    parser.add_argument("--port", type=int, default=8743)
    parser.add_argument("--open", action="store_true", help="открыть браузер")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Порт должен быть от 1 до 65535.")
    url = f"http://127.0.0.1:{args.port}"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        # Reuse the same origin on repeated launches so saved profiles are accessible.
        try:
            opener = build_opener(ProxyHandler({}))
            with opener.open(url + "/api/health", timeout=1) as response:
                existing = json.loads(response.read(1024))
            if existing.get("app") == APP_ID and existing.get("version") == VERSION:
                print("Модуль уже открыт:", url)
                if args.open:
                    webbrowser.open(url)
                return
        except (ValueError, OSError):
            pass
        parser.exit(1, "Порт занят. Выберите другой через --port.\n")
    print("Модуль", VERSION, "доступен по адресу", url, flush=True)
    if args.open:
        threading.Timer(.35, webbrowser.open, args=(url,)).start()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        MODEL.close()


if __name__ == "__main__":
    main()
