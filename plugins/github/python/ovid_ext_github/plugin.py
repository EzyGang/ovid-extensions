from importlib.metadata import version
from typing import Literal

from ovid_core.models import BaseModel
from ovid_core.plugins import ScopedPluginRegistrar

from ovid_ext_github.capability import GitHubCapabilityFactory
from ovid_ext_github.config import GitHubSettings


class GitHubPlugin:
    id = 'github'
    api_version: Literal[1] = 1
    config_model: type[BaseModel] | None = GitHubSettings

    @property
    def version(self) -> str:
        return version('ovid-ext-github')

    def register(self, registrar: ScopedPluginRegistrar) -> None:
        registrar.register_capability(GitHubCapabilityFactory())
