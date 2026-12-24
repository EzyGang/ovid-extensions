import asyncio
import sys
from pathlib import Path

import pytest
from lsp_support import FAKE_SERVER, list_methods, read_log

from ovid_ext_lsp.client import LanguageClient, LspError


def build_command(mode: str, *options: str) -> list[str]:
    return [sys.executable, str(FAKE_SERVER), mode, *options]


def test_a_pull_server_gets_framed_messages_and_answers_to_its_requests(tmp_path: Path) -> None:
    log = tmp_path / 'server.log'
    path = tmp_path / 'app.py'

    async def run() -> tuple[list[str], list[str], list[str]]:
        client = await LanguageClient.start(build_command('pull', '--log', str(log)), root=tmp_path, timeout=10)
        opened = await client.get_diagnostics(path, 'a = 1  # ERROR:E1:first\n', language_id='python')
        changed = await client.get_diagnostics(path, 'b = 2  # WARNING::second\n', language_id='python')
        await client.close_document(path)
        await client.close_document(path)
        await client.stop()
        return [item.message for item in opened], [item.message for item in changed], list_methods(log)

    opened, changed, methods = asyncio.run(run())

    assert (opened, changed) == (['first'], ['second'])
    assert methods == [
        'initialize',
        'initialized',
        'textDocument/didOpen',
        'textDocument/diagnostic',
        'textDocument/didChange',
        'textDocument/diagnostic',
        'textDocument/didClose',
        'shutdown',
        'exit',
    ]
    messages = read_log(log)
    assert [message['answer'] for message in messages if 'answer' in message] == [
        {'jsonrpc': '2.0', 'id': 'server-1', 'result': [None, None]},
        {'jsonrpc': '2.0', 'id': 'server-2', 'result': None},
        {'jsonrpc': '2.0', 'id': 'server-3', 'result': None},
        {'jsonrpc': '2.0', 'id': 'server-4', 'error': {'code': -32601, 'message': 'Method not found: fake/unknown'}},
    ]
    change = next(message for message in messages if message.get('method') == 'textDocument/didChange')
    assert change['params'] == {
        'textDocument': {'uri': path.as_uri(), 'version': 2},
        'contentChanges': [{'text': 'b = 2  # WARNING::second\n'}],
    }


def test_a_push_server_gives_the_diagnostics_of_the_changed_version(tmp_path: Path) -> None:
    path = tmp_path / 'app.py'

    async def run() -> list[list[str]]:
        client = await LanguageClient.start(build_command('push'), root=tmp_path, timeout=10)
        texts = ['a = 1  # ERROR:E1:first\n', 'a = 1\n', 'a = 1  # ERROR:E2:third; HINT:H1:hint\n']
        results = [await client.get_diagnostics(path, text, language_id='python') for text in texts]
        await client.stop()
        return [[item.message for item in items] for items in results]

    assert asyncio.run(run()) == [['first'], [], ['third', 'hint']]


def test_a_late_answer_is_ignored_and_the_next_request_gets_its_own_answer(tmp_path: Path) -> None:
    path = tmp_path / 'app.py'

    async def run() -> list[str]:
        client = await LanguageClient.start(build_command('pull', '--first-delay', '2.0'), root=tmp_path, timeout=1.5)
        with pytest.raises(TimeoutError):
            await client.get_diagnostics(path, 'a = 1  # ERROR:E1:first\n', language_id='python')
        items = await client.get_diagnostics(path, 'a = 1  # ERROR:E2:second\n', language_id='python')
        await client.stop()
        return [item.message for item in items]

    assert asyncio.run(run()) == ['second']


def test_an_error_answer_raises_an_lsp_error(tmp_path: Path) -> None:
    async def run() -> None:
        client = await LanguageClient.start(build_command('reject'), root=tmp_path, timeout=10)
        try:
            await client.get_diagnostics(tmp_path / 'app.py', 'a = 1\n', language_id='python')
        finally:
            await client.stop()

    with pytest.raises(LspError, match='rejected'):
        asyncio.run(run())


def test_a_server_that_exits_fails_the_waiting_request(tmp_path: Path) -> None:
    marker = tmp_path / 'crashed'

    async def run() -> None:
        client = await LanguageClient.start(
            build_command('push', '--crash-once', str(marker)), root=tmp_path, timeout=10
        )
        try:
            await client.get_diagnostics(tmp_path / 'app.py', 'a = 1\n', language_id='python')
        finally:
            await client.stop()

    with pytest.raises(LspError, match='stopped'):
        asyncio.run(run())


def test_a_server_that_exits_at_start_raises(tmp_path: Path) -> None:
    with pytest.raises(LspError, match='stopped'):
        asyncio.run(LanguageClient.start(build_command('crash'), root=tmp_path, timeout=10))


def test_a_server_that_does_not_answer_times_out_and_is_killed_at_stop(tmp_path: Path) -> None:
    log = tmp_path / 'server.log'

    async def run() -> None:
        client = await LanguageClient.start(build_command('hang', '--log', str(log)), root=tmp_path, timeout=1.5)
        with pytest.raises(TimeoutError):
            await client.get_diagnostics(tmp_path / 'app.py', 'a = 1\n', language_id='python')
        await asyncio.wait_for(client.stop(), timeout=5)

    asyncio.run(run())

    assert list_methods(log)[-1] == 'shutdown'
