"""工具层：注册表 + todo / calculator / read_docs 三个工具。

工具 = 名字 + 说明 + 执行函数。执行函数接收 (session, arguments)，
返回字符串结果；失败时抛异常，由 Harness 捕获并回喂模型。
todo 状态存在 session 里，不放全局变量——这是 session 隔离的关键。
"""
import ast
import operator

DOCS = {
    "harness": "Agent Harness 是套在模型外面的工程层，负责循环、工具、上下文和留痕。",
    "mock": "Mock 是假模型替身，规则写死、行为可预测，用来先调通 Harness。",
}


MAX_TODOS_PER_SESSION = 200
MAX_TODO_CONTENT_LEN = 500


def todo_tool(session, arguments: dict) -> str:
    action = arguments.get("action")
    if action == "add":
        # 参数来自模型输出，不可信：先验类型再用，防非字符串把工具打崩
        content = arguments.get("content", "")
        if not isinstance(content, str):
            raise ValueError("todo 内容必须是字符串")
        content = content.strip()
        if not content:
            raise ValueError("todo 内容不能为空")
        if len(content) > MAX_TODO_CONTENT_LEN:
            raise ValueError(f"todo 内容过长（上限 {MAX_TODO_CONTENT_LEN} 字）")
        if len(session.todos) >= MAX_TODOS_PER_SESSION:
            raise ValueError(f"待办数量已达上限（{MAX_TODOS_PER_SESSION} 条）")
        session.todos.append({"content": content, "done": False})
        return f"已添加待办：{content}（共 {len(session.todos)} 条）"
    if action == "list":
        if not session.todos:
            return "待办列表为空"
        return "\n".join(
            f"{i + 1}. [{'x' if t['done'] else ' '}] {t['content']}"
            for i, t in enumerate(session.todos)
        )
    if action == "done":
        index = int(arguments.get("index", 0)) - 1
        if not 0 <= index < len(session.todos):
            raise ValueError(f"没有第 {index + 1} 条待办")
        session.todos[index]["done"] = True
        return f"已完成：{session.todos[index]['content']}"
    raise ValueError(f"todo 不支持的 action：{action}")


_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


MAX_EXPR_LEN = 200       # 表达式长度上限，防超长输入把解析/计算拖垮
MAX_EXPR_DEPTH = 20      # 嵌套深度上限，防深层嵌套递归爆栈
MAX_ABS_RESULT = 1e15    # 中间结果绝对值上限，防大整数乘法吃 CPU/内存


def _eval(node, depth=0):
    if depth > MAX_EXPR_DEPTH:
        raise ValueError("表达式嵌套过深")
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        if abs(node.value) > MAX_ABS_RESULT:
            raise ValueError("数字过大")
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval(node.operand, depth + 1)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        result = _OPS[type(node.op)](
            _eval(node.left, depth + 1), _eval(node.right, depth + 1)
        )
        if abs(result) > MAX_ABS_RESULT:
            raise ValueError("计算结果过大")
        return result
    raise ValueError("只支持四则运算表达式")


def calculator_tool(session, arguments: dict) -> str:
    expr = arguments.get("expression", "")
    if not isinstance(expr, str):
        raise ValueError("表达式必须是字符串")
    expr = expr.strip()
    if not expr:
        raise ValueError("表达式不能为空")
    if len(expr) > MAX_EXPR_LEN:
        raise ValueError(f"表达式过长（上限 {MAX_EXPR_LEN} 字）")
    # 用 ast 解析而不是 eval：只允许数字和四则运算，防任意代码执行；
    # 长度/深度/数值三道上限再防资源耗尽（DoS）
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        # 不把原文拼进错误信息：超长表达式回显会撑爆上下文
        raise ValueError("表达式语法不正确") from None
    result = _eval(tree.body)
    return f"{expr} = {result}"


def read_docs_tool(session, arguments: dict) -> str:
    # 白名单查表，不拼文件路径：天然防路径穿越（../ 等一律查不到）
    name = arguments.get("name", "")
    if not isinstance(name, str):
        raise ValueError("文档名必须是字符串")
    name = name.strip()
    if name not in DOCS:
        raise ValueError(f"文档不存在：{name}（可用：{', '.join(DOCS)}）")
    return DOCS[name]


class ToolRegistry:
    def __init__(self):
        self._tools = {}

    def register(self, name: str, description: str, func):
        self._tools[name] = {"description": description, "func": func}

    def run(self, session, name: str, arguments: dict) -> str:
        if name not in self._tools:
            raise ValueError(f"未知工具：{name}")
        return self._tools[name]["func"](session, arguments or {})

    def names(self) -> list[str]:
        return list(self._tools)

    def descriptions(self) -> list[dict]:
        """给模型看的工具清单：接真模型时转成 function calling 的 tools 参数。"""
        return [
            {"name": name, "description": tool["description"]}
            for name, tool in self._tools.items()
        ]


def default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("todo", "待办管理：add/list/done", todo_tool)
    registry.register("calculator", "四则运算", calculator_tool)
    registry.register("read_docs", "读本地小文档，不存在时报错", read_docs_tool)
    return registry
