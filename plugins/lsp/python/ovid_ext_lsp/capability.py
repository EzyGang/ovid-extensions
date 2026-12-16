from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from ovid_core.capabilities.base import BaseCapability, CapabilityContributions
from ovid_core.plugins import PluginActivationContext, ServiceCapability
from ovid_core.services import AgentServiceKey, AgentServiceRef, AgentServiceRequirement

from ovid_ext_lsp.config import LspSettings
from ovid_ext_lsp.hook import DiagnosticsHook, FileState
from ovid_ext_lsp.manager import ServerManager


class WorkspaceRoot(Protocol):
    # The plugin reads only the root of the `ovid_native.workspace` service, so it does not import `ovid-native`.
    @property
    def root(self) -> Path | None: ...


WORKSPACE_REF: AgentServiceRef[WorkspaceRoot] = AgentServiceRef(
    key=AgentServiceKey(id='ovid_native.workspace', api_version=10)
)


@dataclass(frozen=True, slots=True, kw_only=True)
class LspCapability[Deps](ServiceCapability[Deps, WorkspaceRoot]):
    manager: ServerManager
    settings: LspSettings
    states: defaultdict[Path, FileState]

    def _get_service_ref(self) -> AgentServiceRef[WorkspaceRoot]:
        return WORKSPACE_REF

    def _get_required_features(self) -> frozenset[str]:
        return frozenset()

    def _contribute(self, service: WorkspaceRoot, /) -> CapabilityContributions[Deps]:
        root = service.root
        if root is None:
            return CapabilityContributions()

        file_root = root.resolve()
        hook = DiagnosticsHook[Deps](
            manager=self.manager, settings=self.settings, root=file_root, state=self.states[file_root]
        )
        # The hook must see the edit tools of every capability, and this capability has no tools of its own.
        return CapabilityContributions(agent_hooks=(hook,))


@dataclass(frozen=True, slots=True)
class LspCapabilityFactory:
    manager: ServerManager
    states: defaultdict[Path, FileState]
    id: str = 'lsp.diagnostics'
    requirements: tuple[AgentServiceRequirement, ...] = (
        AgentServiceRequirement(service_id=WORKSPACE_REF.key.id, api_version=WORKSPACE_REF.key.api_version),
    )

    def create(self, *, context: PluginActivationContext) -> BaseCapability[Any]:
        return LspCapability[Any](
            id=self.id,
            manager=self.manager,
            settings=LspSettings.model_validate(context.configuration),
            states=self.states,
        )
