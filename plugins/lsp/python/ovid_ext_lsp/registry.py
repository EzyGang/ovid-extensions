import asyncio
import os
import re
import shutil
from collections.abc import Iterable, Sequence
from importlib.resources import files
from pathlib import Path
from typing import Self

from ovid_core.models import BaseModel
from pydantic import Field


class ServerDefinition(BaseModel):
    id: str = Field(min_length=1)
    extensions: dict[str, str]
    root_markers: tuple[str, ...]
    command: str = Field(min_length=1)
    args: tuple[str, ...]
    version_command: tuple[str, ...] = Field(min_length=1)
    version_range: str = Field(pattern=r'^>=\d+(\.\d+)*,<\d+(\.\d+)*$')
    install_hint: str
    runs_project_code: bool

    def is_supported_version(self, version: tuple[int, ...]) -> bool:
        lower, upper = (
            tuple(int(part) for part in clause.lstrip('>=<').split('.')) for clause in self.version_range.split(',')
        )
        return lower <= version < upper

    def find_root(self, path: Path, workspace_root: Path) -> Path:
        roots = (
            folder
            for folder in path.parents
            if folder.is_relative_to(workspace_root) and any((folder / name).exists() for name in self.root_markers)
        )
        return next(roots, workspace_root)


class ServerRegistry(BaseModel):
    servers: tuple[ServerDefinition, ...]

    @classmethod
    def from_package(cls) -> Self:
        return cls.model_validate_json(files('ovid_ext_lsp').joinpath('servers.json').read_text(encoding='utf-8'))

    def find_servers(self, path: Path) -> tuple[ServerDefinition, ...]:
        return tuple(server for server in self.servers if path.suffix in server.extensions)


def find_executable(command: str, *, roots: Iterable[Path]) -> str | None:
    local = os.pathsep.join(
        str(root / folder) for root in roots for folder in ('node_modules/.bin', '.venv/bin', '.venv/Scripts')
    )
    return (shutil.which(command, path=local) if local else None) or shutil.which(command)


async def read_version(command: Sequence[str], *, timeout: float) -> tuple[int, ...] | None:
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
    except OSError:
        return None

    try:
        async with asyncio.timeout(timeout):
            output, _ = await process.communicate()
    except TimeoutError:
        process.kill()
        await process.wait()
        return None

    match = re.search(r'\d+(?:\.\d+)+', output.decode(errors='replace'))
    return tuple(int(part) for part in match.group().split('.')) if match else None
