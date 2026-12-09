from dataclasses import dataclass
from enum import StrEnum


class AppRole(StrEnum):
    ADMINISTRATOR = "administrator"
    MEMBER = "member"
    VIEWER = "viewer"


CLERK_ROLE_MAP = {"org:admin": AppRole.ADMINISTRATOR, "org:member": AppRole.MEMBER, "org:viewer": AppRole.VIEWER}


@dataclass(frozen=True, slots=True)
class AuthContext:
    user_id: str
    organization_id: str
    role: AppRole
    session_id: str | None = None

    @property
    def is_administrator(self) -> bool:
        return self.role is AppRole.ADMINISTRATOR

    @property
    def can_upload(self) -> bool:
        return self.role in {AppRole.ADMINISTRATOR, AppRole.MEMBER}
