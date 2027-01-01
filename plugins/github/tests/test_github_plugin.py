import asyncio
from importlib.metadata import version

import pytest
from github_support import open_read
from ovid_core.errors import PluginError
from ovid_core.plugins import discover_plugins, load_plugin

from ovid_ext_github import plugin


def test_the_github_plugin_is_discovered_through_its_entry_point() -> None:
    entry = discover_plugins().get('github')

    assert entry is not None
    assert (entry.distribution, entry.entry_point, entry.compatible) == (
        'ovid-ext-github',
        'ovid_ext_github:plugin',
        True,
    )
    assert entry.requires_ovid_core == '>=0.3.1'
    assert load_plugin(entry) is plugin
    assert plugin.version == version('ovid-ext-github')


def test_the_instructions_name_both_schemes() -> None:
    async def get_prompt() -> str | None:
        async with open_read(None) as read:
            return read.prompt

    prompt = asyncio.run(get_prompt())

    assert prompt is not None
    assert '- `pr://`: ' in prompt
    assert '- `issue://`: ' in prompt


@pytest.mark.parametrize('repo', ['ovid-core', 'EzyGang/..', 'https://github.com/EzyGang/ovid-core'])
def test_a_default_repository_needs_an_owner_and_a_name(repo: str) -> None:
    async def activate() -> None:
        async with open_read(None, default_repo=repo):
            pass

    with pytest.raises(PluginError, match='default_repo'):
        asyncio.run(activate())
