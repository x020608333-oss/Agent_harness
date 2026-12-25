"""Session 隔离：每个 session 一份独立消息历史 + 独立 todo 状态。

状态按 session_id 分桶存，不放全局变量——两个用户同时用不会串话。
过期清理：超过 ttl_seconds 没活动的 session 在下次访问时清掉，防内存无限涨。
线程安全：Store 用一把锁保护字典的读写；单个 session 内部的并发写
（同一用户同时发两条）不在本最小实现范围内，面试时如实说明。
"""
import threading
import time


class Session:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.messages: list[dict] = []  # [{"role": "user"/"assistant"/"tool", "content": str}]
        self.todos: list[dict] = []
        self.last_active = time.monotonic()

    def touch(self):
        self.last_active = time.monotonic()


class SessionStore:
    def __init__(self, ttl_seconds: float = 3600, max_sessions: int = 1000):
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self.ttl_seconds = ttl_seconds
        # session 总数封顶：只靠 TTL 的话，短时间建大量 session 仍能吃光内存
        self.max_sessions = max_sessions

    def _purge_expired(self, now: float):
        expired = [
            sid for sid, s in self._sessions.items()
            if now - s.last_active > self.ttl_seconds
        ]
        for sid in expired:
            del self._sessions[sid]

    def get_or_create(self, session_id: str) -> Session:
        # 注意：session_id 在这里只是分桶键，不是身份凭证。CLI 单机用没问题；
        # 若做成多用户服务，必须先做登录鉴权、把 session 绑到用户，
        # 否则猜到别人的 session_id 就能读到他的历史（越权）。
        if not isinstance(session_id, str) or not session_id or len(session_id) > 128:
            raise ValueError("session_id 不合法")
        now = time.monotonic()
        with self._lock:
            self._purge_expired(now)
            if session_id not in self._sessions:
                if len(self._sessions) >= self.max_sessions:
                    raise ValueError("session 数量已达上限")
                self._sessions[session_id] = Session(session_id)
            session = self._sessions[session_id]
            session.touch()
            return session
