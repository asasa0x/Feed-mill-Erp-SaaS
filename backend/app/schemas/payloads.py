from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.security.sanitize import sanitize_code, sanitize_text


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterOrganizationSchema(StrictModel):
    organization_name: str = Field(min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    registration_number: str | None = Field(default=None, max_length=100)
    tax_id: str | None = Field(default=None, max_length=100)
    contact_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    country: str = Field(default="Pakistan", max_length=80)
    currency: str = Field(default="PKR", max_length=10)
    timezone: str = Field(default="Asia/Karachi", max_length=64)

    owner_full_name: str = Field(min_length=2, max_length=160)
    owner_email: EmailStr
    owner_phone: str | None = Field(default=None, max_length=50)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("organization_name", "legal_name", "registration_number", "tax_id", "contact_phone", "address", "country", "owner_full_name", "owner_phone", mode="before")
    @classmethod
    def _clean_text(cls, v: Any) -> Any:
        if isinstance(v, str):
            return sanitize_text(v)
        return v

    @field_validator("password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one letter and one number.")
        return v


class LoginSchema(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    use_cookie: bool = False


class ForgotPasswordSchema(StrictModel):
    email: EmailStr
    redirect_url: str | None = Field(default=None, max_length=300)


class ResetPasswordSchema(StrictModel):
    token: str = Field(min_length=10, max_length=2048)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one letter and one number.")
        return v


class UpdateOwnProfileSchema(StrictModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)

    @field_validator("full_name", "phone", "job_title", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


class UpdateOrganizationSchema(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    registration_number: str | None = Field(default=None, max_length=100)
    tax_id: str | None = Field(default=None, max_length=100)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=500)
    country: str | None = Field(default=None, max_length=80)
    currency: str | None = Field(default=None, max_length=10)
    timezone: str | None = Field(default=None, max_length=64)
    status: str | None = Field(default=None)
    settings: dict[str, Any] | None = None

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v: str | None) -> str | None:
        if v is not None and v not in {"active", "suspended", "inactive"}:
            raise ValueError("Status must be one of: active, suspended, inactive.")
        return v

    @field_validator("name", "legal_name", "registration_number", "tax_id", "contact_phone", "address", "country", "currency", "timezone", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


class CreateDistrictSchema(StrictModel):
    name: str = Field(min_length=2, max_length=140)
    code: str = Field(min_length=2, max_length=40)
    region: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)

    @field_validator("name", "region", "description", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str:
        cleaned = sanitize_code(str(v or ""))
        if len(cleaned) < 2:
            raise ValueError("District code must have at least 2 alphanumeric characters.")
        return cleaned


class UpdateDistrictSchema(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    code: str | None = Field(default=None, min_length=2, max_length=40)
    region: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @field_validator("name", "region", "description", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_code(str(v))
        if len(cleaned) < 2:
            raise ValueError("District code must have at least 2 alphanumeric characters.")
        return cleaned


class CreateBranchSchema(StrictModel):
    district_id: UUID
    name: str = Field(min_length=2, max_length=160)
    code: str = Field(min_length=2, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    branch_type: str = Field(default="mill_branch")

    @field_validator("branch_type")
    @classmethod
    def _valid_type(cls, v: str) -> str:
        allowed = {"mill_branch", "warehouse", "distribution_depot", "head_office"}
        if v not in allowed:
            raise ValueError(f"branch_type must be one of: {', '.join(sorted(allowed))}")
        return v

    @field_validator("name", "address", "phone", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str:
        cleaned = sanitize_code(str(v or ""))
        if len(cleaned) < 2:
            raise ValueError("Branch code must have at least 2 alphanumeric characters.")
        return cleaned


class UpdateBranchSchema(StrictModel):
    district_id: UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    code: str | None = Field(default=None, min_length=2, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=50)
    email: EmailStr | None = None
    branch_type: str | None = None
    is_active: bool | None = None

    @field_validator("branch_type")
    @classmethod
    def _valid_type(cls, v: str | None) -> str | None:
        if v is None:
            return None
        allowed = {"mill_branch", "warehouse", "distribution_depot", "head_office"}
        if v not in allowed:
            raise ValueError(f"branch_type must be one of: {', '.join(sorted(allowed))}")
        return v

    @field_validator("name", "address", "phone", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("code", mode="before")
    @classmethod
    def _clean_code(cls, v: Any) -> str | None:
        if v is None:
            return None
        cleaned = sanitize_code(str(v))
        if len(cleaned) < 2:
            raise ValueError("Branch code must have at least 2 alphanumeric characters.")
        return cleaned


class CreateUserSchema(StrictModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)
    role_code: str = Field(min_length=2, max_length=64)
    district_id: UUID | None = None
    branch_ids: list[UUID] = Field(default_factory=list)

    @field_validator("full_name", "phone", "job_title", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v

    @field_validator("password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one letter and one number.")
        return v


class UpdateUserSchema(StrictModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=50)
    job_title: str | None = Field(default=None, max_length=120)
    role_code: str | None = Field(default=None, min_length=2, max_length=64)
    district_id: UUID | None = None
    is_active: bool | None = None

    @field_validator("full_name", "phone", "job_title", mode="before")
    @classmethod
    def _clean(cls, v: Any) -> Any:
        return sanitize_text(v) if isinstance(v, str) else v


class AssignBranchesSchema(StrictModel):
    branch_ids: list[UUID] = Field(min_length=0, max_length=100)
    primary_branch_id: UUID | None = None


class UpdateRolePermissionsSchema(StrictModel):
    permission_codes: list[str] = Field(min_length=0, max_length=100)
