from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins
from ovid_core.read import (
    ReadArguments,
    ReadTool,
    Resource,
    ResourceLimits,
    ResourceRequest,
    ResourceRouter,
    ResourceSpec,
    SchemeHandler,
)
from ovid_core.runtime.context import RunContext
from ovid_core.runtime.identifiers import ConversationId, RunId
from ovid_core.tools.base import ToolExecutionContext
from ovid_core.tools.models import ToolResult
from ovid_native.files import WorkspaceFileSchemeHandler
from ovid_native.workspace.service import NativeWorkspaceSession


@dataclass(frozen=True, slots=True)
class CoreRead:
    """Read paths and URLs through the Ovid Core `read` tool."""

    tool: ReadTool[None]

    async def __call__(
        self, path: str, *, offset: int | None = None, limit: int | None = None, operation: str | None = None
    ) -> ToolResult:
        run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
        context = ToolExecutionContext(run=run, tool_call_id='read-1')
        arguments = ReadArguments(path=path, offset=offset, limit=limit, operation=operation)
        return await self.tool.execute(context, arguments)


class RemoteScheme:
    """Return the bytes of a document for each `remote://` URL, like a scheme of another host."""

    id = 'tests.remote'
    scheme = 'remote'
    spec = ResourceSpec(backing='remote', read_tier='automatic')

    def __init__(self, data: bytes, content_type: str) -> None:
        self._resource = Resource(data=data, content_type=content_type)

    async def resolve(
        self, url: str, request: ResourceRequest, limits: ResourceLimits, context: ToolExecutionContext[Any]
    ) -> Resource:
        return self._resource

    def get_prompt_doc(self) -> str | None:
        return None


@asynccontextmanager
async def open_documents_read(
    root: Path, *, schemes: tuple[SchemeHandler, ...] = (), limits: ResourceLimits = ResourceLimits()
) -> AsyncGenerator[CoreRead]:
    """Enable the installed `documents` plugin and read workspace files with the `ovid_native.files` handler."""
    config = OvidConfig(plugins={'documents': PluginConfig()})
    workspace = NativeWorkspaceSession(root=root)
    files = WorkspaceFileSchemeHandler(provider=workspace.files, state=workspace.edit_mode)

    async with PluginHost.activate(config, discover_plugins()) as host:
        router = ResourceRouter(schemes=(files, *schemes), formats=host.content_formats)
        yield CoreRead(ReadTool[None](router, limits))
