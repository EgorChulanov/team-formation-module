"""Compose a discussion question using local Ollama or a compatible GGUF runner."""

import atexit
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


SYSTEM_PROMPT = (
    "Сформулируй один короткий практический вопрос для планёрки проектной команды. "
    "Выбери строго указанную тему. Если тема касается непокрытой роли, "
    "назови одну из перечисленных незакрытых ролей и спроси, кто возьмёт эту работу. "
    "Если речь о доступности участников, спроси об их рабочем времени или сроках. "
    "Если речь о навыке, спроси о подтверждении опыта или помощи в команде. "
    "Для пар спроси о рабочей договорённости, избегай предсказаний. "
    "Ответ должен состоять только из одного естественного вопросительного предложения "
    "по-русски, без цифр, имён людей, выдуманных обстоятельств и вводных фраз."
)


class NoRedirect(HTTPRedirectHandler):
    """Local inference requests must stay on the validated loopback endpoint."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaUnavailable(RuntimeError):
    """The configured local service or model is unavailable."""


def ollama_url():
    value = os.environ.get("TEAM_MODULE_OLLAMA_URL", "http://127.0.0.1:11434")
    parts = urlsplit(value)
    if (parts.scheme != "http" or parts.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parts.username is not None or parts.password is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment):
        raise RuntimeError("Для Ollama укажите локальный HTTP-адрес в TEAM_MODULE_OLLAMA_URL.")
    port = parts.port or 11434
    host = "[::1]" if parts.hostname == "::1" else "127.0.0.1"
    return f"http://{host}:{port}"


def ollama_json(opener, url, route, body=None, timeout=3):
    encoded = None if body is None else json.dumps(body).encode("utf-8")
    req = Request(url + route, data=encoded, headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as response:
            result = json.loads(response.read(4 * 1024 * 1024))
            if not isinstance(result, dict):
                raise ValueError("Expected a JSON object.")
            return result
    except HTTPError as exc:
        exc.close()
        raise OllamaUnavailable(f"Ollama вернула HTTP {exc.code}. Проверьте модель и версию Ollama.") from exc
    except TimeoutError as exc:
        raise OllamaUnavailable("Ollama не успела ответить. Повторите запрос или выберите меньшую модель.") from exc
    except ValueError as exc:
        raise OllamaUnavailable("Ollama вернула некорректный ответ.") from exc
    except OSError as exc:
        raise OllamaUnavailable("Ollama недоступна на локальном адресе. Запустите ollama serve.") from exc


def checked_question(answer):
    text = answer.strip(' \r\n«»"') if isinstance(answer, str) else ""
    if not (10 <= len(text) <= 300 and text.endswith("?") and text.count("?") == 1
            and re.search("[А-Яа-яЁё]", text) and not re.search(r"[0-9<>\n]", text)):
        raise ValueError("Модель вернула ответ неподходящего формата.")
    return text


def canonical_tag(name):
    return name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"


def installed_models(opener, url, requested=None):
    """Only offer models whose local weights and text generation Ollama confirms."""
    listing = ollama_json(opener, url, "/api/tags")
    models = {}
    unreadable = 0
    entries = listing.get("models")
    if not isinstance(entries, list):
        raise OllamaUnavailable("Ollama не вернула список установленных моделей.")
    for item in entries:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or item.get("remote_model") or item.get("remote_host"):
            continue
        if requested and canonical_tag(name) != canonical_tag(requested):
            continue
        try:
            details = ollama_json(opener, url, "/api/show", {"model": name}, timeout=8)
        except OllamaUnavailable:
            if requested:
                raise
            unreadable += 1
            continue
        if (details.get("model_info") and not details.get("remote_model")
                and not details.get("remote_host") and "completion" in details.get("capabilities", [])):
            models[name] = details
    return models, unreadable


def preferred_model(models, selection=None):
    preferred = canonical_tag(selection or "qwen3.5:4b")
    for name in models:
        if canonical_tag(name) == preferred:
            return name
    return "" if selection else min(models, default="")


def ollama_question(opener, url, facts, requested=None):
    selection = requested or os.environ.get("TEAM_MODULE_OLLAMA_MODEL", "").strip()
    models, _ = installed_models(opener, url, selection)
    if not models:
        if selection:
            raise OllamaUnavailable(f"Модель {selection} недоступна для локальной генерации. Обновите список моделей.")
        raise OllamaUnavailable("В Ollama нет установленной локальной текстовой модели. Загрузите модель через ollama pull.")
    actual = preferred_model(models, selection)
    details = models[actual]
    body = {"model": actual, "stream": False, "keep_alive": "2m",
            "options": {"num_ctx": 2048, "num_predict": 128, "temperature": 0.25},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]}
    levels = details.get("thinking", {}).get("values", [])
    if "thinking" in details.get("capabilities", []):
        if not levels or False in levels:
            body["think"] = False
        else:
            body["think"] = levels[0]
            body["options"]["num_predict"] = 768
    reply = ollama_json(opener, url, "/api/chat", body, timeout=120)
    if (reply.get("remote_model") or reply.get("remote_host") or not reply.get("done")
            or canonical_tag(str(reply.get("model", ""))) != canonical_tag(actual)):
        raise RuntimeError("Ollama не подтвердила завершённый локальный ответ.")
    return f"Ollama / {actual}", checked_question(reply.get("message", {}).get("content"))


def discover_runtime():
    """Resolve a user-selected GGUF with its runner, or a matching local Bonsai installation."""
    configured = os.environ.get("TEAM_MODULE_GGUF")
    runner = os.environ.get("TEAM_MODULE_LLAMA_SERVER")
    if configured:
        path = Path(configured).expanduser()
        executable = shutil.which(str(Path(runner).expanduser()) if runner else "llama-server")
        if executable and path.is_file():
            return executable, path, "Локальная модель GGUF"
        return None, None, ""
    library = Path.home() / ".local/share/mac-local-ai"
    model = library / "models/bonsai/Ternary-Bonsai-2-27B-PQ2_0.gguf"
    if model.is_file():
        # The model uses Prism's ternary tensor format and needs its own matching runner.
        releases = sorted((library / "runtime/bonsai").glob("llama-prism-*/llama-server"), reverse=True)
        for executable in releases:
            if executable.is_file() and os.access(executable, os.X_OK):
                return str(executable), model, "Ternary Bonsai 2 27B"
    return None, None, ""


class LocalDiscussion:
    """Run one localhost-only, authenticated inference worker while it is needed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.ollama_process = None
        self.private_ollama_url = ""
        self.timer = None
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        atexit.register(self.close)

    def stop_worker(self):
        for process in (self.process, self.ollama_process):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        self.process = None
        self.ollama_process = None

    def ollama_endpoint(self):
        url = ollama_url()
        # An explicitly configured endpoint belongs to the caller.
        if os.environ.get("TEAM_MODULE_OLLAMA_URL"):
            return url
        if self.ollama_process and self.ollama_process.poll() is None:
            return self.private_ollama_url
        try:
            ollama_json(self.opener, url, "/api/version", timeout=1)
            return url
        except OllamaUnavailable:
            pass
        executable = shutil.which("ollama")
        if not executable:
            for candidate in (Path.home() / ".local/bin/ollama",
                              Path("/Applications/Ollama.app/Contents/Resources/ollama")):
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    executable = str(candidate)
                    break
        if not executable:
            raise OllamaUnavailable("Чтобы использовать Ollama, установите Ollama и загрузите выбранную модель.")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        host = f"127.0.0.1:{port}"
        self.private_ollama_url = "http://" + host
        env = dict(os.environ, OLLAMA_HOST=host, OLLAMA_NO_CLOUD="1", OLLAMA_NOPRUNE="1")
        self.ollama_process = subprocess.Popen(
            [executable, "serve"], env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and self.ollama_process.poll() is None:
            try:
                ollama_json(self.opener, self.private_ollama_url, "/api/tags", timeout=1)
                return self.private_ollama_url
            except OllamaUnavailable:
                time.sleep(0.3)
        raise OllamaUnavailable("Локальный процесс Ollama не успел запуститься.")

    def close(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.stop_worker()

    def request(self, route, body=None, timeout=3):
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = Request(self.base_url + route, data=data, headers={
            "Content-Type": "application/json", "Authorization": "Bearer " + self.token,
        })
        with self.opener.open(req, timeout=timeout) as response:
            return json.loads(response.read(65536))

    def start(self, executable, path):
        if self.process and self.process.poll() is None:
            return
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.token = secrets.token_urlsafe(24)
        self.process = subprocess.Popen([
            executable, "--model", str(path), "--host", "127.0.0.1", "--port", str(port),
            "--api-key", self.token, "--alias", "team-discussion", "--offline",
            "--no-webui", "--reasoning", "off", "--ctx-size", "2048", "--parallel", "1",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 70
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("Не удалось запустить llama-server.")
            try:
                if self.request("/health", timeout=1).get("status") == "ok":
                    return
            except (OSError, URLError, ValueError):
                pass
            time.sleep(0.25)
        raise TimeoutError("Модель не успела загрузиться.")

    def schedule_cleanup(self):
        if self.timer:
            self.timer.cancel()
        timer = threading.Timer(150, self.expire)
        timer.daemon = True
        self.timer = timer
        timer.start()

    def expire(self):
        with self.lock:
            if self.timer is threading.current_thread():
                self.stop_worker()

    def model_status(self):
        mode = os.environ.get("TEAM_MODULE_LLM", "auto").strip().lower() or "auto"
        status = {"available": False, "models": [], "default_model": "", "note": ""}
        if mode not in {"auto", "ollama"}:
            status["note"] = "Выбор Ollama отключён в настройках запуска (TEAM_MODULE_LLM)."
            return status
        with self.lock:
            try:
                models, unreadable = installed_models(self.opener, self.ollama_endpoint())
                status["available"] = True
                status["models"] = sorted(models)
                configured = os.environ.get("TEAM_MODULE_OLLAMA_MODEL", "").strip()
                status["default_model"] = preferred_model(models, configured)
                if mode == "auto" and os.environ.get("TEAM_MODULE_GGUF"):
                    status["default_model"] = ""
                if unreadable:
                    status["note"] = "Ollama не вернула сведения о некоторых моделях. Обновите список."
                elif not models:
                    status["note"] = "Нет локальных текстовых моделей. Загрузите модель командой ollama pull."
                elif configured and not preferred_model(models, configured):
                    status["note"] = "Заданная при запуске модель отсутствует. Выберите установленную вручную."
            except (OSError, RuntimeError, ValueError) as exc:
                status["note"] = str(exc)
            finally:
                self.schedule_cleanup()
        return status

    def question(self, facts, requested=None):
        mode = os.environ.get("TEAM_MODULE_LLM", "auto").strip().lower() or "auto"
        if mode == "off":
            raise RuntimeError("Генерация вопросов отключена в настройках запуска.")
        if mode not in {"auto", "ollama", "gguf"}:
            raise RuntimeError("Выберите auto, ollama, gguf или off в TEAM_MODULE_LLM.")
        if requested and mode == "gguf":
            raise RuntimeError("В настройках запуска выбран GGUF. Разрешите Ollama в TEAM_MODULE_LLM.")
        if not self.lock.acquire(timeout=90):
            raise RuntimeError("Языковая модель сейчас занята.")
        try:
            if self.timer:
                self.timer.cancel()
            fallback_note = ""
            if requested or mode == "ollama" or (mode == "auto" and not os.environ.get("TEAM_MODULE_GGUF")):
                try:
                    return ollama_question(self.opener, self.ollama_endpoint(), facts, requested)
                except OllamaUnavailable as exc:
                    if requested or mode == "ollama":
                        raise
                    fallback_note = str(exc)
            executable, path, label = discover_runtime()
            if not path or not executable:
                raise RuntimeError(fallback_note or "Для генерации нужен локальный Ollama или движок GGUF.")
            self.start(executable, path)
            result = self.request("/v1/chat/completions", {
                "model": "team-discussion", "temperature": 0.35, "max_tokens": 120,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}],
            }, timeout=75)
            return label, checked_question(result["choices"][0]["message"]["content"])
        finally:
            self.schedule_cleanup()
            self.lock.release()


def discussion_facts(analysis, role_labels, topic):
    """Do not pass names, free-form skills, profile identifiers or questionnaire responses."""
    coverage = analysis["coverage"]
    return {
        "тема": topic, "требуется_ролей": coverage["total"],
        "покрыто_ролей": coverage["covered"],
        "незакрытые_роли": [role_labels[key] for key in analysis["missing_roles"]],
        "пар_в_составе": len(analysis["pairs"]),
        "пар_с_известными_типами": sum(bool(pair["relation"]) for pair in analysis["pairs"]),
        "навыков_без_подтверждения": len(analysis["skills"]["missing"]),
        "недоступных_участников": len(analysis["availability"]["unavailable"]),
        "доступность_не_уточнена": len(analysis["availability"]["unknown"]),
    }
