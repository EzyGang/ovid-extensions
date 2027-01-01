import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest
from github_support import (
    TOKEN,
    CoreRead,
    FakeGitHub,
    build_comment,
    build_item,
    build_pull_request,
    create_repository,
    open_read,
)
from ovid_core.errors import ToolApprovalRequired
from ovid_core.read import ResourceLimits
from pydantic import JsonValue


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    fake = FakeGitHub()

    async def handle(transport: httpx2.AsyncHTTPTransport, request: httpx2.Request) -> httpx2.Response:
        return await fake.handle(transport, request)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, 'handle_async_request', handle)
    return fake


def run_read[Result](
    root: Path | None,
    use: Callable[[CoreRead], Awaitable[Result]],
    *,
    limits: ResourceLimits = ResourceLimits(),
    **settings: JsonValue,
) -> Result:
    async def run() -> Result:
        async with open_read(root, limits=limits, **settings) as read:
            return await use(read)

    return asyncio.run(run())


def test_a_pull_request_shows_its_reviews_comments_and_code_threads_in_order(github: FakeGitHub) -> None:
    hunk = '@@ -1,9 +1,9 @@\n one\n two\n three\n-old\n+new'
    place: dict[str, Any] = {'path': 'src/app.py', 'line': 7, 'original_line': 5, 'diff_hunk': hunk}
    github.answers = {
        'o/r/pulls/12': build_pull_request(comments=2, review_comments=4, labels=[{'name': 'bug'}, {'name': 'ui'}]),
        'o/r/issues/12/comments': [build_comment('First.', hour=8), build_comment('Last.', hour=12, user=None)],
        'o/r/pulls/12/reviews': [
            {'user': {'login': 'eve'}, 'body': 'Two\r\npoints.', 'state': 'CHANGES_REQUESTED'}
            | {'submitted_at': '2026-12-03T10:00:00Z'},
            {'user': {'login': 'eve'}, 'body': '', 'state': 'COMMENTED', 'submitted_at': '2026-12-03T10:30:00Z'},
            {'user': {'login': 'joe'}, 'body': '', 'state': 'APPROVED', 'submitted_at': '2026-12-03T11:00:00Z'},
            {'user': {'login': 'joe'}, 'body': 'Not sent.', 'state': 'PENDING'},
        ],
        'o/r/pulls/12/comments': [
            build_comment('Why?', hour=10, id=1, **place),
            build_comment('Typo.', hour=10, id=2, **{**place, 'line': None}),
            build_comment('Because.', hour=11, id=3, in_reply_to_id=1, **place),
            build_comment('Remove it.', hour=11, id=4, path='old.txt', diff_hunk=''),
        ],
    }

    text = run_read(None, lambda read: read('pr://o/r/12'))

    assert text.partition('\n\n')[2] == (
        '# Fix the parser (#12)\n\n'
        'URL: https://github.com/o/r/pull/12\nState: open\nAuthor: @ann\n'
        'Created: 2026-12-01 10:00 UTC\nUpdated: 2026-12-02 10:00 UTC\nLabels: bug, ui\n\n'
        'Branches: ann:fix -> o:main\nChanges: +10 -3 in 2 files. Read the diff with `pr://o/r/12/diff`.\n\n'
        '## Description\n\nIt fails.\n\nAlways.\n\n'
        '## Comments\n\n'
        '### @bob commented (2026-12-03 08:00 UTC)\n\nFirst.\n\n'
        '### @eve reviewed: changes requested (2026-12-03 10:00 UTC)\n\nTwo\npoints.\n\n'
        '### @joe reviewed: approved (2026-12-03 11:00 UTC)\n\n(no text)\n\n'
        '### a deleted user commented (2026-12-03 12:00 UTC)\n\nLast.\n\n'
        '## Comments on the code\n\n'
        '### src/app.py:7\n\n````diff\n two\n three\n-old\n+new\n````\n\n'
        '@bob (2026-12-03 10:00 UTC):\n\nWhy?\n\n@bob (2026-12-03 11:00 UTC):\n\nBecause.\n\n'
        '### src/app.py (outdated, line 5 of an earlier version)\n\n````diff\n two\n three\n-old\n+new\n````\n\n'
        '@bob (2026-12-03 10:00 UTC):\n\nTypo.\n\n'
        '### old.txt\n\n@bob (2026-12-03 11:00 UTC):\n\nRemove it.'
    )


@pytest.mark.parametrize(
    ('changes', 'state'),
    [
        ({'draft': True}, 'open (draft)'),
        ({'state': 'closed', 'merged': True}, 'merged'),
        ({'state': 'closed'}, 'closed'),
    ],
)
def test_the_state_tells_if_a_pull_request_is_a_draft_or_merged(
    github: FakeGitHub, changes: dict[str, Any], state: str
) -> None:
    github.answers = {'o/r/pulls/12': build_pull_request(**changes), 'o/r/pulls/12/reviews': []}

    text = run_read(None, lambda read: read('pr://o/r/12'))

    assert f'\nState: {state}\n' in text
    assert '## Comments' not in text


def test_an_issue_reads_all_pages_of_its_comments_and_a_cut_names_the_next_window(github: FakeGitHub) -> None:
    github.answers = {
        'o/r/issues/12': build_item(state='closed', state_reason='not_planned', comments=3, body=None),
        'o/r/issues/12/comments': [build_comment('One.', hour=8), build_comment('Two.', hour=9)],
        'o/r/issues/12/comments?page=2': [build_comment('Three.', hour=10)],
    }

    async def read_twice(read: CoreRead) -> tuple[str, str]:
        return await read('issue://o/r/12'), await read('issue://o/r/12', offset=20)

    first, second = run_read(None, read_twice, limits=ResourceLimits(output_chars=300))

    assert 'State: closed (not_planned)\n' in first
    assert '## Description\n\n(no text)\n\n## Comments\n\n### @bob commented' in first
    assert "Read the next window with read(path='issue://o/r/12', offset=20)." in first
    assert 'Three.' not in first
    assert second.endswith('### @bob commented (2026-12-03 10:00 UTC)\n\nThree.')


def test_a_thread_over_the_limit_tells_how_many_comments_exist(github: FakeGitHub) -> None:
    page: list[Any] = [build_comment('x', hour=8)] * 100
    github.answers = {'o/r/issues/12': build_item(comments=1100), 'o/r/issues/12/comments': page}
    github.answers |= {f'o/r/issues/12/comments?page={number}': page for number in range(2, 12)}

    text = run_read(None, lambda read: read('issue://o/r/12'), limits=ResourceLimits(output_chars=1_000))

    assert '## Comments (the first 1000 of 1100)\n' in text
    assert len(github.requests) == 11


def test_the_diff_is_plain_text_and_takes_a_line_selector(github: FakeGitHub) -> None:
    github.answers = {'o/r/pulls/12': httpx2.Response(200, text='diff --git a/é b/é\n-old\n+new\n')}

    text = run_read(None, lambda read: read('pr://o/r/12/diff:2-3'))

    assert 'Content type: text/x-diff\nWindow: from 2 of 3\n\n-old\n+new\n' in text
    assert github.requests[0].headers['accept'] == 'application/vnd.github.diff'


@pytest.mark.parametrize(
    'url',
    [
        'pr://12',
        'pr://a-b/c.d/12',
        'pr://github.com/a-b/c.d/pull/12',
        'pr://https://github.com/a-b/c.d/pull/12/files?w=1#r5',
        'pr://https://www.github.com/a-b/c.d/issues/12#issuecomment-5',
    ],
)
def test_each_url_form_reads_the_same_pull_request(github: FakeGitHub, url: str) -> None:
    github.answers = {'a-b/c.d/pulls/12': build_pull_request(), 'a-b/c.d/pulls/12/reviews': []}

    assert '# Fix the parser (#12)' in run_read(None, lambda read: read(url), default_repo='a-b/c.d')


@pytest.mark.parametrize(
    ('remotes', 'repo'),
    [
        ({'origin': 'git@github.com:me/fork.git', 'upstream': 'https://github.com/o/r.git'}, 'o/r'),
        ({'other': 'https://example.com/x/y.git', 'origin': 'https://user:key@github.com/me/fork/'}, 'me/fork'),
        ({'work': 'ssh://git@ssh.github.com:443/me/app.js.git'}, 'me/app.js'),
    ],
)
def test_a_number_uses_the_github_remote_of_the_workspace(
    github: FakeGitHub, tmp_path: Path, remotes: dict[str, str], repo: str
) -> None:
    create_repository(tmp_path, **remotes)
    github.answers = {f'{repo}/issues/12': build_item()}

    assert '# Fix the parser (#12)' in run_read(tmp_path, lambda read: read('issue://12'))


@pytest.mark.parametrize('place', ['no root', 'no remote', 'no git'])
def test_a_number_without_a_repository_tells_the_complete_form(
    github: FakeGitHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    create_repository(tmp_path)
    if place == 'no git':
        monkeypatch.setenv('PATH', str(tmp_path))

    text = run_read(None if place == 'no root' else tmp_path, lambda read: read('pr://12'))

    assert text == (
        'Cannot read `pr://12` (unsupported): The workspace has no GitHub remote. Use `pr://<owner>/<repo>/12`.'
    )
    assert github.requests == []


@pytest.mark.parametrize(
    ('url', 'message'),
    [
        ('pr://o/../12', 'The URL has an unknown form.'),
        ('pr://12/files', 'The URL has an unknown form.'),
        ('issue://o/r/12/diff', 'An issue has no diff.'),
        ('issue://o/r/12', 'It is a pull request. Read `pr://o/r/12`.'),
    ],
)
def test_a_wrong_url_tells_the_right_one(github: FakeGitHub, url: str, message: str) -> None:
    github.answers = {'o/r/issues/12': build_item(pull_request={'url': 'https://api.github.com/x'})}

    assert f'(unsupported): {message}' in run_read(None, lambda read: read(url), default_repo='o/r')


@pytest.mark.parametrize(
    ('answer', 'kind', 'message'),
    [
        (httpx2.Response(401), 'denied', 'HTTP status 401 for `o/r#12`. The token is wrong or expired.'),
        (httpx2.Response(403), 'denied', 'The token has no permission to read it.'),
        (httpx2.Response(404), 'not_found', 'A private repository needs a token that can read it.'),
        (httpx2.Response(406), 'too_large', 'Use `git diff` instead.'),
        (httpx2.Response(500), 'unsupported', 'HTTP status 500 for `o/r#12`.'),
        (httpx2.Response(429), 'denied', 'The rate limit is reached. Try again later.'),
        (httpx2.Response(403, headers={'retry-after': '60'}), 'denied', 'Try again after 60 seconds.'),
        (
            httpx2.Response(403, headers={'x-ratelimit-remaining': '0', 'x-ratelimit-reset': '1798797600'}),
            'denied',
            'The rate limit is reached. Try again after 2027-01-01 10:00 UTC.',
        ),
        (httpx2.ReadTimeout(f'Bearer {TOKEN}'), 'unsupported', 'for `o/r#12` did not complete in time.'),
        (httpx2.ConnectError(f'Bearer {TOKEN}'), 'unsupported', 'for `o/r#12` failed.'),
    ],
)
def test_a_failed_request_tells_the_reason_and_never_the_token(
    github: FakeGitHub, answer: httpx2.Response | httpx2.RequestError, kind: str, message: str
) -> None:
    github.answers = {'o/r/pulls/12': answer}

    text = run_read(None, lambda read: read('pr://o/r/12/diff'), token=f'{TOKEN}\n')

    assert text.startswith(f'Cannot read `pr://o/r/12/diff` ({kind}): ')
    assert text.endswith(message)
    assert TOKEN not in text
    assert github.requests[0].headers['authorization'] == f'Bearer {TOKEN}'


def test_a_redirect_to_another_host_gets_no_token(github: FakeGitHub) -> None:
    moved = httpx2.Response(301, headers={'location': 'https://example.com/repos/o/new/pulls/12'})
    github.answers = {'o/r/pulls/12': moved, 'o/new/pulls/12': httpx2.Response(200, text='diff\n')}

    assert 'diff\n' in run_read(None, lambda read: read('pr://o/r/12/diff'), token=TOKEN)
    assert ['authorization' in request.headers for request in github.requests] == [True, False]


def test_a_read_without_approval_does_not_call_github(github: FakeGitHub) -> None:
    for url in ('pr://o/r/12', 'issue://o/r/12'):
        with pytest.raises(ToolApprovalRequired):
            run_read(None, lambda read, url=url: read(url, approved=False))

    assert github.requests == []
