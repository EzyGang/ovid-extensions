from collections.abc import Sequence
from datetime import datetime

from ovid_ext_github.client import MAX_COMMENTS
from ovid_ext_github.models import Comment, Item, PullRequest, Review, ReviewComment, User


def render_issue(issue: Item, *, comments: Sequence[Comment]) -> str:
    reason = f' ({issue.state_reason})' if issue.state_reason is not None else ''
    return _join(
        _render_header(issue, f'{issue.state}{reason}'),
        _render_description(issue),
        *_render_conversation(issue, comments, ()),
    )


def render_pull_request(
    pull: PullRequest,
    *,
    diff_url: str,
    comments: Sequence[Comment],
    reviews: Sequence[Review],
    review_comments: Sequence[ReviewComment],
) -> str:
    state = 'merged' if pull.merged else f'{pull.state} (draft)' if pull.draft else pull.state
    return _join(
        _render_header(pull, state),
        f'Branches: {pull.head.label} -> {pull.base.label}\n'
        f'Changes: +{pull.additions} -{pull.deletions} in {pull.changed_files} files. Read the diff with `{diff_url}`.',
        _render_description(pull),
        *_render_conversation(pull, comments, reviews),
        *_render_threads(pull, review_comments),
    )


def _render_header(item: Item, state: str) -> str:
    labels = ', '.join(label.name for label in item.labels) or 'none'
    return (
        f'# {item.title} (#{item.number})\n\n'
        f'URL: {item.html_url}\n'
        f'State: {state}\n'
        f'Author: {_format_user(item.user)}\n'
        f'Created: {_format_time(item.created_at)}\n'
        f'Updated: {_format_time(item.updated_at)}\n'
        f'Labels: {labels}'
    )


def _render_description(item: Item) -> str:
    return f'## Description\n\n{_format_body(item.body)}'


def _render_conversation(item: Item, comments: Sequence[Comment], reviews: Sequence[Review]) -> list[str]:
    entries = [(comment.created_at, comment.user, 'commented', comment.body) for comment in comments]
    for review in reviews:
        # A review without a text only groups its comments on the code, unless it is a verdict.
        if review.submitted_at is not None and (review.body or review.state != 'COMMENTED'):
            action = f'reviewed: {review.state.lower().replace("_", " ")}'
            entries.append((review.submitted_at, review.user, action, review.body))
    if not entries:
        return []

    entries.sort(key=lambda entry: entry[0])
    return [
        f'## Comments{_describe_cut(len(comments), item.comments)}',
        *(
            f'### {_format_user(user)} {action} ({_format_time(time)})\n\n{_format_body(body)}'
            for time, user, action, body in entries
        ),
    ]


def _render_threads(pull: PullRequest, comments: Sequence[ReviewComment]) -> list[str]:
    threads: dict[int, list[ReviewComment]] = {}
    for comment in comments:
        threads.setdefault(comment.in_reply_to_id or comment.id, []).append(comment)
    if not threads:
        return []

    return [
        f'## Comments on the code{_describe_cut(len(comments), pull.review_comments)}',
        *(_render_thread(thread) for thread in threads.values()),
    ]


def _render_thread(thread: Sequence[ReviewComment]) -> str:
    first = thread[0]
    place = first.path
    if first.line is not None:
        place = f'{first.path}:{first.line}'
    elif first.original_line is not None:
        place = f'{first.path} (outdated, line {first.original_line} of an earlier version)'
    code = '\n'.join(first.diff_hunk.splitlines()[-4:])
    return _join(
        f'### {place}',
        *((f'````diff\n{code}\n````',) if code else ()),
        *(
            f'{_format_user(comment.user)} ({_format_time(comment.created_at)}):\n\n{_format_body(comment.body)}'
            for comment in thread
        ),
    )


def _join(*blocks: str) -> str:
    return '\n\n'.join(blocks)


def _describe_cut(shown: int, total: int) -> str:
    # GitHub also counts comments that it does not show, so a small difference is no cut.
    return f' (the first {shown} of {total})' if MAX_COMMENTS <= shown < total else ''


def _format_user(user: User | None) -> str:
    return 'a deleted user' if user is None else f'@{user.login}'


def _format_time(time: datetime) -> str:
    return f'{time:%Y-%m-%d %H:%M} UTC'


def _format_body(body: str | None) -> str:
    return (body or '').replace('\r\n', '\n').strip() or '(no text)'
