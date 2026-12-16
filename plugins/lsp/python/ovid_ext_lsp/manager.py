import asyncio
import contextlib
import logging
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path

from ovid_ext_lsp.client import LanguageClient, LspError
from ovid_ext_lsp.config import LspSettings, ServerOverride
from ovid_ext_lsp.findings import Finding, Verdict
from ovid_ext_lsp.registry import ServerDefinition, ServerRegistry, find_executable, read_version


logger = logging.getLogger(__name__)

type ServerKey = tuple[str, Path]


class ServerManager:
    def __init__(self, registry: ServerRegistry, *, timeout: float = 30.0) -> None:
        self._registry = registry
        self._timeout = timeout
        self._clients: dict[ServerKey, LanguageClient] = {}
        self._locks: defaultdict[ServerKey, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._idle: dict[ServerKey, asyncio.Task[None]] = {}
        self._failures: Counter[ServerKey] = Counter()
        self._missing: set[str] = set()
        self._checked: set[str] = set()
        self._notices: list[str] = []
        self._closed = False

    def is_supported(self, path: Path) -> bool:
        return bool(self._registry.find_servers(path))

    def take_notices(self) -> list[str]:
        notices, self._notices = self._notices, []
        return notices

    async def get_verdict(
        self,
        path: Path,
        text: str,
        *,
        workspace_root: Path,
        settings: LspSettings,
    ) -> Verdict | None:
        for server in self._registry.find_servers(path):
            override = settings.servers.get(server.id, ServerOverride())
            root = server.find_root(path, workspace_root)
            trusted = settings.is_trusted(root)
            if override.disabled or (server.runs_project_code and not trusted):
                continue

            command = await self._find_command(server, override, roots=(root, workspace_root) if trusted else ())
            if command is None:
                continue

            findings = await self._run_server(server, root, command, path, text, idle=settings.idle_stop_seconds)
            if findings is not None:
                return Verdict(server=server.id, findings=findings)

        return None

    async def close_document(self, path: Path) -> None:
        for client in list(self._clients.values()):
            # A failed server is replaced at its next use, so a failed close changes nothing.
            with contextlib.suppress(OSError, LspError):
                await client.close_document(path)

    async def stop_all(self) -> None:
        self._closed = True
        for key, lock in list(self._locks.items()):
            async with lock:
                await self._discard(key)

    async def _find_command(
        self,
        server: ServerDefinition,
        override: ServerOverride,
        *,
        roots: Sequence[Path],
    ) -> list[str] | None:
        executable = find_executable(override.command or server.command, roots=roots)
        if executable is None:
            if server.id not in self._missing:
                self._missing.add(server.id)
                self._add_notice(f'The language server {server.id} is not installed. Install it: {server.install_hint}')
            return None

        if server.id not in self._checked:
            self._checked.add(server.id)
            await self._check_version(server, executable, roots=roots)

        return [executable, *(server.args if override.args is None else override.args)]

    async def _check_version(self, server: ServerDefinition, executable: str, *, roots: Sequence[Path]) -> None:
        name, *args = server.version_command
        program = executable if name == server.command else find_executable(name, roots=roots) or name
        version = await read_version([program, *args], timeout=self._timeout)
        if version is not None and server.is_supported_version(version):
            return

        found = 'an unknown version' if version is None else f'version {".".join(map(str, version))}'
        self._add_notice(
            f'The language server {server.id} has {found}, and the plugin supports {server.version_range}. '
            f'The plugin uses the server. Install a supported version: {server.install_hint}'
        )

    async def _run_server(
        self,
        server: ServerDefinition,
        root: Path,
        command: list[str],
        path: Path,
        text: str,
        *,
        idle: int,
    ) -> tuple[Finding, ...] | None:
        key = (server.id, root)
        # The first failure gets one restart. The second failure marks the server broken for this root.
        while self._failures[key] < 2:
            try:
                client = await self._get_client(key, command)
                self._cancel_idle_stop(key)
                findings = await client.get_diagnostics(path, text, language_id=server.extensions[path.suffix])
            except (OSError, TimeoutError, LspError) as error:
                logger.warning('The language server %s failed in %s: %r', server.id, root, error)
                self._failures[key] += 1
                await self._discard(key)
            else:
                self._cancel_idle_stop(key)
                self._idle[key] = asyncio.create_task(self._stop_when_idle(key, idle))
                return findings

        return None

    async def _get_client(self, key: ServerKey, command: list[str]) -> LanguageClient:
        async with self._locks[key]:
            if self._closed:
                raise LspError('The plugin stopped')

            client = self._clients.get(key)
            if client is None:
                client = await LanguageClient.start(command, root=key[1], timeout=self._timeout)
                self._clients[key] = client
            return client

    async def _stop_when_idle(self, key: ServerKey, seconds: int) -> None:
        await asyncio.sleep(seconds)
        del self._idle[key]
        await self._discard(key)

    def _cancel_idle_stop(self, key: ServerKey) -> None:
        task = self._idle.pop(key, None)
        if task is not None:
            task.cancel()

    async def _discard(self, key: ServerKey) -> None:
        self._cancel_idle_stop(key)
        client = self._clients.pop(key, None)
        if client is not None:
            await client.stop()

    def _add_notice(self, text: str) -> None:
        logger.warning(text)
        self._notices.append(text)
