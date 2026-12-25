"""核心循环：用户输入 → 问模型 → 文本就返回 / 工具调用就执行并喂回再问。

面试逐行问的就是这个文件。四个要点：
1. max_steps 熔断，防模型无限调工具死循环
2. 工具异常在 Harness 层捕获，错误信息作为工具结果喂回模型，不崩
3. 上下文超阈值时压缩：旧消息摘要化、近消息保留原文
4. 每一步写 trace
"""
from llm import MockLLM
from session import SessionStore
from tools import default_registry
from trace import Trace


class Agent:
    def __init__(self, llm=None, registry=None, max_steps=5, compress_threshold=10):
        self.llm = llm or MockLLM()
        self.registry = registry or default_registry()
        self.store = SessionStore()
        self.max_steps = max_steps
        self.compress_threshold = compress_threshold

    def _compress(self, session):
        """消息超过阈值时，把最早的一半压成一条摘要。

        为什么不直接截断：截断会丢任务目标和已做事项；
        摘要保留用户指令和工具结果要点，近几轮保留原文。
        Mock 阶段用规则摘要，接真模型后可换成模型生成摘要。
        """
        if len(session.messages) <= self.compress_threshold:
            return
        keep_recent = 4
        old = session.messages[:-keep_recent]
        recent = session.messages[-keep_recent:]
        points = []
        for m in old:
            if m["role"] in ("user", "tool"):
                points.append(m["content"])
            elif m["role"] == "system" and m["content"].startswith("（历史摘要）"):
                # 二次压缩必须把旧摘要并入新摘要，否则早期信息静默丢失
                points.append(m["content"].removeprefix("（历史摘要）"))
        summary = "（历史摘要）" + "；".join(points)
        # 摘要本身也要封顶：不封顶的话每压一次摘要更长，压缩就失去意义，
        # 还会把上下文撑爆。超长时保留尾部（最近的要点更重要）
        max_summary_len = 2000
        if len(summary) > max_summary_len:
            summary = "（历史摘要）…" + summary[-max_summary_len:]
        session.messages = [{"role": "system", "content": summary}] + recent

    def run(self, session_id: str, user_input: str) -> tuple[str, Trace]:
        if not isinstance(user_input, str) or len(user_input) > 10000:
            raise ValueError("输入过长（上限 10000 字）")
        session = self.store.get_or_create(session_id)
        trace = Trace()
        session.messages.append({"role": "user", "content": user_input})
        self._compress(session)

        for step in range(1, self.max_steps + 1):
            result = self.llm.chat(session.messages, tools=self.registry.descriptions())
            trace.log(step, "llm", f"kind={result.kind}")

            if result.kind == "text":
                session.messages.append(
                    {"role": "assistant", "content": result.text}
                )
                return result.text, trace
            if result.kind != "tool_call":
                # 模型输出不可信：未知 kind 不当 tool_call 执行，直接停
                trace.log(step, "stop", f"未知结果类型 kind={result.kind}")
                return "模型返回了无法识别的结果，已停止执行。", trace

            # tool_call：执行工具，成功或失败都把结果喂回模型
            trace.log(step, "tool_call", f"{result.tool_name} {result.arguments}")
            try:
                output = self.registry.run(session, result.tool_name, result.arguments)
            except Exception as exc:  # 失败回喂：不崩，让模型决定下一步
                # 错误信息截断：异常文本可能带超长输入回显，别撑爆上下文
                output = f"工具执行失败：{str(exc)[:200]}"
                trace.log(step, "tool_error", output)
            else:
                trace.log(step, "tool_result", output)
            session.messages.append({"role": "tool", "content": output})
            self._compress(session)

        trace.log(self.max_steps, "stop", "达到 max_steps 熔断")
        return "已达到最大步数，停止执行。", trace
