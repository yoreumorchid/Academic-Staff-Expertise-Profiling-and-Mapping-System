/**
 * Shared application types mirroring the backend Pydantic schemas.
 * Keep these in sync with backend/app/schemas.py when contracts evolve.
 */

export type UserRole = "academic_staff" | "faculty_administrator";

export type AccountStatus = "pending" | "active" | "rejected" | "suspended";

export type PortfolioType =
  | "faculty_manager"
  | "head_of_department"
  | "deputy_dean_research"
  | "deputy_dean_ugpg";

export interface Portfolio {
  portfolio_type: PortfolioType;
}

export interface CurrentUser {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  status: AccountStatus;
  department: string | null;
  phone_number: string | null;
  is_dual_role: boolean;
  portfolios: Portfolio[];
  orcid_id: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: CurrentUser;
  sync_job_id: string | null;
}

export type ActiveView = "staff" | "admin";

// ---------------------------------------------------------------------------
// UC-11 — expertise tags
// ---------------------------------------------------------------------------

export interface ExpertiseTag {
  id: string;
  canonical_label: string;
  domain: string | null;
  parent_label: string | null;
}

export interface TagPublication {
  id: string;
  doi: string;
  title: string | null;
  publication_year: number | null;
  source_phrases: string[];
  excerpts: string[];
  confidence: number;
  is_current: boolean;
}

export interface PublicationTag {
  tag: ExpertiseTag;
  source_phrases: string[];
  excerpts: string[];
  confidence: number;
  is_current: boolean;
  in_profile: boolean;
}

export interface UserExpertiseTag {
  id: string;
  tag: ExpertiseTag;
  confidence: number;
  source: string;
  validated: boolean;
  publications: TagPublication[];
}

export interface RefineTagsRequest {
  remove_tag_ids: string[];
  validate_tag_ids: string[];
  add_labels: string[];
}

// ---------------------------------------------------------------------------
// UC-10 — academic background
// ---------------------------------------------------------------------------

export type AcademicBackgroundCategory =
  | "education"
  | "appointment"
  | "award"
  | "service";

export interface AcademicBackground {
  id: string;
  category: AcademicBackgroundCategory;
  title: string;
  organization: string | null;
  description: string | null;
  start_date: string | null;
  end_date: string | null;
}

export interface AcademicBackgroundInput {
  category: AcademicBackgroundCategory;
  title: string;
  organization?: string | null;
  description?: string | null;
  start_date?: string | null;
  end_date?: string | null;
}

// ---------------------------------------------------------------------------
// UC-9 — publications
// ---------------------------------------------------------------------------

export interface Publication {
  id: string;
  doi: string;
  title: string | null;
  venue: string | null;
  publication_year: number | null;
  abstract_missing: boolean;
  nlp_processed: boolean;
  abstract_text: string | null;
  tags: PublicationTag[];
}

// ---------------------------------------------------------------------------
// UC-12 — sync jobs
// ---------------------------------------------------------------------------

export type SyncTrigger = "first_login" | "manual" | "quarterly";

export type SyncJobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "no_new_data"
  | "failed";

export type SyncProgressStage =
  | "queued"
  | "resolving_profile"
  | "fetching_publications"
  | "processing_abstracts"
  | "extracting_keywords"
  | "normalizing_tags"
  | "saving_results"
  | "finalizing"
  | "completed"
  | "failed";

export interface SyncJob {
  id: string;
  nlp_only: boolean;
  trigger: SyncTrigger;
  status: SyncJobStatus;
  progress_stage: SyncProgressStage;
  publications_added: number;
  tags_added: number;
  abstracts_processed: number;
  abstracts_pending: number;
  started_at: string | null;
  finished_at: string | null;
  error_message: string | null;
}

export interface SyncStatus {
  active: boolean;
  job_id: string | null;
  status: SyncJobStatus | null;
  progress_stage: SyncProgressStage | null;
  trigger: SyncTrigger | null;
  started_at: string | null;
  finished_at: string | null;
  publications_added: number;
  tags_added: number;
  abstracts_processed: number;
  abstracts_pending: number;
  error_message: string | null;
}

// ---------------------------------------------------------------------------
// UC-7 — staff directory
// ---------------------------------------------------------------------------

export interface StaffDirectoryEntry {
  id: string;
  full_name: string;
  email: string;
  department: string | null;
  phone_number: string | null;
  tag_labels: string[];
  has_exportable_data: boolean;
}

export interface StaffDirectoryPage {
  items: StaffDirectoryEntry[];
  total: number;
  department_count: number;
  tagged_count: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface StaffProfileDetail extends StaffDirectoryEntry {
  publications: Publication[];
  expertise: UserExpertiseTag[];
}

export interface InternalExpertiseArea {
  label: string;
  staff_count: number;
  share: number;
  department_count: number;
  departments: { name: string; staff_count: number; staff_names: string[] }[];
}

export interface InternalExpertiseOverview {
  total_academic_staff: number;
  total_departments: number;
  profiles_with_usable_expertise: number;
  profiles_without_usable_expertise: number;
  total_expertise_areas: number;
  areas: InternalExpertiseArea[];
  methodology: {
    observation_unit: string;
    inclusion_rule: string;
    confidence_threshold: number;
    interpretation: string;
  };
}

export type StaffSearchCategory =
  | "all"
  | "name"
  | "expertise"
  | "publication"
  | "department";

// ---------------------------------------------------------------------------
// UC-13 / UC-14 — mapping
// ---------------------------------------------------------------------------

export type SpecificationType = "course" | "grant";

export interface DocumentPreviewSection {
  id: string;
  filename: string;
  section: string;
  excerpt: string;
  included_by_default: boolean;
  token_count: number;
  excluded_reason: string | null;
}

export interface DocumentPreview {
  sections: DocumentPreviewSection[];
  warnings: string[];
  appears_single_course: boolean;
  embedding_model: string;
  chunk_max_tokens: number;
  overlap_tokens: number;
  max_source_tokens: number;
  max_chunks: number;
  warning_source_tokens: number;
}

export interface SpecIngestResponse {
  id: string;
  spec_type: SpecificationType;
  title: string;
  source_filename: string | null;
  latest_report_id: string | null;
}

export interface MappingReportEntry {
  user_id: string;
  rank: number;
  cosine_score: number;
  spreading_score: number;
  combined_score: number;
}

export interface MappingReport {
  id: string;
  spec_id: string;
  spec_title: string;
  spec_text: string;
  summary: string | null;
  entries: MappingReportEntry[];
}

// ---------------------------------------------------------------------------
// UC-15 / UC-16 / UC-17 — benchmarking
// ---------------------------------------------------------------------------

export type BenchmarkType = "global" | "peer";

export interface BenchmarkWhiteSpace {
  domain_label: string;
  displacement_score: number | null;
  recommendation: string | null;
  peer_filename: string | null;
  detected_section: string | null;
  source_excerpt: string | null;
  nearest_staff_id: string | null;
  nearest_staff_name: string | null;
  nearest_cluster_label: string | null;
  nearest_cluster_distance: number | null;
  coverage_classification: "covered" | "partially_covered" | "candidate_gap" | null;
  review_status: "pending_administrator_review" | "source_overview" | null;
  external_source_id: string | null;
  external_subfield: string | null;
  external_works_count: number | null;
  external_updated_date: string | null;
}

export interface BenchmarkSourcePayload {
  provider?: string;
  retrieved_at?: string;
  scope?: { id?: string; display_name?: string; updated_date?: string };
  selection?: {
    strategy?: string;
    topics_per_subfield?: number;
    group_by?: string;
    work_types?: string[];
    time_series_used?: boolean;
  };
  source_endpoint?: string;
  embedding_input?: string;
  embedding_model?: string;
  distance_formula?: string;
  interpretation?: string;
  [key: string]: unknown;
}

export interface BenchmarkRun {
  id: string;
  benchmark_type: BenchmarkType;
  created_at: string;
  narrative: string | null;
  source_payload: BenchmarkSourcePayload | null;
  visualization_payload: VisualizationPayload | null;
  white_spaces: BenchmarkWhiteSpace[];
}

export interface BenchmarkRunSummary {
  id: string;
  benchmark_type: BenchmarkType;
  created_at: string;
  item_count: number;
}

export interface BenchmarkHistory {
  global_runs: BenchmarkRunSummary[];
  peer_runs: BenchmarkRunSummary[];
  global_daily_limit: number;
  global_runs_today: number;
  daily_timezone: string;
}

export interface VisualizationPoint {
  x: number;
  y: number;
  label: string;
  cluster: number | null;
  kind: "internal" | "global" | "peer";
}

export interface VisualizationPayload {
  points: VisualizationPoint[];
}

export interface GapAnalysisItem {
  source: string;
  domain_label: string;
  displacement_score: number;
  source_relative_priority: number;
  source_weight: number;
  weighted_priority_score: number;
  recommendation: string | null;
  peer_filename: string | null;
  detected_section: string | null;
  source_excerpt: string | null;
  nearest_staff_id: string | null;
  nearest_staff_name: string | null;
  nearest_cluster_label: string | null;
  nearest_cluster_distance: number | null;
  coverage_classification: "covered" | "partially_covered" | "candidate_gap" | null;
  review_status: "pending_administrator_review" | null;
  external_source_id: string | null;
  external_subfield: string | null;
  external_works_count: number | null;
  external_updated_date: string | null;
}

export interface GapAnalysisWeighting {
  status: "global_only_peer_analysis_deferred";
  global_weight: number;
  peer_weight: number;
  normalization: "within_source_dense_rank_percentile";
  formula: string;
  interpretation: string;
}

export interface GapAnalysisReport {
  narrative: string;
  white_spaces: GapAnalysisItem[];
  global_run_id: string | null;
  peer_run_id: string | null;
  global_run_created_at: string | null;
  peer_run_created_at: string | null;
  missing_sources: BenchmarkType[];
  warnings: string[];
  weighting: GapAnalysisWeighting;
}

// ---------------------------------------------------------------------------
// UC-18 — export snapshot
// ---------------------------------------------------------------------------

export interface ExportSnapshotRequest {
  include_tag_ids: string[];
  include_publication_ids: string[];
  include_background_ids: string[];
  format: "pdf" | "docx";
  use_defaults: boolean;
}

