import asyncio
import sys
from importlib.metadata import version
from pathlib import Path

from lsp_agent_support import ScriptedModel, build_agent_factory, build_edit_capability, get_tool_returns
from lsp_support import FAKE_SERVER, RecordingEvents, build_context, edit, wait_for_checks
from ovid_core import AgentDefinition
from ovid_core.capabilities import BaseCapability
from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.hooks import BaseToolHook
from ovid_core.plugins import PluginHost, discover_plugins, load_plugin
from ovid_core.routing import ModelRef
from ovid_core.runtime import RunResult
from ovid_core.services import AgentServiceBinding, AgentServiceRef, AgentServices
from ovid_core.workspace_root import WORKSPACE_ROOT_SERVICE_KEY
from ovid_native.workspace.service import NativeWorkspaceSession
from pydantic import JsonValue

from ovid_ext_lsp import plugin
from ovid_ext_lsp.registry import ServerRegistry


def build_config(*fake_options: str, grace_ms: int) -> OvidConfig:
    """Enable the plugin with `ty` replaced by the fake server, so the tests need no real language server."""
    fake: dict[str, JsonValue] = {'command': sys.executable, 'args': [str(FAKE_SERVER), 'pull', *fake_options]}
    return OvidConfig(plugins={'lsp': PluginConfig(config={'servers': {'ty': fake}, 'grace_ms': grace_ms})})


def build_services(root: Path, *, rootless: bool = False) -> AgentServices:
    workspace = NativeWorkspaceSession(root=root, rootless=rootless)
    ref = AgentServiceRef(key=WORKSPACE_ROOT_SERVICE_KEY)
    return AgentServices((AgentServiceBinding(ref=ref, value=workspace, provider='tests'),))


def find_agent_hooks(
    capabilities: tuple[BaseCapability[None], ...], services: AgentServices
) -> list[BaseToolHook[None]]:
    return [hook for capability in capabilities for hook in capability.bind(services).contributions.agent_hooks]


def test_the_lsp_plugin_is_discovered_through_its_entry_point() -> None:
    entry = discover_plugins().get('lsp')

    assert entry is not None
    assert (entry.distribution, entry.entry_point, entry.compatible) == ('ovid-ext-lsp', 'ovid_ext_lsp:plugin', True)
    assert entry.requires_ovid_core == '>=0.3.1'
    assert load_plugin(entry) is plugin
    assert plugin.version == version('ovid-ext-lsp')


def test_an_edit_tool_of_another_capability_gets_the_diagnostics_block(tmp_path: Path) -> None:
    services = build_services(tmp_path)
    model = ScriptedModel(('edit', {'path': 'app.py', 'text': '# ERROR:E1:new\n'}, 'edit-1'))

    async def run() -> RunResult[str]:
        async with PluginHost.activate(build_config(grace_ms=10_000), discover_plugins()) as host:
            definition = AgentDefinition[None, str](
                model=ModelRef(name='primary'),
                deps_type=type(None),
                output_type=str,
                capabilities=(*host.build_capabilities(services=services), build_edit_capability(tmp_path)),
                services=services,
            )
            agent = await build_agent_factory(model).build(definition)
            result = await agent.run('Edit app.py.', deps=None)
            assert isinstance(result, RunResult)
            return result

    returns = get_tool_returns(asyncio.run(run()).messages)

    assert len(returns) == 1
    assert returns[0].startswith('Edited app.py.\n\nDiagnostics:\n')
    assert returns[0].endswith('\napp.py:1:3: error[E1] new (ty)')


def test_a_child_agent_edit_takes_over_the_pending_check_of_a_main_agent_edit(tmp_path: Path) -> None:
    (tmp_path / 'app.py').write_text('# ERROR:E1:old\n')
    services = build_services(tmp_path)
    events = RecordingEvents()

    async def run() -> None:
        async with PluginHost.activate(build_config('--delay', '0.3', grace_ms=0), discover_plugins()) as host:
            main, child = (find_agent_hooks(host.build_capabilities(services=services), services)[0] for _ in range(2))
            context = build_context(events)
            await edit(main, tmp_path, 'app.py', '# ERROR:E1:old\n# ERROR:E2:two\n', context=context, call_id='main-1')
            text = '# ERROR:E1:old\n# ERROR:E2:two\n# ERROR:E3:three\n'
            await edit(child, tmp_path, 'app.py', text, context=context, call_id='child-1')
            await wait_for_checks()

    asyncio.run(run())

    assert events.messages == [
        (
            'Diagnostics for app.py after tool call child-1:\n'
            'app.py:2:3: error[E2] two (ty)\napp.py:3:3: error[E3] three (ty)',
            'asap',
        )
    ]


def test_a_workspace_without_a_root_gets_no_hook(tmp_path: Path) -> None:
    services = build_services(tmp_path, rootless=True)

    async def collect_hooks() -> list[BaseToolHook[None]]:
        async with PluginHost.activate(build_config(grace_ms=100), discover_plugins()) as host:
            return find_agent_hooks(host.build_capabilities(services=services), services)

    assert asyncio.run(collect_hooks()) == []


def test_the_registry_ranks_the_servers_of_each_file_extension() -> None:
    registry = ServerRegistry.from_package()

    names = (
        'app.py',
        'types.pyi',
        'app.tsx',
        'main.rs',
        'main.go',
        'lib.hpp',
        'App.kt',
        'run.sh',
        'main.tf',
        'notes.txt',
    )
    assert [[server.id for server in registry.find_servers(Path(name))] for name in names] == [
        ['ty', 'pyright'],
        ['ty', 'pyright'],
        ['typescript-language-server'],
        ['rust-analyzer'],
        ['gopls'],
        ['clangd'],
        ['kotlin-lsp'],
        ['bash-language-server'],
        ['terraform-ls'],
        [],
    ]
    assert [server.id for server in registry.servers if server.runs_project_code] == [
        'typescript-language-server',
        'rust-analyzer',
        'gopls',
        'jdtls',
        'csharp-ls',
        'kotlin-lsp',
        'ruby-lsp',
        'zls',
        'sourcekit-lsp',
        'elixir-ls',
    ]
