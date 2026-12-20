"""A local fake Telegram Bot API server for true end-to-end handler tests.

Real ``python-telegram-bot`` Bot/Update objects talk HTTP to this server. Every
call (including uploaded file bytes) is captured for assertions.
"""

from __future__ import annotations

import json
import threading
import time
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlparse

from telegram import Bot, Update
from telegram.request import HTTPXRequest

BOT_TOKEN = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"
BOT_ID = 999000
BOT_USERNAME = "cleanroom_test_bot"
ADMIN_ID = 9001


def bot_user() -> dict[str, Any]:
    return {
        "id": BOT_ID,
        "is_bot": True,
        "first_name": "Cleanroom",
        "username": BOT_USERNAME,
        "can_join_groups": False,
        "can_read_all_group_messages": False,
        "supports_inline_queries": False,
    }


def make_user(
    user_id: int = 1001,
    first_name: str = "Rahul",
    username: str = "rahul",
    language_code: str = "en",
) -> dict[str, Any]:
    return {
        "id": user_id,
        "is_bot": False,
        "first_name": first_name,
        "username": username,
        "language_code": language_code,
    }


class FakeTelegramServer:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.files: dict[str, bytes] = {}
        self._message_id = 1000
        self._lock = threading.Lock()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port = 0

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> "FakeTelegramServer":
        server = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:  # silence test output
                return

            def _send_json(self, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path.startswith("/file/bot"):
                    file_id = parsed.path.rsplit("/", 1)[-1]
                    data = server.files.get(file_id)
                    if data is None:
                        self._send_json({"ok": False, "error_code": 404, "description": "file not found"})
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._send_json({"ok": False, "error_code": 404, "description": "unknown path"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                method = parsed.path.rstrip("/").rsplit("/", 1)[-1]
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length else b""
                params, files = server._parse(self.headers.get("Content-Type", ""), body)
                with server._lock:
                    server.calls.append({"method": method, "params": params, "files": files})
                result = server._handle(method, params, files)
                if result is None:
                    self._send_json({"ok": False, "error_code": 400, "description": f"unsupported {method}"})
                else:
                    self._send_json({"ok": True, "result": result})

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/bot"

    @property
    def base_file_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/file/bot"

    # -- request parsing ----------------------------------------------------
    @staticmethod
    def _parse(content_type: str, body: bytes) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        if "application/json" in content_type:
            try:
                data = json.loads(body or b"{}")
            except json.JSONDecodeError:
                return {}, {}
            return (data if isinstance(data, dict) else {}), {}
        if "multipart/form-data" in content_type:
            raw = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body
            message = BytesParser(policy=email_policy).parsebytes(raw)
            params: dict[str, Any] = {}
            files: dict[str, dict[str, Any]] = {}
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if not name:
                    continue
                filename = part.get_filename()
                payload = part.get_payload(decode=True) or b""
                if filename is not None:
                    files[name] = {
                        "filename": filename,
                        "content": payload,
                        "content_type": part.get_content_type(),
                    }
                else:
                    params[name] = payload.decode("utf-8", "replace")
            return params, files
        if "application/x-www-form-urlencoded" in content_type:
            parsed = parse_qs(body.decode("utf-8"))
            return {key: values[0] if len(values) == 1 else values for key, values in parsed.items()}, {}
        return {}, {}

    # -- Bot API methods ----------------------------------------------------
    def _next_message_id(self) -> int:
        with self._lock:
            self._message_id += 1
            return self._message_id

    def _make_message(
        self,
        chat_id: int,
        *,
        text: str | None = None,
        caption: str | None = None,
        photo: list[dict] | None = None,
        document: dict | None = None,
        message_id: int | None = None,
    ) -> dict[str, Any]:
        message: dict[str, Any] = {
            "message_id": message_id if message_id else self._next_message_id(),
            "date": int(time.time()),
            "chat": {"id": int(chat_id), "type": "private"},
            "from": bot_user(),
        }
        if text is not None:
            message["text"] = text
        if caption is not None:
            message["caption"] = caption
        if photo:
            message["photo"] = photo
        if document:
            message["document"] = document
        return message

    def _handle(self, method: str, params: dict[str, Any], files: dict[str, dict[str, Any]]) -> Any:
        if method == "getMe":
            return bot_user()
        if method == "getFile":
            file_id = str(params.get("file_id"))
            data = self.files.get(file_id, b"")
            return {
                "file_id": file_id,
                "file_unique_id": "u_" + file_id,
                "file_size": len(data),
                "file_path": f"files/{file_id}",
            }
        if method == "sendMessage":
            return self._make_message(int(params.get("chat_id", 0)), text=str(params.get("text", "")))
        if method == "sendPhoto":
            upload = files.get("photo") or {}
            content = upload.get("content", b"")
            photo = [
                {
                    "file_id": f"bot_photo_{self._next_message_id()}",
                    "file_unique_id": "up",
                    "width": 1280,
                    "height": 860,
                    "file_size": len(content),
                }
            ]
            return self._make_message(
                int(params.get("chat_id", 0)),
                caption=params.get("caption"),
                photo=photo,
            )
        if method == "sendDocument":
            upload = files.get("document") or {}
            content = upload.get("content", b"")
            document = {
                "file_id": f"bot_doc_{self._next_message_id()}",
                "file_unique_id": "ud",
                "file_name": upload.get("filename", "file.bin"),
                "mime_type": upload.get("content_type", "application/octet-stream"),
                "file_size": len(content),
            }
            return self._make_message(
                int(params.get("chat_id", 0)),
                caption=params.get("caption"),
                document=document,
            )
        if method == "editMessageText":
            return self._make_message(
                int(params.get("chat_id") or 0),
                text=str(params.get("text", "")),
                message_id=int(params.get("message_id") or 0),
            )
        if method == "getUpdates":
            return []
        if method in ("answerCallbackQuery", "sendChatAction", "deleteMessage", "setMyCommands"):
            return True
        return None

    # -- test helpers -------------------------------------------------------
    def add_file(self, file_id: str, data: bytes) -> None:
        self.files[file_id] = data

    def calls_of(self, method: str) -> list[dict[str, Any]]:
        return [call for call in self.calls if call["method"] == method]

    def last_call(self, method: str | None = None) -> dict[str, Any] | None:
        if method is None:
            return self.calls[-1] if self.calls else None
        matching = self.calls_of(method)
        return matching[-1] if matching else None

    def clear(self) -> None:
        self.calls.clear()


class UpdateFactory:
    """Build Bot API update payloads as raw dicts (fed through Update.de_json)."""

    def __init__(self, server: FakeTelegramServer) -> None:
        self.server = server
        self._update_id = 1
        self._message_id = 1
        self._callback_id = 1

    def _next_update(self) -> int:
        value = self._update_id
        self._update_id += 1
        return value

    def _base_message(
        self,
        user: dict[str, Any],
        chat_id: int | None = None,
        reply_to: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._message_id += 1
        message: dict[str, Any] = {
            "message_id": self._message_id,
            "date": int(time.time()),
            "chat": {"id": int(chat_id or user["id"]), "type": "private"},
            "from": user,
        }
        if reply_to is not None:
            message["reply_to_message"] = reply_to
        return message

    @staticmethod
    def _entities(text: str | None, key: str = "entities") -> dict[str, Any]:
        if text and text.startswith("/"):
            first = text.split()[0]
            return {key: [{"type": "bot_command", "offset": 0, "length": len(first)}]}
        return {}

    def message(
        self,
        text: str,
        user: dict[str, Any] | None = None,
        chat_id: int | None = None,
        reply_to: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        user = user or make_user()
        message = self._base_message(user, chat_id, reply_to)
        message["text"] = text
        message.update(self._entities(text))
        return {"update_id": self._next_update(), "message": message}

    def document(
        self,
        file_id: str,
        data: bytes,
        *,
        file_name: str = "photo.jpg",
        mime_type: str = "image/jpeg",
        user: dict[str, Any] | None = None,
        caption: str | None = None,
        media_group_id: str | None = None,
        chat_id: int | None = None,
        reply_to: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.server.add_file(file_id, data)
        user = user or make_user()
        message = self._base_message(user, chat_id, reply_to)
        message["document"] = {
            "file_id": file_id,
            "file_unique_id": "u_" + file_id,
            "file_name": file_name,
            "mime_type": mime_type,
            "file_size": len(data),
        }
        if caption is not None:
            message["caption"] = caption
            message.update(self._entities(caption, key="caption_entities"))
        if media_group_id:
            message["media_group_id"] = media_group_id
        return {"update_id": self._next_update(), "message": message}

    def photo(
        self,
        file_id: str,
        data: bytes,
        *,
        user: dict[str, Any] | None = None,
        caption: str | None = None,
        media_group_id: str | None = None,
        chat_id: int | None = None,
    ) -> dict[str, Any]:
        self.server.add_file(file_id, data)
        user = user or make_user()
        message = self._base_message(user, chat_id)
        message["photo"] = [
            {
                "file_id": file_id,
                "file_unique_id": "u_" + file_id,
                "width": 64,
                "height": 48,
                "file_size": len(data),
            }
        ]
        if caption is not None:
            message["caption"] = caption
        if media_group_id:
            message["media_group_id"] = media_group_id
        return {"update_id": self._next_update(), "message": message}

    def callback(
        self,
        data: str,
        *,
        user: dict[str, Any] | None = None,
        text: str = "menu",
    ) -> dict[str, Any]:
        user = user or make_user()
        message = {
            "message_id": 5000 + self._callback_id,
            "date": int(time.time()),
            "chat": {"id": user["id"], "type": "private"},
            "from": bot_user(),
            "text": text,
        }
        callback_id = self._callback_id
        self._callback_id += 1
        query = {
            "id": f"cbq{callback_id}",
            "from": user,
            "chat_instance": "ci",
            "data": data,
            "message": message,
        }
        return {"update_id": self._next_update(), "callback_query": query}


class Harness:
    """Wires a real Bot + fake server + real services for handler tests."""

    def __init__(self, server: FakeTelegramServer, settings, db, services, bot: Bot) -> None:
        self.server = server
        self.settings = settings
        self.db = db
        self.services = services
        self.bot = bot
        self.factory = UpdateFactory(server)

    def update(self, payload: dict[str, Any]) -> Update:
        update = Update.de_json(payload, self.bot)
        assert update is not None
        return update

    def context(self, *, args: list[str] | None = None, user_data: dict | None = None, error: Exception | None = None):
        return SimpleNamespace(
            bot=self.bot,
            bot_data={"services": self.services, "config": self.settings},
            user_data={} if user_data is None else user_data,
            chat_data={},
            args=list(args or []),
            error=error,
            application=None,
        )


def make_bot(server: FakeTelegramServer) -> Bot:
    request = HTTPXRequest(
        connect_timeout=5.0,
        read_timeout=10.0,
        write_timeout=10.0,
        media_write_timeout=10.0,
        pool_timeout=2.0,
    )
    return Bot(
        token=BOT_TOKEN,
        base_url=server.base_url,
        base_file_url=server.base_file_url,
        request=request,
    )
