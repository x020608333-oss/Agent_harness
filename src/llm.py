"""模型层：Mock LLM（确定性、零 Key）+ 真实模型接口占位。

契约：模型每次被问，只返回两种结果之一——
  kind="text"      直接回复，text 有值
  kind="tool_call" 要求调工具，tool_name + arguments 有值
Harness 只依赖这个契约，换真模型时循环代码不用改。
"""
from dataclasses import dataclass
import re


@dataclass
class LLMResult:
    kind: str  # "text" 或 "tool_call"
    text: str | None = None
    tool_name: str | None = None
    arguments: dict | None = None


class MockLLM:
    """假模型：规则写死，行为完全可预测，方便调通循环和写测试。"""

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResult:
        # tools 是工具清单（name+description）；Mock 靠关键词规则不用它，
        # 接真模型时把这份清单传给模型的 function calling 参数。
        last = messages[-1]["content"] if messages else ""
        # 工具结果喂回后：把结果转述给用户，结束这一轮
        if messages and messages[-1]["role"] == "tool":
            return LLMResult(kind="text", text=f"已完成：{last}")
        if "看待办" in last or "列待办" in last or "待办列表" in last or "todo list" in last.lower():
            return LLMResult(kind="tool_call", tool_name="todo", arguments={"action": "list"})
        done_match = re.search(r"(?:完成待办|todo done)\s*(\d+)", last, re.IGNORECASE)
        if done_match:
            return LLMResult(
                kind="tool_call",
                tool_name="todo",
                arguments={"action": "done", "index": int(done_match.group(1))},
            )
        if "待办" in last or "todo" in last.lower():
            content = last.split("：", 1)[-1].split(":", 1)[-1].strip() or last
            return LLMResult(
                kind="tool_call",
                tool_name="todo",
                arguments={"action": "add", "content": content},
            )
        if "算" in last:
            expr = last.replace("算", "").strip()
            return LLMResult(
                kind="tool_call",
                tool_name="calculator",
                arguments={"expression": expr},
            )
        if "查文档" in last:
            name = last.replace("查文档", "").strip()
            return LLMResult(
                kind="tool_call",
                tool_name="read_docs",
                arguments={"name": name},
            )
        return LLMResult(kind="text", text=f"你好，我是你的助手。你说的是：{last}")


class RealLLM:
    """真实模型占位：接 OpenAI 兼容接口时在这里实现，Key 只走环境变量。"""

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResult:
        raise NotImplementedError("接入真实模型时实现；API Key 从环境变量读取，不写进代码")
