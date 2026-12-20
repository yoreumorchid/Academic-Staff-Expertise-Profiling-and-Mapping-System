"""Pydantic v2 request and response schemas.

Schemas are grouped by use case to make the mapping between the spec
matrix and the wire contract auditable.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.security import is_valid_orcid
from app.db.models import (
    AcademicBackgroundCategory,
    AccountStatus,
    BenchmarkType,
    NotificationKind,
    PortfolioType,
    SpecificationType,
    SyncJobStatus,
    SyncTrigger,
    UserRole,
)


# Shared validation primitives (UM Email, password complexity, department).


UM_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@(um\.edu\.my|siswa\.um\.edu\.my)$")
# 8-16 chars: at least one lower, upper, digit and special.
PASSWORD_PATTERN = re.compile(
    r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)"
    r"(?=.*[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>/?`~])"
    r".{8,16}$"
)
DEPARTMENT_PATTERN = re.compile(r"^(?=.*[A-Za-z]).{2,100}$")
PHONE_NUMBER_PATTERN = re.compile(r"^\+?[0-9][0-9 ()-]{6,30}[0-9]$")


def _validate_um_email(value: str) -> str:
    v = value.strip().lower()
    if not UM_EMAIL_PATTERN.match(v):
        raise ValueError("UM Email must end with @um.edu.my")
    return v


def _validate_password(value: str) -> str:
    if not PASSWORD_PATTERN.match(value):
        raise ValueError(
            "Password must be 8-16 characters and include upper case, "
            "lower case, a digit, and a special character."
        )
    return value


def _validate_department(value: Optional[str]) -> Optional[str]:
    if value is None:
        return value
    v = value.strip()
    if not DEPARTMENT_PATTERN.match(v):
        raise ValueError(
            "Department must be 2-100 characters and contain alphabetic characters."
        )
    return v


def _validate_phone_number(value: Optional[str]) -> Optional[str]:
    if value is None:
        return value
    v = " ".join(value.split())
    if not PHONE_NUMBER_PATTERN.fullmatch(v):
        raise ValueError(
            "Phone number must contain 8-32 characters using digits, spaces, "
            "parentheses, hyphens, and an optional leading +."
        )
    return v


def _normalize_full_name(value: str) -> str:
    v = " ".join(value.split())  # collapse interior whitespace
    if not (1 <= len(v) <= 161):  # 80+1+80
        raise ValueError("Full name must be 1-161 characters.")
    return v.upper()


class _ORM(BaseModel):
    """Shared base enabling SQLAlchemy ORM conversion."""

    model_config = ConfigDict(from_attributes=True)



# UC-1 — registration



class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: UserRole
    department: Optional[str] = Field(default=None, max_length=255)
    phone_number: Optional[str] = Field(default=None, max_length=32)
    orcid_id: Optional[str] = Field(default=None, min_length=19, max_length=19)
    portfolio: Optional[PortfolioType] = None

    @field_validator("full_name")
    @classmethod
    def _check_full_name(cls, v: str) -> str:
        return _normalize_full_name(v)

    @field_validator("email")
    @classmethod
    def _check_email(cls, v: str) -> str:
        return _validate_um_email(v)

    @field_validator("password")
    @classmethod
    def _check_password(cls, v: str) -> str:
        return _validate_password(v)

    @field_validator("department")
    @classmethod
    def _check_department(cls, v: Optional[str]) -> Optional[str]:
        return _validate_department(v)

    @field_validator("phone_number")
    @classmethod
    def _check_phone_number(cls, v: Optional[str]) -> Optional[str]:
        return _validate_phone_number(v)

    @field_validator("orcid_id")
    @classmethod
    def _check_orcid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not is_valid_orcid(v):
            raise ValueError("ORCID ID must match 0000-0000-0000-000X format.")
        return v

    @model_validator(mode="after")
    def _check_role_inputs(self) -> "RegisterRequest":
        # UC-1 Step 4.1: Academic Staff MUST provide ORCID + department.
        if self.role == UserRole.ACADEMIC_STAFF:
            if not self.orcid_id:
                raise ValueError("Academic Staff registration requires an ORCID ID.")
            if not self.department:
                raise ValueError("Academic Staff registration requires a department.")
            if not self.phone_number:
                raise ValueError("Academic Staff registration requires a phone number.")
        # UC-1 Step 4.2: Faculty Administrator MUST select a portfolio.
        if self.role == UserRole.FACULTY_ADMINISTRATOR and self.portfolio is None:
            raise ValueError("Faculty Administrator registration requires a portfolio.")
        # Dual role: when an admin provides ORCID, department is mandatory.
        if (
            self.role == UserRole.FACULTY_ADMINISTRATOR
            and self.orcid_id
            and (not self.department or not self.phone_number)
        ):
            raise ValueError(
                "Department and phone number are required when providing an ORCID as a Faculty Administrator."
            )
        return self


class RegisterResponse(_ORM):
    id: UUID
    email: EmailStr
    status: AccountStatus
    role: UserRole
    is_dual_role: bool



# UC-2 — authorize registration



class PendingRegistrationOut(_ORM):
    id: UUID
    full_name: str
    email: EmailStr
    role: UserRole
    department: Optional[str]
    phone_number: Optional[str]
    portfolios: List["PortfolioOut"]
    orcid_id: Optional[str] = None
    created_at: datetime


class AuthorizeRequest(BaseModel):
    approve: bool



# UC-3 — login



class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "CurrentUserOut"
    sync_job_id: Optional[UUID] = None



# UC-4 — reset password



class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, v: str) -> str:
        return _validate_password(v)

    @model_validator(mode="after")
    def _match(self) -> "ResetPasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Password confirmation does not match.")
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, v: str) -> str:
        return _validate_password(v)

    @model_validator(mode="after")
    def _match(self) -> "ChangePasswordRequest":
        if self.new_password != self.confirm_password:
            raise ValueError("Password confirmation does not match.")
        return self



# UC-6 — current user / portfolios



class PortfolioOut(_ORM):
    portfolio_type: PortfolioType


class CurrentUserOut(_ORM):
    id: UUID
    full_name: str
    email: EmailStr
    role: UserRole
    status: AccountStatus
    department: Optional[str]
    phone_number: Optional[str]
    is_dual_role: bool
    portfolios: List[PortfolioOut]
    orcid_id: Optional[str] = None



# UC-10 — academic background



class AcademicBackgroundBase(BaseModel):
    category: AcademicBackgroundCategory
    title: str = Field(min_length=1, max_length=255)
    organization: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    @model_validator(mode="after")
    def _chronology(self) -> "AcademicBackgroundBase":
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.end_date < self.start_date
        ):
            raise ValueError("end_date must be on or after start_date.")
        return self


class AcademicBackgroundCreate(AcademicBackgroundBase):
    pass


class AcademicBackgroundUpdate(AcademicBackgroundBase):
    pass


class AcademicBackgroundOut(_ORM, AcademicBackgroundBase):
    id: UUID



# UC-9 — supplement abstract



class SupplementAbstractRequest(BaseModel):
    abstract_text: str = Field(min_length=200, max_length=20_000)



# UC-11 — expertise tags



class ExpertiseTagOut(_ORM):
    id: UUID
    canonical_label: str
    parent_label: Optional[str]
    domain: Optional[str]


class TagPublicationOut(BaseModel):
    id: UUID
    doi: str
    title: Optional[str]
    venue: Optional[str] = None
    openalex_id: Optional[str] = None
    publication_year: Optional[int]
    source_phrases: List[str]
    excerpts: List[str]
    is_current: bool


class PublicationTagOut(BaseModel):
    tag: ExpertiseTagOut
    source_phrases: List[str]
    excerpts: List[str]
    is_current: bool
    in_profile: bool


class UserExpertiseTagOut(_ORM):
    id: UUID
    tag: ExpertiseTagOut
    source: str
    validated: bool
    publications: List[TagPublicationOut] = Field(default_factory=list)


class RefineTagsRequest(BaseModel):
    remove_tag_ids: List[UUID] = Field(default_factory=list)
    validate_tag_ids: List[UUID] = Field(default_factory=list)
    add_labels: List[str] = Field(default_factory=list)



# UC-12 — sync job



class SyncJobOut(_ORM):
    id: UUID
    nlp_only: bool = False
    trigger: SyncTrigger
    status: SyncJobStatus
    progress_stage: str
    publications_added: int
    tags_added: int
    abstracts_processed: int = 0
    abstracts_pending: int = 0
    started_at: Optional[datetime]
    finished_at: Optional[datetime]
    error_message: Optional[str]


class SyncStatusOut(BaseModel):
    """Latest sync state; ``active`` distinguishes in-progress jobs."""

    active: bool
    job_id: Optional[UUID] = None
    status: Optional[SyncJobStatus] = None
    progress_stage: Optional[str] = None
    trigger: Optional[SyncTrigger] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    publications_added: int = 0
    tags_added: int = 0
    abstracts_processed: int = 0
    abstracts_pending: int = 0
    error_message: Optional[str] = None



# UC-13 / UC-14 — spec ingestion and mapping



class SpecIngestRequest(BaseModel):
    spec_type: SpecificationType
    title: str = Field(min_length=1, max_length=255)
    raw_text: str = Field(min_length=80)


class DocumentPreviewSection(BaseModel):
    id: str
    filename: str
    section: str
    excerpt: str
    included_by_default: bool
    token_count: int
    excluded_reason: Optional[str] = None


class DocumentPreviewOut(BaseModel):
    sections: List[DocumentPreviewSection]
    warnings: List[str]
    appears_single_course: bool
    embedding_model: str
    chunk_max_tokens: int
    overlap_tokens: int
    max_source_tokens: int
    max_chunks: int
    warning_source_tokens: int


class MappingReportEntryOut(_ORM):
    user_id: UUID
    rank: int
    cosine_score: float
    spreading_score: float
    combined_score: float


class MappingReportOut(_ORM):
    id: UUID
    spec_id: UUID
    spec_title: str
    spec_text: str
    summary: Optional[str]
    entries: List[MappingReportEntryOut]



# UC-15 / UC-16 / UC-17 — benchmarking



class BenchmarkWhiteSpaceOut(_ORM):
    domain_label: str
    displacement_score: Optional[float]
    recommendation: Optional[str]
    peer_filename: Optional[str] = None
    detected_section: Optional[str] = None
    source_excerpt: Optional[str] = None
    nearest_staff_id: Optional[UUID] = None
    nearest_staff_name: Optional[str] = None
    nearest_cluster_label: Optional[str] = None
    nearest_cluster_distance: Optional[float] = None
    coverage_classification: Optional[str] = None
    review_status: Optional[str] = None
    external_source_id: Optional[str] = None
    external_subfield: Optional[str] = None
    external_works_count: Optional[int] = None
    external_updated_date: Optional[str] = None


class BenchmarkRunOut(_ORM):
    id: UUID
    benchmark_type: BenchmarkType
    created_at: datetime
    narrative: Optional[str]
    source_payload: Optional[dict]
    visualization_payload: Optional[dict]
    white_spaces: List[BenchmarkWhiteSpaceOut]


class BenchmarkRunSummaryOut(_ORM):
    id: UUID
    benchmark_type: BenchmarkType
    created_at: datetime
    item_count: int


class BenchmarkHistoryOut(BaseModel):
    global_runs: List[BenchmarkRunSummaryOut]
    peer_runs: List[BenchmarkRunSummaryOut]
    global_daily_limit: int
    global_runs_today: int
    daily_timezone: str



# UC-18 — portfolio snapshot export



class ExportSnapshotRequest(BaseModel):
    include_tag_ids: List[UUID] = Field(default_factory=list)
    include_publication_ids: List[UUID] = Field(default_factory=list)
    include_background_ids: List[UUID] = Field(default_factory=list)
    format: str = Field(default="pdf", pattern="^(pdf|docx)$")
    use_defaults: bool = False

    @model_validator(mode="after")
    def _non_empty(self) -> "ExportSnapshotRequest":
        if not self.use_defaults and not (
            self.include_tag_ids or self.include_publication_ids or self.include_background_ids
        ):
            raise ValueError(
                "Select at least one data point or enable use_defaults (UC-18 exception)."
            )
        return self



# UC-7 — staff directory & search



class StaffDirectoryEntry(_ORM):
    id: UUID
    full_name: str
    email: EmailStr
    department: Optional[str]
    phone_number: Optional[str]
    tag_labels: List[str]
    has_exportable_data: bool


class StaffDirectoryPage(BaseModel):
    items: List[StaffDirectoryEntry]
    total: int
    department_count: int
    tagged_count: int
    page: int
    page_size: int
    total_pages: int


class StaffProfileDetail(StaffDirectoryEntry):
    publications: List["PublicationOut"]
    expertise: List["UserExpertiseTagOut"]


class InternalExpertiseDepartment(BaseModel):
    name: str
    staff_count: int
    staff_names: List[str]


class InternalExpertiseArea(BaseModel):
    label: str
    staff_count: int
    share: float
    department_count: int
    departments: List[InternalExpertiseDepartment]


class InternalExpertiseMethodology(BaseModel):
    observation_unit: str
    inclusion_rule: str
    interpretation: str


class InternalExpertiseOverview(BaseModel):
    total_academic_staff: int
    total_departments: int
    profiles_with_usable_expertise: int
    profiles_without_usable_expertise: int
    total_expertise_areas: int
    areas: List[InternalExpertiseArea]
    methodology: InternalExpertiseMethodology


class StaffSearchQuery(BaseModel):
    q: Optional[str] = None
    department: Optional[str] = None
    tag_label: Optional[str] = None
    category: Optional[str] = Field(
        default=None,
        pattern="^(all|name|expertise|publication|department)$",
        description="UC-7 alt flow — global header search category. 'all' matches case-insensitive substrings across name, department, expertise, and publication metadata; name matches rank first.",
    )
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=24, ge=1, le=100)



# UC-9 — publications view (with abstract status)



class PublicationOut(_ORM):
    id: UUID
    doi: str
    openalex_id: Optional[str] = None
    title: Optional[str]
    venue: Optional[str]
    publication_year: Optional[int]
    abstract_missing: bool
    nlp_processed: bool = False
    abstract_text: Optional[str] = None
    tags: List[PublicationTagOut] = Field(default_factory=list)



# UC-13 — file ingest response wrapper



class SpecIngestResponse(_ORM):
    id: UUID
    spec_type: SpecificationType
    title: str
    source_filename: Optional[str]
    latest_report_id: Optional[UUID] = None



# UC-17 — combined gap analysis report payload



class GapAnalysisItem(BaseModel):
    source: str
    domain_label: str
    displacement_score: float
    source_relative_priority: float
    source_weight: float
    weighted_priority_score: float
    recommendation: Optional[str]
    peer_filename: Optional[str] = None
    detected_section: Optional[str] = None
    source_excerpt: Optional[str] = None
    nearest_staff_id: Optional[UUID] = None
    nearest_staff_name: Optional[str] = None
    nearest_cluster_label: Optional[str] = None
    nearest_cluster_distance: Optional[float] = None
    coverage_classification: Optional[str] = None
    review_status: Optional[str] = None
    external_source_id: Optional[str] = None
    external_subfield: Optional[str] = None
    external_works_count: Optional[int] = None
    external_updated_date: Optional[str] = None


class GapAnalysisWeighting(BaseModel):
    status: str
    global_weight: float
    peer_weight: float
    normalization: str
    formula: str
    interpretation: str


class GapAnalysisReport(BaseModel):
    narrative: str
    white_spaces: List[GapAnalysisItem]
    global_run_id: Optional[UUID] = None
    peer_run_id: Optional[UUID] = None
    global_run_created_at: Optional[datetime] = None
    peer_run_created_at: Optional[datetime] = None
    missing_sources: List[str]
    warnings: List[str]
    weighting: GapAnalysisWeighting


# Resolve forward references.
TokenResponse.model_rebuild()
PendingRegistrationOut.model_rebuild()
StaffProfileDetail.model_rebuild()
