import asyncio
import logging
from pathlib import Path

import pytest
from lsp_support import RecordingEvents, build_context, build_server, edit, open_hook, read_log, wait_for_checks
from ovid_core.tools.models import ToolResult

from ovid_ext_lsp.config import LspSettings, ServerOverride


@pytest.mark.parametrize(
    ('mode', 'malformed'), [('pull', 'range'), ('pull', 'severity'), ('push', 'list'), ('push', 'version')]
)
def test_malformed_server_data_leaves_the_edit_result_unchanged_and_fails_the_server(
    tmp_path: Path, mode: str, malformed: str
) -> None:
    log = tmp_path / 'server.log'
    server = build_server('fake', mode, log=log, options=('--malformed', malformed))

    async def run() -> list[ToolResult | None]:
        async with open_hook(tmp_path, server) as hook:
            context = build_context()
            # The time limit is below the request timeout, so the failure must come from the malformed data.
            return [
                await asyncio.wait_for(edit(hook, tmp_path, 'app.py', '# ERROR:E1:new\n', context=context), timeout=5)
                for _ in range(2)
            ]

    assert asyncio.run(run()) == [None, None]
    assert sum('started' in message for message in read_log(log)) == 2


def test_a_check_that_raises_is_logged_and_never_fails_the_edit(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    events = RecordingEvents()
    broken = {'fake': ServerOverride(args=('bad\0argument',))}

    async def run() -> list[ToolResult | None]:
        results = []
        for grace_ms in (5000, 0):
            settings = LspSettings(grace_ms=grace_ms, servers=broken)
            async with open_hook(tmp_path, build_server('fake', 'pull'), settings=settings) as hook:
                results.append(await edit(hook, tmp_path, 'app.py', '# ERROR:E1:new\n', context=build_context(events)))
                await wait_for_checks()
        return results

    with caplog.at_level(logging.WARNING, logger='ovid_ext_lsp.hook'):
        results = asyncio.run(run())

    assert results[0] is None
    assert results[1] is not None
    assert (
        results[1].content == 'Edited.\n\nDiagnostics:\nDiagnostics for app.py are pending. A later message gives them.'
    )
    assert events.messages == []
    assert caplog.messages == ['The diagnostics check of app.py failed'] * 2
