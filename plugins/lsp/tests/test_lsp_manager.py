import asyncio
import os
import sys
from pathlib import Path

from lsp_support import build_server, list_methods, open_manager, read_log, write_launcher

from ovid_ext_lsp.config import LspSettings, ServerOverride
from ovid_ext_lsp.findings import Finding, Verdict
from ovid_ext_lsp.manager import ServerManager
from ovid_ext_lsp.registry import ServerRegistry


TEXT = 'a = 1  # ERROR:E1:first\n'


def count_starts(log: Path) -> int:
    return sum('started' in message for message in read_log(log))


async def check(manager: ServerManager, root: Path, settings: LspSettings = LspSettings()) -> Verdict | None:
    return await manager.get_verdict(root / 'app.py', TEXT, workspace_root=root, settings=settings)


def test_a_missing_server_gives_one_notice_and_the_next_server_gets_the_file(tmp_path: Path) -> None:
    missing = build_server('missing', 'pull', command='ovid-missing-language-server')

    async def run() -> tuple[Verdict | None, list[str], list[str], Verdict | None]:
        async with open_manager(missing, build_server('fake', 'pull')) as manager:
            first = await check(manager, tmp_path)
            notices = manager.take_notices()
            second = await check(manager, tmp_path)
            return first, notices, manager.take_notices(), second

    first, notices, later_notices, second = asyncio.run(run())

    expected = Verdict(server='fake', findings=(Finding(line=1, column=10, severity=1, code='E1', message='first'),))
    assert (first, second) == (expected, expected)
    assert notices == ['The language server missing is not installed. Install it: install missing']
    assert later_notices == []


def test_a_server_that_fails_to_start_gets_one_restart_and_then_the_next_server_is_used(tmp_path: Path) -> None:
    log = tmp_path / 'crash.log'

    async def run() -> list[Verdict | None]:
        async with open_manager(build_server('crash', 'crash', log=log), build_server('fake', 'push')) as manager:
            return [await check(manager, tmp_path), await check(manager, tmp_path)]

    verdicts = asyncio.run(run())

    assert [verdict.server if verdict else None for verdict in verdicts] == ['fake', 'fake']
    assert count_starts(log) == 2


def test_a_server_that_times_out_twice_is_broken_for_its_root(tmp_path: Path) -> None:
    log = tmp_path / 'hang.log'
    servers = (build_server('hang', 'hang', log=log), build_server('fake', 'pull'))

    async def run() -> list[Verdict | None]:
        async with open_manager(*servers, timeout=0.3) as manager:
            return [await check(manager, tmp_path), await check(manager, tmp_path)]

    verdicts = asyncio.run(run())

    assert [verdict.server if verdict else None for verdict in verdicts] == ['fake', 'fake']
    assert count_starts(log) == 2


def test_a_restarted_server_gives_the_verdict(tmp_path: Path) -> None:
    log = tmp_path / 'server.log'
    server = build_server('fake', 'pull', log=log, options=('--crash-once', str(tmp_path / 'crashed')))

    async def run() -> Verdict | None:
        async with open_manager(server) as manager:
            return await check(manager, tmp_path)

    verdict = asyncio.run(run())

    assert verdict is not None and verdict.server == 'fake'
    assert count_starts(log) == 2


def test_a_server_that_runs_project_code_starts_only_in_a_trusted_root(tmp_path: Path) -> None:
    log = tmp_path / 'server.log'
    server = build_server('fake', 'pull', log=log, runs_project_code=True)

    async def run() -> tuple[Verdict | None, Verdict | None]:
        async with open_manager(server) as manager:
            untrusted = await check(manager, tmp_path)
            trusted = await check(manager, tmp_path, LspSettings(trusted_roots=(tmp_path,)))
            return untrusted, trusted

    untrusted, trusted = asyncio.run(run())

    assert untrusted is None
    assert trusted is not None and trusted.server == 'fake'
    assert count_starts(log) == 1


def test_project_local_binaries_are_used_only_in_a_trusted_root(tmp_path: Path) -> None:
    write_launcher(tmp_path / '.venv' / ('Scripts' if os.name == 'nt' else 'bin'), 'ovid-fake-ls')
    server = build_server('local', 'pull', command='ovid-fake-ls')

    async def run() -> tuple[Verdict | None, list[str], Verdict | None]:
        async with open_manager(server) as manager:
            untrusted = await check(manager, tmp_path)
            notices = manager.take_notices()
            trusted = await check(manager, tmp_path, LspSettings(trusted_roots=(tmp_path,)))
            return untrusted, notices, trusted

    untrusted, notices, trusted = asyncio.run(run())

    assert untrusted is None
    assert notices == ['The language server local is not installed. Install it: install local']
    assert trusted is not None and trusted.server == 'local'


def test_the_settings_disable_a_server_and_replace_its_command(tmp_path: Path) -> None:
    servers = (build_server('first', 'pull'), build_server('second', 'crash', command='ovid-missing-language-server'))
    settings = LspSettings(
        servers={
            'first': ServerOverride(disabled=True),
            'second': ServerOverride(command=sys.executable, args=(str(Path(servers[0].args[0])), 'push')),
        }
    )

    async def run() -> Verdict | None:
        async with open_manager(*servers) as manager:
            return await check(manager, tmp_path, settings)

    verdict = asyncio.run(run())

    assert verdict is not None and verdict.server == 'second'


def test_a_version_outside_the_range_gives_one_notice_and_the_server_is_used(tmp_path: Path) -> None:
    servers = (
        build_server('supported', 'pull', extension='.a'),
        build_server('newer', 'pull', extension='.b', version_range='>=2.0.0,<3.0.0'),
        build_server('text', 'pull', extension='.c', version='version-text'),
        build_server('slow', 'pull', extension='.d', version='version-hang'),
    )
    missing_version = build_server('missing', 'pull', extension='.e').model_copy(
        update={'version_command': ('ovid-missing-version-command', '--version')}
    )

    async def run() -> tuple[list[str | None], list[str]]:
        async with open_manager(*servers, missing_version, timeout=1.0) as manager:
            verdicts = [
                await manager.get_verdict(
                    tmp_path / f'app{suffix}', TEXT, workspace_root=tmp_path, settings=LspSettings()
                )
                for suffix in ('.a', '.b', '.c', '.d', '.e', '.a', '.txt')
            ]
            return [verdict.server if verdict else None for verdict in verdicts], manager.take_notices()

    servers_used, notices = asyncio.run(run())

    assert servers_used == ['supported', 'newer', 'text', 'slow', 'missing', 'supported', None]
    supports = 'and the plugin supports >=1.0.0,<2.0.0. The plugin uses the server. Install a supported version'
    assert notices == [
        'The language server newer has version 1.2.3, and the plugin supports >=2.0.0,<3.0.0. '
        'The plugin uses the server. Install a supported version: install newer',
        f'The language server text has an unknown version, {supports}: install text',
        f'The language server slow has an unknown version, {supports}: install slow',
        f'The language server missing has an unknown version, {supports}: install missing',
    ]


def test_the_root_is_the_nearest_folder_with_a_root_marker(tmp_path: Path) -> None:
    package = tmp_path / 'packages' / 'one'
    (package / 'src').mkdir(parents=True)
    (package / 'pyproject.toml').write_text('')
    log = tmp_path / 'server.log'

    async def run() -> None:
        async with open_manager(build_server('fake', 'pull', log=log)) as manager:
            await manager.get_verdict(package / 'src' / 'app.py', TEXT, workspace_root=tmp_path, settings=LspSettings())
            await check(manager, tmp_path)

    asyncio.run(run())

    roots = [message['params']['rootUri'] for message in read_log(log) if message.get('method') == 'initialize']
    assert roots == [package.as_uri(), tmp_path.as_uri()]


def test_an_idle_server_stops_and_starts_again_at_the_next_edit(tmp_path: Path) -> None:
    log = tmp_path / 'server.log'

    async def run() -> None:
        async with open_manager(build_server('fake', 'pull', log=log)) as manager:
            settings = LspSettings(idle_stop_seconds=1)
            await check(manager, tmp_path, settings)
            await check(manager, tmp_path, settings)
            await asyncio.sleep(1.5)
            await check(manager, tmp_path, settings)

    asyncio.run(run())

    assert count_starts(log) == 2
    assert list_methods(log).count('exit') == 2
    assert list_methods(log)[:7] == [
        'initialize',
        'initialized',
        'textDocument/didOpen',
        'textDocument/diagnostic',
        'textDocument/didChange',
        'textDocument/diagnostic',
        'shutdown',
    ]


def test_shutdown_stops_every_server_and_no_server_starts_after_it(tmp_path: Path) -> None:
    first_log, second_log = tmp_path / 'first.log', tmp_path / 'second.log'
    other = tmp_path / 'other'
    other.mkdir()
    (other / 'pyproject.toml').write_text('')
    servers = (
        build_server('first', 'pull', log=first_log),
        build_server('second', 'push', log=second_log, extension='.pyi'),
    )

    async def run() -> Verdict | None:
        manager = ServerManager(ServerRegistry(servers=servers), timeout=5)
        await check(manager, tmp_path)
        await manager.get_verdict(other / 'app.py', TEXT, workspace_root=tmp_path, settings=LspSettings())
        await manager.get_verdict(tmp_path / 'app.pyi', TEXT, workspace_root=tmp_path, settings=LspSettings())
        await manager.close_document(tmp_path / 'app.pyi')
        await manager.stop_all()
        return await check(manager, tmp_path)

    assert asyncio.run(run()) is None
    assert list_methods(first_log).count('exit') == 2
    assert list_methods(second_log)[-3:] == ['textDocument/didClose', 'shutdown', 'exit']
    assert count_starts(first_log) == 2
