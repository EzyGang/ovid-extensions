from ovid_core.models import BaseModel
from pydantic import AwareDatetime, ConfigDict


class _Payload(BaseModel):
    """Keep only the named fields of a GitHub answer, which has many more."""

    model_config = ConfigDict(extra='ignore')


class User(_Payload):
    login: str


class Label(_Payload):
    name: str


class Branch(_Payload):
    label: str


class Item(_Payload):
    """GitHub gives no `user` for a deleted account."""

    title: str
    number: int
    html_url: str
    state: str
    state_reason: str | None = None
    user: User | None
    body: str | None
    labels: tuple[Label, ...]
    created_at: AwareDatetime
    updated_at: AwareDatetime
    comments: int
    pull_request: dict[str, str | None] | None = None


class PullRequest(Item):
    draft: bool
    merged: bool
    head: Branch
    base: Branch
    changed_files: int
    additions: int
    deletions: int
    review_comments: int


class Comment(_Payload):
    user: User | None
    body: str | None
    created_at: AwareDatetime


class Review(_Payload):
    """A review that its author did not send yet has no `submitted_at`."""

    user: User | None
    body: str | None
    state: str
    submitted_at: AwareDatetime | None = None


class ReviewComment(Comment):
    """`line` is missing when a later commit changed the code, and for a comment on the whole file."""

    id: int
    path: str
    line: int | None = None
    original_line: int | None = None
    diff_hunk: str
    in_reply_to_id: int | None = None
