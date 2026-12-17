import asyncio
import logging
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from ovid_core.hooks import BaseToolHook, ToolCall, ToolDecision
from ovid_core.tools.base import ToolExecutionContext
from ovid_core.tools.models import ToolResult

from ovid_ext_lsp.config import LspSettings
from ovid_ext_lsp.findings import Verdict, find_new_findings, render_findings
from ovid_ext_lsp.manager import ServerManager


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class FileState:
    # Core builds one hook for each agent and each rebuild. One state for each root lets a main agent edit and a
    # child edit of the same file share the baseline and take over each other's pending check.
    texts: dict[Path, str] = field(default_factory=dict)
    baselines: dict[Path, Verdict] = field(default_factory=dict)
    pending: dict[Path, asyncio.Task[str | None]] = field(default_factory=dict)


class DiagnosticsHook[Deps](BaseToolHook[Deps]):
    def __init__(self, *, manager: ServerManager, settings: LspSettings, root: Path, state: FileState) -> None:
        self._manager = manager
        self._settings = settings
        self._root = root
        self._texts = state.texts
        self._baselines = state.baselines
        self._pending = state.pending

    async def handle_before_tool(self, context: ToolExecutionContext[Deps], call: ToolCall) -> ToolDecision | None:
        path = call.arguments.get('path')
        file = self._resolve(path) if isinstance(path, str) else None
        if file is not None and file not in self._baselines and file not in self._texts:
            text = self._read_text(file)
            if text is not None:
                self._texts[file] = text

        return None

    async def handle_after_tool(
        self,
        context: ToolExecutionContext[Deps],
        call: ToolCall,
        result: ToolResult,
    ) -> ToolResult | None:
        tasks = {file: self._start_check(file, text) for file, text in (await self._read_changes(result)).items()}
        done: set[asyncio.Task[str | None]] = set()
        if tasks:
            done, _ = await asyncio.wait(tasks.values(), timeout=self._settings.grace_ms / 1000)
        lines = self._manager.take_notices()
        for file, task in tasks.items():
            label = file.relative_to(self._root).as_posix()
            if task not in done:
                lines.append(f'Diagnostics for {label} are pending. A later message gives them.')
                deliver = partial(self._deliver_late, context=context, label=label, call_id=call.tool_call_id)
                task.add_done_callback(deliver)
            elif (text := self._read_task(task, label)) is not None:
                lines.append(text)

        if not lines or not isinstance(result.content, str):
            return None

        return result.model_copy(update={'content': '\n'.join((result.content, '', 'Diagnostics:', *lines))})

    async def _read_changes(self, result: ToolResult) -> dict[Path, str]:
        changes = result.metadata.get('changes')
        files: dict[Path, str] = {}
        for change in changes if isinstance(changes, list) else ():
            if not isinstance(change, dict):
                continue

            operation, path, destination = change.get('operation'), change.get('path'), change.get('destination')
            if (
                operation in ('delete', 'move')
                and isinstance(path, str)
                and (source := self._resolve(path)) is not None
            ):
                await self._forget(source)
            target = destination if operation == 'move' else path
            file = self._resolve(target) if operation != 'delete' and isinstance(target, str) else None
            if file is not None and (text := self._read_text(file)) is not None:
                files[file] = text

        return files

    def _start_check(self, file: Path, text: str) -> asyncio.Task[str | None]:
        # The newer edit compares against the baseline of the older edit, because the cancelled check keeps no verdict.
        previous = self._pending.get(file)
        if previous is not None:
            previous.cancel()

        task = asyncio.create_task(self._check(file, text))
        self._pending[file] = task
        return task

    async def _check(self, file: Path, text: str) -> str | None:
        baseline = self._baselines.get(file)
        kept = self._texts.get(file)
        if baseline is None and kept is not None:
            baseline = await self._get_verdict(file, kept)
            if baseline is not None:
                self._baselines[file] = baseline
                self._texts.pop(file, None)

        verdict = await self._get_verdict(file, text)
        if verdict is None:
            return None

        self._baselines[file] = verdict
        # Each server has its own codes and messages, so a verdict of another server is no baseline.
        known = baseline.findings if baseline is not None and baseline.server == verdict.server else ()
        new = find_new_findings(known, verdict.findings, min_severity=self._settings.min_severity)
        if not new:
            return None

        label = file.relative_to(self._root).as_posix()
        return render_findings(label, new, server=verdict.server, limit=self._settings.max_diagnostics_per_file)

    async def _get_verdict(self, file: Path, text: str) -> Verdict | None:
        return await self._manager.get_verdict(file, text, workspace_root=self._root, settings=self._settings)

    def _deliver_late(
        self,
        task: asyncio.Task[str | None],
        *,
        context: ToolExecutionContext[Deps],
        label: str,
        call_id: str,
    ) -> None:
        text = self._read_task(task, label)
        if text is None:
            return

        message = f'Diagnostics for {label} after tool call {call_id}:\n{text}'
        # `enqueue` returns `None` when no run receives the content any more, for example after the run ended.
        if context.enqueue(message, priority='asap') is None:
            logger.info('The run ended before the diagnostics arrived, so the plugin drops them:\n%s', message)

    @staticmethod
    def _read_task(task: asyncio.Task[str | None], label: str) -> str | None:
        if task.cancelled():
            return None

        error = task.exception()
        if error is not None:
            # A failed check must never fail the edit, so the plugin logs the error and gives no verdict.
            logger.warning('The diagnostics check of %s failed', label, exc_info=error)
            return None

        return task.result()

    async def _forget(self, file: Path) -> None:
        self._texts.pop(file, None)
        self._baselines.pop(file, None)
        await self._manager.close_document(file)

    def _resolve(self, path: str) -> Path | None:
        # Every file system call rejects a null character, but only POSIX `resolve()` raises for it.
        if '\0' in path:
            return None

        file = (self._root / path).resolve()

        return file if file.is_relative_to(self._root) and self._manager.is_supported(file) else None

    @staticmethod
    def _read_text(file: Path) -> str | None:
        try:
            return file.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return None
