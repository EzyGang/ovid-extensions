from pathlib import Path
from typing import Literal

from ovid_core.models import BaseModel
from pydantic import Field


class ServerOverride(BaseModel):
    command: str | None = None
    args: tuple[str, ...] | None = None
    disabled: bool = False
    extensions: dict[str, str] | None = None
    root_markers: tuple[str, ...] | None = None
    runs_project_code: bool | None = None
    install_hint: str | None = None


class LspSettings(BaseModel):
    servers: dict[str, ServerOverride] = Field(default_factory=dict)
    trusted_roots: tuple[Path, ...] = ()
    grace_ms: int = Field(default=500, ge=0)
    max_diagnostics_per_file: int = Field(default=20, ge=1)
    min_severity: Literal['error', 'warning'] = 'error'
    idle_stop_seconds: int = Field(default=600, ge=1)

    def is_trusted(self, root: Path) -> bool:
        return any(root.is_relative_to(trusted.expanduser().resolve()) for trusted in self.trusted_roots)
