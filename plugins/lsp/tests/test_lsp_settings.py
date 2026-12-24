import asyncio
import sys
from pathlib import Path

from lsp_support import FAKE_SERVER, build_context, build_server, edit, open_hook, open_manager, read_log

from ovid_ext_lsp.config import LspSettings, ServerOverride
from ovid_ext_lsp.manager import ServerManager


TEXT = 'a = 1  # ERROR:E1:first\n'


async def find_server(manager: ServerManager, root: Path, path: Path, settings: LspSettings) -> str | None:
    verdict = await manager.get_verdict(path, TEXT, workspace_root=root, settings=settings)
    return None if verdict is None else verdict.server


def test_the_hook_checks_a_file_of_a_new_server_and_skips_an_incomplete_server_with_one_notice(tmp_path: Path) -> None:
    settings = LspSettings(
        grace_ms=5000,
        servers={
            'custom': ServerOverride(
                command=sys.executable,
                args=(str(FAKE_SERVER), 'pull'),
                extensions={'.zz': 'python'},
                runs_project_code=False,
            ),
            'no-command': ServerOverride(extensions={'.zz': 'python'}),
        },
    )

    async def run() -> list[str | None]:
        async with open_hook(tmp_path, settings=settings) as hook:
            context = build_context()
            texts = ('# ERROR:E1:new\n', '# ERROR:E1:new\n# ERROR:E2:other\n')
            results = [await edit(hook, tmp_path, 'app.zz', text, context=context) for text in texts]
            return [None if result is None else str(result.content) for result in results]

    assert asyncio.run(run()) == [
        'Edited.\n\nDiagnostics:\n'
        'The language server no-command in the settings is not built in and needs command and extensions.\n'
        'app.zz:1:3: error[E1] new (custom)',
        'Edited.\n\nDiagnostics:\napp.zz:2:3: error[E2] other (custom)',
    ]


def test_a_new_server_comes_before_the_built_in_servers_and_runs_only_in_a_trusted_root(tmp_path: Path) -> None:
    custom = {
        'custom': ServerOverride(
            command=sys.executable, args=(str(FAKE_SERVER), 'push'), extensions={'.py': 'python', '.zz': 'python'}
        )
    }
    untrusted = LspSettings(servers=custom)
    trusted = LspSettings(servers=custom, trusted_roots=(tmp_path,))

    async def run() -> tuple[list[str | None], list[str]]:
        async with open_manager(build_server('fake', 'pull')) as manager:
            checks = (('app.py', untrusted), ('app.zz', untrusted), ('app.py', trusted), ('app.zz', trusted))
            servers = [await find_server(manager, tmp_path, tmp_path / name, settings) for name, settings in checks]
            return servers, manager.take_notices()

    servers, notices = asyncio.run(run())

    assert servers == ['fake', None, 'custom', 'custom']
    assert notices == []


def test_the_settings_disable_a_server_and_change_the_command_files_and_root_markers_of_another(
    tmp_path: Path,
) -> None:
    log = tmp_path / 'second.log'
    package = tmp_path / 'package'
    package.mkdir()
    (package / 'marker.toml').write_text('')
    servers = (build_server('first', 'pull'), build_server('second', 'crash', command='ovid-missing-language-server'))
    settings = LspSettings(
        servers={
            'first': ServerOverride(disabled=True),
            'second': ServerOverride(
                command=sys.executable,
                args=(str(FAKE_SERVER), 'push', '--log', str(log)),
                extensions={'.zz': 'python'},
                root_markers=('marker.toml',),
            ),
        }
    )

    async def run() -> list[str | None]:
        async with open_manager(*servers) as manager:
            paths = (tmp_path / 'app.py', package / 'app.zz')
            return [await find_server(manager, tmp_path, path, settings) for path in paths]

    assert asyncio.run(run()) == [None, 'second']
    roots = [message['params']['rootUri'] for message in read_log(log) if message.get('method') == 'initialize']
    assert roots == [package.as_uri()]
