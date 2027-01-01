from dataclasses import dataclass
from typing import Any

from ovid_core.capabilities.base import BaseCapability, CapabilityContributions
from ovid_core.plugins import PluginActivationContext, ServiceCapability
from ovid_core.services import AgentServiceRef, AgentServiceRequirement
from ovid_core.workspace_root import WORKSPACE_ROOT_SERVICE_KEY, WorkspaceRoot

from ovid_ext_github.config import GitHubSettings
from ovid_ext_github.handlers import IssueSchemeHandler, PullRequestSchemeHandler
from ovid_ext_github.target import TargetResolver


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubCapability[Deps](ServiceCapability[Deps, WorkspaceRoot]):
    settings: GitHubSettings

    def _get_service_ref(self) -> AgentServiceRef[WorkspaceRoot]:
        return AgentServiceRef(key=WORKSPACE_ROOT_SERVICE_KEY)

    def _get_required_features(self) -> frozenset[str]:
        return frozenset()

    def _contribute(self, service: WorkspaceRoot, /) -> CapabilityContributions[Deps]:
        resolver = TargetResolver(default_repo=self.settings.default_repo, root=service.root)
        token = self.settings.token
        return CapabilityContributions(
            resource_schemes=(
                PullRequestSchemeHandler(resolver=resolver, token=token),
                IssueSchemeHandler(resolver=resolver, token=token),
            )
        )


@dataclass(frozen=True, slots=True)
class GitHubCapabilityFactory:
    id: str = 'github.read'
    requirements: tuple[AgentServiceRequirement, ...] = (
        AgentServiceRequirement(
            service_id=WORKSPACE_ROOT_SERVICE_KEY.id, api_version=WORKSPACE_ROOT_SERVICE_KEY.api_version
        ),
    )

    def create(self, *, context: PluginActivationContext) -> BaseCapability[Any]:
        return GitHubCapability[Any](id=self.id, settings=GitHubSettings.model_validate(context.configuration))
