from dataclasses import dataclass
from typing import Any

from ovid_core.read import Resource, ResourceLimits, ResourceReadError, ResourceRequest, ResourceSpec
from ovid_core.tools.base import ToolExecutionContext
from pydantic import SecretStr

from ovid_ext_github.client import GitHubClient, open_client
from ovid_ext_github.models import Comment, Item, PullRequest, Review, ReviewComment
from ovid_ext_github.render import render_issue, render_pull_request
from ovid_ext_github.target import TargetResolver


@dataclass(frozen=True, slots=True, kw_only=True)
class PullRequestSchemeHandler:
    """The router selects the line window, because each text here is complete."""

    resolver: TargetResolver
    token: SecretStr | None
    id: str = 'github.pr'
    scheme: str = 'pr'
    spec: ResourceSpec = ResourceSpec(backing='remote', selectors='lines')

    def get_prompt_doc(self) -> str:
        return (
            '`pr://12` reads pull request 12 of the GitHub repository of the workspace with its reviews and comments, '
            'and `pr://12/diff` reads its diff. '
            'For another repository, use `pr://<owner>/<repo>/12` or `pr://<GitHub URL>`.'
        )

    async def resolve(
        self, url: str, request: ResourceRequest, limits: ResourceLimits, context: ToolExecutionContext[Any]
    ) -> Resource:
        del request, limits, context
        target = await self.resolver.resolve(url)
        path = f'pulls/{target.number}'
        async with open_client(repo=target.repo, number=target.number, token=self.token) as client:
            if target.diff:
                return Resource(text=await client.get_diff(path), content_type='text/x-diff')

            pull = await client.get_item(path, PullRequest)
            text = render_pull_request(
                pull,
                diff_url=f'pr://{target.repo}/{target.number}/diff',
                comments=await _get_comments(client, pull),
                reviews=await client.get_list(f'{path}/reviews', Review),
                review_comments=await client.get_list(f'{path}/comments', ReviewComment)
                if pull.review_comments
                else [],
            )
            return Resource(text=text, content_type='text/markdown')


@dataclass(frozen=True, slots=True, kw_only=True)
class IssueSchemeHandler:
    resolver: TargetResolver
    token: SecretStr | None
    id: str = 'github.issue'
    scheme: str = 'issue'
    spec: ResourceSpec = ResourceSpec(backing='remote', selectors='lines')

    def get_prompt_doc(self) -> str:
        return (
            '`issue://12` reads issue 12 of the GitHub repository of the workspace with its comments. '
            'For another repository, use `issue://<owner>/<repo>/12` or `issue://<GitHub URL>`.'
        )

    async def resolve(
        self, url: str, request: ResourceRequest, limits: ResourceLimits, context: ToolExecutionContext[Any]
    ) -> Resource:
        del request, limits, context
        target = await self.resolver.resolve(url)
        if target.diff:
            raise ResourceReadError('unsupported', 'An issue has no diff. Only a `pr://` URL can end with `/diff`.')

        async with open_client(repo=target.repo, number=target.number, token=self.token) as client:
            issue = await client.get_item(f'issues/{target.number}', Item)
            if issue.pull_request is not None:
                message = f'It is a pull request. Read `pr://{target.repo}/{target.number}`.'
                raise ResourceReadError('unsupported', message)

            text = render_issue(issue, comments=await _get_comments(client, issue))
            return Resource(text=text, content_type='text/markdown')


async def _get_comments(client: GitHubClient, item: Item) -> list[Comment]:
    # Without a token, GitHub allows only 60 requests in one hour.
    if item.comments == 0:
        return []

    return await client.get_list(f'issues/{item.number}/comments', Comment)
