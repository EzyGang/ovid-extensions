from ovid_core.models import BaseModel
from pydantic import Field, SecretStr


# An owner and a repository name, for example `EzyGang/ovid-core`. A name of dots only is no repository.
REPOSITORY = r'[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9_.-]*[A-Za-z0-9_-][A-Za-z0-9_.-]*'


class GitHubSettings(BaseModel):
    """The API address is no setting, because settings of a project could then send the token to another host."""

    token: SecretStr | None = None
    default_repo: str | None = Field(default=None, pattern=f'^{REPOSITORY}$')
