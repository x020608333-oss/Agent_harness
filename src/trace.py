"""Trace 留痕：每一步记一条结构化记录，出问题时能回放模型每一步决策。"""
import time


class Trace:
    def __init__(self):
        self.records: list[dict] = []

    def log(self, step: int, event: str, detail: str):
        self.records.append(
            {"step": step, "event": event, "detail": detail, "ts": time.time()}
        )

    def render(self) -> str:
        return "\n".join(
            f"[step {r['step']}] {r['event']}: {r['detail']}" for r in self.records
        )
