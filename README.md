# Agent Harness

从零实现的最小 Agent Harness：不用任何 Agent 框架，Python 标准库，CLI 形态。
默认 Mock LLM（确定性、零 Key），真实模型只留接口，Key 只走环境变量。

运行：`python3 main.py`　测试：`python3 tests/test_agent.py`

## 架构

```
用户输入 → Agent.run(session_id, input)
             │
             ├─ SessionStore 按 session_id 取独立历史 + todo 状态
             ├─ 上下文超阈值 → 压缩（旧消息摘要化，近消息保留原文）
             └─ 核心循环（max_steps 熔断）：
                  问模型 → kind=text 直接返回
                         → kind=tool_call 执行工具，结果/错误喂回，再问
                  每一步写 trace
```

模块：`src/llm.py` 模型层契约与 Mock；`src/tools.py` 工具注册表
（todo 必选 + calculator + read_docs）；`src/agent.py` 核心循环；
`src/session.py` session 隔离；`src/trace.py` 留痕。

## 压缩策略

消息数超过阈值（默认 10）时，把最早的消息压成一条摘要，只保留用户指令
和工具结果要点，最近 4 条保留原文；二次压缩时旧摘要会并入新摘要，
不会把早期信息丢掉。不直接截断的原因：截断会丢任务目标
和已做事项。阈值与保留条数是可调参数；Mock 阶段用规则摘要，接真模型
后可换模型生成摘要。

## Session 隔离

每个 session 一份独立消息历史和独立 todo 状态，按 session_id 分桶存储，
不放全局变量。两个用户同时用不会串话，工具状态也跟着 session 走。
SessionStore 带一把锁保护字典读写，并按 TTL（默认 1 小时无活动）
清理过期 session，防内存无限涨；同一 session 内部的并发写不在最小
实现范围内。

## Memory 注入

当前为最小实现：历史摘要以 system 消息形式注入上下文最前面（见压缩
策略）。长期记忆的召回时机与注入点：每轮开始、压缩之后、问模型之前，
把召回的记忆拼进 system 摘要，避免中途插入打乱工具调用顺序。

## 异常与留痕

工具抛错时 Harness 捕获，错误信息作为工具结果喂回模型，由模型决定
重试、换路或如实回复；max_steps 防死循环。每一步（模型决策、工具调用、
结果/错误）写入 trace，可打印回放。

## 工具清单与模型

每轮问模型时，Harness 把工具清单（name + description，见
`ToolRegistry.descriptions()`）一并传给模型层；Mock 靠关键词规则
不用它，接真模型时转成 function calling 的 tools 参数即可，
核心循环不用改。

## 安全边界

模型输出与工具参数都按不可信输入处理：calculator 用 ast 白名单解析
（不用 eval），并对表达式长度、嵌套深度、中间结果大小设上限，防资源
耗尽；read_docs 只查白名单字典、不拼文件路径，防路径穿越；工具参数先
验类型，todo 条数/长度、单条输入长度、session 总数、压缩摘要长度都
有上限；模型返回未知 kind 时直接停，不当工具调用执行。session_id 只
是分桶键、不是身份凭证——做成多用户服务前必须先加登录鉴权并把
session 绑到用户，否则猜到 session_id 就能越权读他人历史。API Key
只走环境变量，代码与仓库里不放任何 Key。
