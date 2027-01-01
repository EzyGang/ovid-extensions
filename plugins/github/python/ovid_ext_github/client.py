from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx2
from ovid_core.read import ResourceReadError
from pydantic import BaseModel, SecretStr


# A thread with more comments than this is cut, and the text then tells it.
MAX_COMMENTS = 1000


@dataclass(frozen=True, slots=True)
class GitHubClient:
    """Read one repository. `name` is the item in error texts, which never contain the headers of a request."""

    http: httpx2.AsyncClient
    name: str

    async def get_item[Payload: BaseModel](self, path: str, model: type[Payload]) -> Payload:
        return model.model_validate_json((await self._get(path)).content)

    async def get_list[Payload: BaseModel](self, path: str, model: type[Payload]) -> list[Payload]:
        items: list[Payload] = []
        page = 1
        while True:
            response = await self._get(path, params={'per_page': 100, 'page': page})
            items.extend(model.model_validate(entry) for entry in response.json())
            if 'next' not in response.links or len(items) >= MAX_COMMENTS:
                return items
            page += 1

    async def get_diff(self, path: str) -> str:
        return (await self._get(path, accept='application/vnd.github.diff')).text

    async def _get(
        self, path: str, *, params: dict[str, int] | None = None, accept: str = 'application/vnd.github+json'
    ) -> httpx2.Response:
        try:
            response = await self.http.get(path, params=params, headers={'Accept': accept})
        except httpx2.RequestError as error:
            result = 'did not complete in time' if isinstance(error, httpx2.TimeoutException) else 'failed'
            # The text of an upstream error can contain a header with the token.
            raise ResourceReadError('unsupported', f'The request to GitHub for {self.name} {result}.') from None
        if response.is_success:
            return response

        raise _build_error(self.name, response)


@asynccontextmanager
async def open_client(*, repo: str, number: str, token: SecretStr | None) -> AsyncGenerator[GitHubClient]:
    headers = {'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'ovid-ext-github'}
    if token is not None:
        headers['Authorization'] = f'Bearer {token.get_secret_value().strip()}'

    # GitHub answers with a redirect for a repository with a new name.
    async with httpx2.AsyncClient(
        base_url=f'https://api.github.com/repos/{repo}/', headers=headers, timeout=30, follow_redirects=True
    ) as http:
        yield GitHubClient(http=http, name=f'`{repo}#{number}`')


def _build_error(name: str, response: httpx2.Response) -> ResourceReadError:
    status = response.status_code
    message = f'GitHub answered with the HTTP status {status} for {name}.'
    if status == 429 or response.headers.get('x-ratelimit-remaining') == '0' or 'retry-after' in response.headers:
        return ResourceReadError('denied', f'{message} The rate limit is reached. {_describe_wait(response.headers)}')
    if status == 401:
        return ResourceReadError('denied', f'{message} The token is wrong or expired.')
    if status == 403:
        return ResourceReadError('denied', f'{message} The token has no permission to read it.')
    if status in (404, 410):
        return ResourceReadError('not_found', f'{message} A private repository needs a token that can read it.')
    if status == 406:
        return ResourceReadError('too_large', f'{message} The diff is too large for GitHub. Use `git diff` instead.')

    return ResourceReadError('unsupported', message)


def _describe_wait(headers: httpx2.Headers) -> str:
    if 'retry-after' in headers:
        return f'Try again after {headers["retry-after"]} seconds.'
    if 'x-ratelimit-reset' in headers:
        return f'Try again after {datetime.fromtimestamp(int(headers["x-ratelimit-reset"]), UTC):%Y-%m-%d %H:%M} UTC.'

    return 'Try again later.'
