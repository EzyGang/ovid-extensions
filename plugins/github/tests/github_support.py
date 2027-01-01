import subprocess
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

import httpx2
from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins
from ovid_core.read import ReadArguments, ReadTool, ResourceLimits, ResourceRouter
from ovid_core.runtime.context import RunContext
from ovid_core.runtime.identifiers import ConversationId, RunId
from ovid_core.services import AgentServiceBinding, AgentServiceRef, AgentServices
from ovid_core.tools.base import ToolExecutionContext
from ovid_core.tools.models import ToolResult
from ovid_core.workspace_root import WORKSPACE_ROOT_SERVICE_KEY
from ovid_native.workspace.service import NativeWorkspaceSession
from pydantic import JsonValue


TOKEN = 'github_pat_secret'


@dataclass(slots=True)
class FakeGitHub:
    """Answer each path from `answers`. The key of a page after the first one ends with `?page=<number>`."""

    answers: dict[str, JsonValue | httpx2.Response | httpx2.RequestError] = field(default_factory=dict)
    requests: list[httpx2.Request] = field(default_factory=list)

    async def handle(self, _transport: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        page = int(request.url.params.get('page', '1'))
        path = request.url.path.removeprefix('/repos/')
        answer = self.answers[path if page == 1 else f'{path}?page={page}']
        if isinstance(answer, httpx2.RequestError):
            raise answer
        if isinstance(answer, httpx2.Response):
            return answer
        has_next = f'{path}?page={page + 1}' in self.answers
        headers = {'link': f'<https://api.github.com/x?page={page + 1}>; rel="next"'} if has_next else {}
        return httpx2.Response(200, json=answer, headers=headers)


@dataclass(frozen=True, slots=True)
class CoreRead:
    tool: ReadTool[None]
    prompt: str | None

    async def __call__(self, path: str, *, offset: int | None = None, approved: bool = True) -> str:
        run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
        context = ToolExecutionContext(run=run, tool_call_id='read-1', approved=approved)
        result: ToolResult = await self.tool.execute(context, ReadArguments(path=path, offset=offset))
        return str(result.content)


@asynccontextmanager
async def open_read(
    root: Path | None, *, limits: ResourceLimits = ResourceLimits(), **settings: JsonValue
) -> AsyncGenerator[CoreRead]:
    """Enable the installed `github` plugin in the Ovid Core `read` tool."""
    workspace = NativeWorkspaceSession(root=root or Path.cwd(), rootless=root is None)
    ref = AgentServiceRef(key=WORKSPACE_ROOT_SERVICE_KEY)
    services = AgentServices((AgentServiceBinding(ref=ref, value=workspace, provider='tests'),))
    config = OvidConfig(plugins={'github': PluginConfig(config=settings)})

    async with PluginHost.activate(config, discover_plugins(), strict=True) as host:
        capabilities = [item.bind(services) for item in host.build_capabilities(services=services)]
        router = ResourceRouter(capabilities=capabilities)
        run = RunContext(deps=None, run_id=RunId.new(), conversation_id=ConversationId.new())
        yield CoreRead(ReadTool[None](router, limits), router.build_instructions(run))


def create_repository(root: Path, **remotes: str) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=root, check=True)
    for name, url in remotes.items():
        subprocess.run(['git', 'remote', 'add', name, url], cwd=root, check=True)


def build_item(**changes: JsonValue) -> dict[str, JsonValue]:
    return {
        'title': 'Fix the parser',
        'number': 12,
        'html_url': 'https://github.com/o/r/issues/12',
        'state': 'open',
        'user': {'login': 'ann', 'id': 1},
        'body': 'It fails.\r\n\r\nAlways.\r\n',
        'labels': [],
        'created_at': '2026-12-01T10:00:00Z',
        'updated_at': '2026-12-02T10:00:00Z',
        'comments': 0,
        **changes,
    }


def build_pull_request(**changes: JsonValue) -> dict[str, JsonValue]:
    pull: dict[str, JsonValue] = {
        'html_url': 'https://github.com/o/r/pull/12',
        'draft': False,
        'merged': False,
        'head': {'label': 'ann:fix', 'ref': 'fix'},
        'base': {'label': 'o:main', 'ref': 'main'},
        'changed_files': 2,
        'additions': 10,
        'deletions': 3,
        'review_comments': 0,
    }
    return build_item(**{**pull, **changes})


def build_comment(body: str | None, *, hour: int, **changes: JsonValue) -> dict[str, JsonValue]:
    return {'user': {'login': 'bob'}, 'body': body, 'created_at': f'2026-12-03T{hour:02}:00:00Z', **changes}
