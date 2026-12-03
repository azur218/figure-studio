"""Worker-local progress and provider receipts. Only immutable snapshots reach the UI."""
from contextlib import contextmanager
from decimal import Decimal
from threading import Event, Lock, local
from time import monotonic

_worker = local()


class Cancelled(Exception):
    def __init__(self):
        super().__init__("操作已中止。")


class Activity:
    def __init__(self, title):
        self.cancel = Event()
        self.lock = Lock()
        self.started = monotonic()
        self.state = dict(stage=title, detail="", done=0, total=0, sub=None, network="",
                          updated=self.started, received=0)
        self.receipts = []

    def update(self, **values):
        with self.lock:
            self.state.update(values, updated=monotonic())

    def snapshot(self):
        with self.lock:
            return self.state.copy(), [row.copy() for row in self.receipts]

    def new_request(self, model):
        with self.lock:
            self.receipts.append(dict(model=model,stage=self.state["stage"],status="等待回执"))
        self.update(received=0)

    def receipt(self, **values):
        with self.lock:
            self.receipts[-1].update(values)


@contextmanager
def tracking(activity):
    old = current()
    _worker.activity = activity
    try:
        yield
    finally:
        _worker.activity = old


def current():
    return getattr(_worker, "activity", None)


def checkpoint():
    if current() and current().cancel.is_set():
        raise Cancelled()


def progress(stage, done=0, total=0, detail="", sub=None):
    checkpoint()
    if current():
        current().update(stage=stage, done=done, total=total, detail=str(detail), sub=sub, network="")


def meter(rows):
    if not rows:
        return "尚无 API 请求"
    tokens = [r for r in rows if "total_tokens" in r]
    quantities = {}
    for row in rows:
        for currency, amount in row.get("delta", {}).items():
            quantities[currency] = quantities.get(currency, Decimal(0)) + amount
    amount = " / ".join(f"{v:f} {k}" for k, v in quantities.items()) or "待核对"
    total = sum(r["total_tokens"] for r in tokens)
    confirmed = f"{total:,} tokens" if tokens else "用量未回报"
    reconciled = sum(bool(r.get("delta")) for r in rows)
    return (f"{confirmed}（{len(tokens)}/{len(rows)} 笔回报）  ·  "
            f"账户净扣 {amount}（{reconciled}/{len(rows)} 笔已核对）")


def receipt_details(rows):
    lines = ["账户净扣来自每次请求前后的官方余额之差，包含同一账户在这段时间的其他收支。"
             "余额精度和入账延迟可能使小额消费暂时显示为 0.00。中止前已处理的内容仍可能计费。"]
    for index, row in enumerate(rows, 1):
        amount = " / ".join(f"{v:f} {k}" for k, v in row.get("delta", {}).items()) or "未取得余额差"
        inp, out = row.get("prompt_tokens","—"), row.get("completion_tokens","—")
        total = row.get("total_tokens","未回报")
        lines.append(f"{index}. {row['stage']} · {row['model']} · {row['status']}\n"
                     f"输入 {inp} / 输出 {out} / 合计 {total} tokens\n账户净扣：{amount}")
    return "\n\n".join(lines)
