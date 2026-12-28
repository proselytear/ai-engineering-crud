"""Дочерний процесс Hermes. Канал родителя открыт до запуска интерпретатора."""
import json
import os
from pathlib import Path
import socket
import sys
import threading


def local_only(event, args):
    # Дополнительная проверка вызовов Python. Защиту ОС настраивают отдельно.
    if event == "socket.connect" and args[1] != ("127.0.0.1", 11434):
        raise PermissionError("Только локальная модель")
    if event == "socket.getaddrinfo" and args[0] not in ("localhost", "127.0.0.1"):
        raise PermissionError("Внешние имена запрещены")
    if event in {"subprocess.Popen", "os.system", "os.posix_spawn", "os.exec"}:
        raise PermissionError("Вложенный запуск запрещён")
    if event == "open" and isinstance(args[0], (bytes, str)):
        if Path(os.fsdecode(args[0])).name in (".env", "auth.json", ".netrc"):
            raise PermissionError("Учётные данные не нужны")


def register(registry, channel, tools):
    lock = threading.Lock()

    def handler(name):
        def call(args, **kwargs):
            with lock:
                channel.write(json.dumps([name, args]).encode() + b"\n")
                channel.flush()
                reply = channel.readline(1_000_000)
                if not reply.endswith(b"\n"):
                    raise ValueError("Канал закрыт")
                return reply.decode().strip()
        return call

    for name, description in tools.items():
        fields = {"text": {"type": "string"}} if name.startswith("submit_") else {}
        registry.register(
            name=name, toolset="delivery_b1", handler=handler(name),
            schema={"name": name, "description": description,
                    "parameters": {"type": "object", "properties": fields,
                                   "required": list(fields), "additionalProperties": False}})


def conversation(agent_class, registry, config):
    p = config["profile"]
    agent = agent_class(
        model=p["model"], provider=config["provider"], base_url=config["base_url"],
        api_key="ollama", enabled_toolsets=["delivery_b1"], skip_context_files=True,
        skip_memory=True, skip_background_review=True, quiet_mode=True,
        max_iterations=p["max_iterations"], max_tokens=p["max_tokens"],
        run_budget_seconds=120, reasoning_config={"enabled": False})
    try:
        if agent.valid_tool_names != set(p["tools"]):
            raise ValueError("Набор инструментов изменился")
        if config["sample"] is not None:
            # Проба SDK. Вместо ответа модели подставляем локальную заготовку.
            for name in p["tools"]:
                args = {"text": config["sample"]} if name.startswith("submit_") else {}
                result = registry.dispatch(name, args)
                if "error" in (json.loads(result) if isinstance(result, str) else result):
                    raise ValueError("Hermes отклонил пробный вызов")
            return
        result = agent.run_conversation(user_message=p["goal"])
        if result.get("failed") or result.get("interrupted"):
            raise ValueError("Hermes прервал сеанс")
    finally:
        agent.close()


def main():
    if len(sys.argv) != 3 or Path(os.environ.get("HERMES_HOME", "")) != Path.cwd() / "profile":
        raise SystemExit("Используйте run.py --live")
    sys.addaudithook(local_only)
    sys.path.insert(0, sys.argv[1])
    import hermes_bootstrap  # noqa: F401
    from run_agent import AIAgent
    from tools.registry import registry

    with socket.socket(fileno=int(sys.argv[2])) as sock, sock.makefile("rwb") as channel:
        config = json.loads(channel.readline())
        register(registry, channel, config["tools"])
        conversation(AIAgent, registry, config)


if __name__ == "__main__":
    main()
