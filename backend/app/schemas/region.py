import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegionCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=160)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_-]+", normalized):
            raise ValueError("Code may contain only letters, digits, underscores, and hyphens")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()


class RegionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    is_active: bool


class DistrictCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    name: str = Field(min_length=2, max_length=160)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not re.fullmatch(r"[A-Z0-9_-]+", normalized):
            raise ValueError("Code may contain only letters, digits, underscores, and hyphens")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()


class DistrictRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    region_id: UUID
    code: str
    name: str
    is_active: bool


class AdministrativeDistrictCatalog(BaseModel):
    code: str
    name: str
    boundary: dict


class AdministrativeRegionCatalog(BaseModel):
    code: str
    name: str
    districts: list[AdministrativeDistrictCatalog]