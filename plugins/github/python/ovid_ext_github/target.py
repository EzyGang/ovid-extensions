import asyncio
import re
from dataclasses import dataclass
from pathlib import Path

from ovid_core.read import ResourceReadError

from ovid_ext_github.config import REPOSITORY


_SHORT = re.compile(rf'(?:(?P<repo>{REPOSITORY})/)?(?P<number>[1-9][0-9]*)(?P<diff>/diff)?')
# A link can point to a tab or to one comment of the item.
_LINK = re.compile(
    rf'(?:https?://)?(?:www\.)?github\.com/(?P<repo>{REPOSITORY})/(?:pull|issues)/(?P<number>[1-9][0-9]*)'
    r'(?P<diff>/diff)?(?:[/?#].*)?',
    re.IGNORECASE,
)
_REMOTE = re.compile(rf'(?:.*[@/.])?github\.com(?::[0-9]+)?[:/]({REPOSITORY})', re.IGNORECASE)


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubTarget:
    repo: str
    number: str
    diff: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class TargetResolver:
    """Find the item of a URL. A URL without a repository uses the setting, then the Git remote of the workspace."""

    default_repo: str | None
    root: Path | None

    async def resolve(self, url: str) -> GitHubTarget:
        scheme, _, rest = url.partition('://')
        match = _LINK.fullmatch(rest) or _SHORT.fullmatch(rest)
        if match is None:
            forms = f'`{scheme}://12`, `{scheme}://<owner>/<repo>/12` or `{scheme}://<GitHub URL>`'
            raise ResourceReadError('unsupported', f'The URL has an unknown form. Use {forms}.')

        repo = match['repo'] or self.default_repo or await self._find_workspace_repo()
        if repo is None:
            message = f'The workspace has no GitHub remote. Use `{scheme}://<owner>/<repo>/{match["number"]}`.'
            raise ResourceReadError('unsupported', message)

        return GitHubTarget(repo=repo, number=match['number'], diff=match['diff'] is not None)

    async def _find_workspace_repo(self) -> str | None:
        if self.root is None:
            return None

        try:
            process = await asyncio.create_subprocess_exec(
                'git',
                'remote',
                '-v',
                cwd=self.root,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except OSError:
            return None
        output, _ = await process.communicate()

        remotes: dict[str, str] = {}
        for line in output.decode(errors='replace').splitlines():
            name, _, address = line.partition('\t')
            match = _REMOTE.fullmatch(address.partition(' (fetch)')[0].removesuffix('/').removesuffix('.git'))
            if match is not None:
                remotes.setdefault(name, match[1])
        # In the clone of a fork, `upstream` is the repository that has the pull requests.
        return remotes.get('upstream') or remotes.get('origin') or next(iter(remotes.values()), None)
