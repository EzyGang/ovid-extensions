import asyncio
import json
import os
import sys
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from ovid_core.hooks import BaseToolHook, ToolCall
from ovid_core.messages.content import UserContent
from ovid_core.runtime.context import RunContext
from ovid_core.runtime.identifiers import ConversationId, RunId
from ovid_core.tools.base import EnqueuePriority, ToolExecutionContext
from ovid_core.tools.models import ToolResult
from pydantic import JsonValue

from ovid_ext_lsp.config import LspSettings
from ovid_ext_lsp.hook import DiagnosticsHook, FileState
from ovid_ext_lsp.manager import ServerManager
from ovid_ext_lsp.registry import ServerDefinition, ServerRegistry


FAKE_SERVER = Path(__file__).with_name('lsp_fake_server.py')


def build_server(
    server_id: str,
    mode: str,
    *,
    log: Path | None = None,
    options: Sequence[str] = (),
    command: str = sys.executable,
    extension: str = '.py',
    runs_project_code: bool = False,
    version: str = 'version',
    version_range: str = '>=1.0.0,<2.0.0',
) -> ServerDefinition:
    """Describe the fake server in `mode`. `log` receives the messages that the server reads."""
    log_options = () if log is None else ('--log', str(log))
    return ServerDefinition(
        id=server_id,
        extensions={extension: 'python'},
        root_markers=('pyproject.toml',),
        command=command,
        args=(str(FAKE_SERVER), mode, *options, *log_options),
        version_command=(command, str(FAKE_SERVER), version),
        version_range=version_range,
        install_hint=f'install {server_id}',
        runs_project_code=runs_project_code,
    )


def write_launcher(folder: Path, name: str) -> None:
    """Write a project-local binary that starts the Python interpreter of the tests."""
    folder.mkdir(parents=True)
    if os.name == 'nt':
        (folder / f'{name}.bat').write_text(f'@"{sys.executable}" %*\r\n')
        return

    launcher = folder / name
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    launcher.chmod(0o755)


@asynccontextmanager
async def open_manager(*servers: ServerDefinition, timeout: float = 10.0) -> AsyncGenerator[ServerManager]:
    manager = ServerManager(ServerRegistry(servers=servers), timeout=timeout)
    try:
        yield manager
    finally:
        await manager.stop_all()


def read_log(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []


def list_methods(path: Path) -> list[str]:
    return [message['method'] for message in read_log(path) if 'method' in message]


class RecordingEvents:
    """Keep the enqueued messages of a run that is still active."""

    def __init__(self) -> None:
        self.messages: list[tuple[str | Sequence[UserContent], EnqueuePriority]] = []
        self.received = asyncio.Event()

    async def report_progress(self, message: str, *, progress: float | None = None, data: JsonValue = None) -> None:
        return None

    async def emit(self, event: str, payload: JsonValue) -> None:
        return None

    def enqueue(self, content: str | Sequence[UserContent], *, priority: EnqueuePriority) -> str | None:
        self.messages.append((content, priority))
        self.received.set()
        return f'event-{len(self.messages)}'


def build_context(events: RecordingEvents | None = None) -> ToolExecutionContext[None]:
    run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
    return ToolExecutionContext(run=run, tool_call_id='call-1', events=events)


def build_call(path: str | None, call_id: str = 'call-1') -> ToolCall:
    return ToolCall(tool_name='edit', tool_call_id=call_id, arguments={'path': path}, source='ovid')


def build_result(*changes: JsonValue, content: JsonValue = 'Edited.') -> ToolResult:
    return ToolResult(content=content, metadata={'changes': list(changes)})


def build_change(path: str, operation: str = 'update', destination: str | None = None) -> dict[str, JsonValue]:
    return {'path': path, 'operation': operation, 'destination': destination}


@asynccontextmanager
async def open_hook(
    root: Path, *servers: ServerDefinition, settings: LspSettings = LspSettings(grace_ms=5000)
) -> AsyncGenerator[DiagnosticsHook[None]]:
    async with open_manager(*servers) as manager:
        yield DiagnosticsHook[None](manager=manager, settings=settings, root=root.resolve(), state=FileState())


async def edit(
    hook: BaseToolHook[None],
    root: Path,
    path: str,
    text: str,
    *,
    context: ToolExecutionContext[None],
    call_id: str = 'call-1',
) -> ToolResult | None:
    """Run one edit of `path` through both hook methods, like an edit tool call."""
    call = build_call(path, call_id)
    await hook.handle_before_tool(context, call)
    (root / path).write_text(text, encoding='utf-8')
    return await hook.handle_after_tool(context, call, build_result(build_change(path)))


async def wait_for_checks() -> None:
    """Wait until the background diagnostics checks end and their callbacks ran."""
    checks = [
        task for task in asyncio.all_tasks() if getattr(task.get_coro(), '__qualname__', '') == 'DiagnosticsHook._check'
    ]
    await asyncio.gather(*checks, return_exceptions=True)
    await asyncio.sleep(0)
