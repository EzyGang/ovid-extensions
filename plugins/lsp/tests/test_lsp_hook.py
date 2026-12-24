import asyncio
import logging
from pathlib import Path

import pytest
from lsp_support import (
    RecordingEvents,
    build_call,
    build_change,
    build_context,
    build_result,
    build_server,
    edit,
    list_methods,
    open_hook,
    wait_for_checks,
)
from ovid_core.tools.models import ToolResult

from ovid_ext_lsp.config import LspSettings


def get_content(result: ToolResult | None) -> str | None:
    return None if result is None else str(result.content)


def test_the_first_edit_reports_only_new_errors_against_the_kept_text(tmp_path: Path) -> None:
    (tmp_path / 'app.py').write_text('x = 1  # ERROR:E1:old\n')
    shifted = '\n\nx = 1  # ERROR:E1:old\n'

    async def run() -> list[str | None]:
        async with open_hook(tmp_path, build_server('fake', 'pull')) as hook:
            context = build_context()
            texts = [shifted + 'y = 2  # ERROR:E2:new; WARNING:W1:warn\n', shifted, shifted + 'z = 3  # ERROR:E2:new\n']
            return [get_content(await edit(hook, tmp_path, 'app.py', text, context=context)) for text in texts]

    assert asyncio.run(run()) == [
        'Edited.\n\nDiagnostics:\napp.py:4:10: error[E2] new (fake)',
        None,
        'Edited.\n\nDiagnostics:\napp.py:4:10: error[E2] new (fake)',
    ]


def test_a_new_file_has_an_empty_baseline_and_the_findings_are_cut_at_the_limit(tmp_path: Path) -> None:
    settings = LspSettings(grace_ms=5000, max_diagnostics_per_file=1, min_severity='warning')
    text = 'a = 1  # WARNING:W1:second\n# HINT:H1:hint; ERROR::first\n'

    async def run() -> str | None:
        async with open_hook(tmp_path, build_server('fake', 'push'), settings=settings) as hook:
            return get_content(await edit(hook, tmp_path, 'new.py', text, context=build_context()))

    assert asyncio.run(run()) == (
        'Edited.\n\nDiagnostics:\nnew.py:1:10: warning[W1] second (fake)\n1 more findings in new.py are not shown.'
    )


def test_a_late_verdict_is_enqueued_with_the_file_and_the_tool_call_id(tmp_path: Path) -> None:
    settings = LspSettings(grace_ms=50)
    events = RecordingEvents()

    async def run() -> str | None:
        async with open_hook(
            tmp_path, build_server('fake', 'pull', options=('--delay', '0.5')), settings=settings
        ) as hook:
            context = build_context(events)
            result = await edit(
                hook, tmp_path, 'app.py', 'a = 1  # ERROR:E1:first\n', context=context, call_id='call-7'
            )
            await asyncio.wait_for(events.received.wait(), timeout=10)
            return get_content(result)

    assert (
        asyncio.run(run()) == 'Edited.\n\nDiagnostics:\nDiagnostics for app.py are pending. A later message gives them.'
    )
    assert events.messages == [
        ('Diagnostics for app.py after tool call call-7:\napp.py:1:10: error[E1] first (fake)', 'asap')
    ]


def test_a_late_verdict_without_new_findings_sends_nothing(tmp_path: Path) -> None:
    events = RecordingEvents()

    async def run() -> None:
        server = build_server('fake', 'pull', options=('--delay', '0.3'))
        async with open_hook(tmp_path, server, settings=LspSettings(grace_ms=0)) as hook:
            await edit(hook, tmp_path, 'app.py', 'a = 1\n', context=build_context(events))
            await wait_for_checks()

    asyncio.run(run())

    assert events.messages == []


def test_a_late_verdict_after_the_run_ended_is_logged_and_dropped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def run() -> None:
        server = build_server('fake', 'pull', options=('--delay', '0.3'))
        async with open_hook(tmp_path, server, settings=LspSettings(grace_ms=0)) as hook:
            await edit(hook, tmp_path, 'app.py', 'a = 1  # ERROR:E1:first\n', context=build_context())
            await wait_for_checks()

    with caplog.at_level(logging.INFO, logger='ovid_ext_lsp.hook'):
        asyncio.run(run())

    assert caplog.messages == [
        'The run ended before the diagnostics arrived, so the plugin drops them:\n'
        'Diagnostics for app.py after tool call call-1:\napp.py:1:10: error[E1] first (fake)'
    ]


def test_a_newer_edit_takes_over_the_pending_verdict_and_keeps_the_older_baseline(tmp_path: Path) -> None:
    (tmp_path / 'app.py').write_text('# ERROR:E1:old\n')
    events = RecordingEvents()

    async def run() -> None:
        server = build_server('fake', 'pull', options=('--delay', '0.3'))
        async with open_hook(tmp_path, server, settings=LspSettings(grace_ms=0)) as hook:
            context = build_context(events)
            await edit(hook, tmp_path, 'app.py', '# ERROR:E1:old\n# ERROR:E2:two\n', context=context, call_id='call-1')
            text = '# ERROR:E1:old\n# ERROR:E2:two\n# ERROR:E3:three\n'
            await edit(hook, tmp_path, 'app.py', text, context=context, call_id='call-2')
            await wait_for_checks()

    asyncio.run(run())

    assert events.messages == [
        (
            'Diagnostics for app.py after tool call call-2:\n'
            'app.py:2:3: error[E2] two (fake)\napp.py:3:3: error[E3] three (fake)',
            'asap',
        )
    ]


def test_concurrent_edits_of_one_file_give_one_block(tmp_path: Path) -> None:
    (tmp_path / 'app.py').write_text('# ERROR:E1:new\n')
    result = build_result(build_change('app.py'))

    async def run() -> list[str | None]:
        server = build_server('fake', 'pull', options=('--delay', '0.2'))
        async with open_hook(tmp_path, server, settings=LspSettings(grace_ms=5000)) as hook:
            context = build_context()
            results = await asyncio.gather(
                hook.handle_after_tool(context, build_call('app.py', 'call-1'), result),
                hook.handle_after_tool(context, build_call('app.py', 'call-2'), result),
            )
            return [get_content(item) for item in results]

    assert asyncio.run(run()) == [None, 'Edited.\n\nDiagnostics:\napp.py:1:3: error[E1] new (fake)']


def test_the_hook_skips_changes_that_it_cannot_check(tmp_path: Path) -> None:
    (tmp_path / 'pkg.py').mkdir()
    (tmp_path / 'notes.txt').write_text('# ERROR:E1:text\n')
    (tmp_path.parent / 'outside.py').write_text('# ERROR:E1:outside\n')
    (tmp_path / 'app.py').write_text('# ERROR:E1:first\n')
    skipped = build_result(
        'not a change',
        {'operation': 'update'},
        build_change('notes.txt'),
        build_change('../outside.py'),
        build_change('pkg.py'),
        build_change('gone.py', 'delete'),
        build_change('bad\0name.py', 'delete'),
    )

    async def run() -> list[ToolResult | None]:
        async with open_hook(tmp_path, build_server('fake', 'pull')) as hook:
            context = build_context()
            await hook.handle_before_tool(context, build_call(None))
            await hook.handle_before_tool(context, build_call('bad\0name.py'))
            return [
                await hook.handle_after_tool(context, build_call('app.py'), ToolResult(content='Edited.')),
                await hook.handle_after_tool(context, build_call('app.py'), skipped),
                await hook.handle_after_tool(
                    context, build_call('app.py'), build_result(build_change('app.py'), content=[])
                ),
            ]

    assert asyncio.run(run()) == [None, None, None]


def test_a_moved_file_is_checked_at_its_destination_and_a_deleted_file_is_closed(tmp_path: Path) -> None:
    log = tmp_path.parent / 'server.log'
    (tmp_path / 'new.py').write_text('# ERROR:E1:moved\n')

    async def run() -> list[str | None]:
        async with open_hook(tmp_path, build_server('fake', 'pull', log=log)) as hook:
            context = build_context()
            moved = build_result(build_change('old.py', 'move', 'new.py'))
            deleted = build_result(build_change('new.py', 'delete'))
            return [
                get_content(await hook.handle_after_tool(context, build_call('old.py'), moved)),
                get_content(await hook.handle_after_tool(context, build_call('new.py'), deleted)),
            ]

    assert asyncio.run(run()) == ['Edited.\n\nDiagnostics:\nnew.py:1:3: error[E1] moved (fake)', None]
    assert 'textDocument/didClose' in list_methods(log)


def test_the_block_gives_the_notices_of_missing_servers(tmp_path: Path) -> None:
    (tmp_path / 'app.py').write_text('# ERROR:E1:old\n')
    missing = build_server('missing', 'pull', command='ovid-missing-language-server')

    async def run() -> str | None:
        async with open_hook(tmp_path, missing) as hook:
            return get_content(await edit(hook, tmp_path, 'app.py', '# ERROR:E2:new\n', context=build_context()))

    assert asyncio.run(run()) == (
        'Edited.\n\nDiagnostics:\nThe language server missing is not installed. Install it: install missing'
    )
