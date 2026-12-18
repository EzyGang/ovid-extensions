from collections import defaultdict
from importlib.metadata import version
from typing import Literal

from ovid_core.models import BaseModel
from ovid_core.plugins import ScopedPluginRegistrar

from ovid_ext_lsp.capability import LspCapabilityFactory
from ovid_ext_lsp.config import LspSettings
from ovid_ext_lsp.hook import FileState
from ovid_ext_lsp.manager import ServerManager
from ovid_ext_lsp.registry import ServerRegistry


class LspPlugin:
    id = 'lsp'
    api_version: Literal[1] = 1
    config_model: type[BaseModel] | None = LspSettings

    @property
    def version(self) -> str:
        return version('ovid-ext-lsp')

    def register(self, registrar: ScopedPluginRegistrar) -> None:
        manager = ServerManager(ServerRegistry.from_package())
        registrar.register_capability(LspCapabilityFactory(manager=manager, states=defaultdict(FileState)))
        registrar.register_shutdown_callback(manager.stop_all)
