"""CLI 入口：只做输入输出，不放逻辑。用法：python3 main.py"""
import os
import sys

# 按本文件位置找 src，不按当前目录：防在别的目录运行时误加载同名 src
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
from agent import Agent  # noqa: E402


def main():
    agent = Agent()
    print("Agent Harness（Mock 模式）。试试：你好 / 记待办：明天交笔试 / 看待办 / 完成待办 1 / 算 1+2*3 / 查文档 harness。输入 exit 退出。")
    while True:
        try:
            user_input = input("> ").strip()
        except EOFError:
            break
        if user_input in ("exit", "quit"):
            break
        if not user_input:
            continue
        reply, trace = agent.run("cli", user_input)
        print(reply)
        print(trace.render())


if __name__ == "__main__":
    main()
