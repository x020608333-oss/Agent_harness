"""测试：直接回复 / 调工具 / session 隔离 / 工具失败回喂 / 上下文压缩 /
二次压缩不丢摘要 / 负数表达式 / todo list+done / session 过期 / 工具清单传给模型。"""
import sys

sys.path.insert(0, "src")
from agent import Agent  # noqa: E402


def test_direct_reply():
    agent = Agent()
    reply, _ = agent.run("s1", "你好")
    assert "你好" in reply


def test_tool_call_adds_todo():
    agent = Agent()
    reply, trace = agent.run("s1", "记待办：明天交笔试")
    assert "明天交笔试" in reply
    session = agent.store.get_or_create("s1")
    assert len(session.todos) == 1


def test_session_isolation():
    agent = Agent()
    agent.run("alice", "记待办：alice 的事")
    agent.run("bob", "记待办：bob 的事")
    alice = agent.store.get_or_create("alice")
    bob = agent.store.get_or_create("bob")
    assert alice.todos[0]["content"] == "alice 的事"
    assert bob.todos[0]["content"] == "bob 的事"


def test_tool_failure_fed_back_not_crash():
    agent = Agent()
    reply, trace = agent.run("s1", "查文档 不存在的文档")
    assert "失败" in reply
    assert "tool_error" in trace.render()


def test_context_compression():
    agent = Agent(compress_threshold=6)
    for i in range(10):
        agent.run("s1", f"你好 {i}")
    session = agent.store.get_or_create("s1")
    assert len(session.messages) <= 7
    assert any("历史摘要" in m["content"] for m in session.messages)

def test_second_compression_keeps_first_summary():
    agent = Agent(compress_threshold=6)
    agent.run("s1", "目标是交笔试")
    for i in range(20):
        agent.run("s1", f"你好 {i}")
    session = agent.store.get_or_create("s1")
    assert any("目标是交笔试" in m["content"] for m in session.messages)


def test_calculator_negative_number():
    agent = Agent()
    reply, _ = agent.run("s1", "算 -3+5")
    assert "= 2" in reply


def test_todo_list_and_done_via_cli_words():
    agent = Agent()
    agent.run("s1", "记待办：写测试")
    reply, _ = agent.run("s1", "看待办")
    assert "写测试" in reply
    reply, _ = agent.run("s1", "完成待办 1")
    assert "已完成" in reply
    session = agent.store.get_or_create("s1")
    assert session.todos[0]["done"] is True


def test_session_expiry():
    import time
    from session import SessionStore
    store = SessionStore(ttl_seconds=0.05)
    first = store.get_or_create("s1")
    first.todos.append({"content": "旧的", "done": False})
    time.sleep(0.06)
    second = store.get_or_create("s1")
    assert second is not first
    assert second.todos == []


def test_tool_descriptions_passed_to_llm():
    seen = {}
    class SpyLLM:
        def chat(self, messages, tools=None):
            seen["tools"] = tools
            from llm import LLMResult
            return LLMResult(kind="text", text="ok")
    agent = Agent(llm=SpyLLM())
    agent.run("s1", "你好")
    names = [t["name"] for t in seen["tools"]]
    assert names == ["todo", "calculator", "read_docs"]
    assert all(t["description"] for t in seen["tools"])


def test_calculator_rejects_resource_exhaustion():
    from tools import calculator_tool
    for expr in ("9" * 500, "-" * 50 + "1", "999999999999999*999999999999999"):
        try:
            calculator_tool(None, {"expression": expr})
            raise AssertionError(f"应拒绝：{expr[:30]}")
        except ValueError:
            pass


def test_read_docs_no_path_traversal():
    agent = Agent()
    reply, _ = agent.run("s1", "查文档 ../../etc/passwd")
    assert "失败" in reply


def test_unknown_llm_kind_stops():
    class WeirdLLM:
        def chat(self, messages, tools=None):
            from llm import LLMResult
            return LLMResult(kind="whatever", tool_name="todo", arguments={"action": "list"})
    agent = Agent(llm=WeirdLLM())
    reply, trace = agent.run("s1", "你好")
    assert "无法识别" in reply


def test_summary_length_capped():
    agent = Agent(compress_threshold=6)
    for i in range(30):
        agent.run("s1", "长" * 500 + str(i))
    session = agent.store.get_or_create("s1")
    for m in session.messages:
        if m["content"].startswith("（历史摘要）"):
            assert len(m["content"]) <= 2100


if __name__ == "__main__":
    test_direct_reply()
    test_tool_call_adds_todo()
    test_session_isolation()
    test_tool_failure_fed_back_not_crash()
    test_context_compression()
    test_second_compression_keeps_first_summary()
    test_calculator_negative_number()
    test_todo_list_and_done_via_cli_words()
    test_session_expiry()
    test_tool_descriptions_passed_to_llm()
    test_calculator_rejects_resource_exhaustion()
    test_read_docs_no_path_traversal()
    test_unknown_llm_kind_stops()
    test_summary_length_capped()
    print("全部测试通过（14/14）")
