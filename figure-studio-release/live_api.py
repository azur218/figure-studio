"""Cancellable HTTP transport used inside the Qt worker's own event loop."""
import json
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from PySide6.QtCore import QByteArray, QEventLoop, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from activity import Cancelled, checkpoint, current


def exchange(manager, url, key, payload=None, consume=None, settling=False, timeout=65000):
    req = QNetworkRequest(QUrl(url))
    req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                     QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
    if key:
        req.setRawHeader(b"Authorization", ("Bearer " + key).encode())
    if payload is None:
        reply = manager.get(req)
    else:
        req.setRawHeader(b"Content-Type", b"application/json")
        reply = manager.post(req, QByteArray(json.dumps(payload, ensure_ascii=False).encode()))
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    timer = QTimer()
    activity = current()
    chunks, errors = [], []
    size = 0

    def read():
        nonlocal size
        if not reply.isOpen() or errors:
            return
        data = bytes(reply.readAll())
        if not data:
            return
        deadline.start(timeout)
        size += len(data)
        try:
            if size > 2_000_000:
                raise ValueError("模型响应超过大小限制。")
            if consume:
                activity.update(received=size, network="正在接收模型回复")
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if status == 200:
                    consume(data, bytes(reply.rawHeader("Content-Type")).lower())
            else:
                chunks.append(data)
        except Exception as exc:
            errors.append(exc)
            reply.abort()

    def tick():
        if activity.cancel.is_set() and not settling:
            reply.abort()

    timer.timeout.connect(tick)
    deadline.timeout.connect(reply.abort)
    reply.readyRead.connect(read)
    reply.finished.connect(loop.quit)
    timer.start(80)
    deadline.start(timeout)
    if not reply.isFinished():
        loop.exec()
    timer.stop()
    expired = not deadline.isActive()
    deadline.stop()
    try:
        read()
        if not settling:
            checkpoint()
        if expired:
            raise ValueError("接口响应超时。")
        if errors:
            raise errors[0]
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status != 200 or reply.error() != reply.NetworkError.NoError:
            raise ValueError(f"API 请求失败（HTTP {status or '无响应'}）：{reply.errorString()}")
        return b"".join(chunks)
    finally:
        reply.deleteLater()


def balance(manager, key, settling=False):
    # Query only the verified official origin. Failure to reconcile must not retry a paid POST.
    try:
        raw = exchange(manager, "https://api.deepseek.com/user/balance", key,
                       settling=settling, timeout=4500)
        rows = json.loads(raw)["balance_infos"]
        return {r["currency"]: Decimal(r["total_balance"]) for r in rows}
    except (ValueError, KeyError, TypeError, InvalidOperation):
        return {}


class ChatStream:
    def __init__(self, activity):
        self.activity = activity
        self.buffer = bytearray()
        self.parts = []
        self.streaming = False
        self.finished = False

    def record(self, obj):
        usage = obj.get("usage") or {}
        if type(usage.get("total_tokens")) is int:
            self.activity.receipt(**{k:usage[k] for k in ("total_tokens","prompt_tokens","completion_tokens")
                                     if type(usage.get(k)) is int})

    def line(self, line):
        if not line.startswith(b"data:"):
            return
        value = line[5:].strip()
        if value == b"[DONE]":
            self.finished = True
            return
        obj = json.loads(value)
        if "error" in obj:
            raise ValueError("模型在输出过程中报告错误。")
        self.record(obj)
        for item in obj.get("choices", []):
            self.parts.append(item.get("delta", {}).get("content") or "")
            if item.get("finish_reason") == "length":
                raise ValueError("模型输出达到长度上限，请缩小选表范围。")

    def feed(self, data, content_type):
        self.buffer.extend(data)
        self.streaming = b"text/event-stream" in content_type
        if self.streaming:
            lines = self.buffer.split(b"\n")
            self.buffer = lines.pop()
            for line in lines:
                self.line(line.rstrip())

    def result(self):
        if self.streaming:
            self.line(self.buffer.rstrip())
            if not self.finished:
                raise ValueError("模型回复中途断开，请重新尝试。")
            return "".join(self.parts)
        obj = json.loads(self.buffer)
        self.record(obj)
        return obj["choices"][0]["message"]["content"]


def chat_request(base, key, body):
    state = current()
    manager = QNetworkAccessManager()
    origin = urlsplit(base)
    official = (origin.scheme, origin.hostname, origin.port or 443) == ("https", "api.deepseek.com", 443)
    before = {}
    checkpoint()
    if official:
        state.update(network="正在核对请求前余额")
        before = balance(manager, key)
    checkpoint()
    state.new_request(body["model"])
    state.update(network="请求已发送，等待模型回复")
    stream = ChatStream(state)
    if official:
        body = {**body, "stream": True, "stream_options": {"include_usage": True}}
    try:
        exchange(manager, base.rstrip("/") + "/chat/completions", key, body, consume=stream.feed)
        result = stream.result()
        state.receipt(status="已完成")
        return result
    except Cancelled:
        state.receipt(status="已中止")
        raise
    except Exception:
        state.receipt(status="请求未完成")
        raise
    finally:
        if before:
            state.update(network="正在核对账户扣款")
            after = balance(manager, key, settling=True)
            state.receipt(delta={k: v-after[k] for k, v in before.items() if k in after})
        state.update(network="")
