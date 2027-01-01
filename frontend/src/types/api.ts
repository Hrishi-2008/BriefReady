/**
 * Strict TypeScript mirror of BriefReady backend Pydantic v1 contracts (Stage 03).
 */

export type ConfirmationStatus = 'confirmed' | 'inferred' | 'unclear' | 'missing' | 'rejected';
export type DecisionState = 'missing' | 'unclear' | 'resolved';
export type Modality = 'must' | 'should' | 'may' | 'prefer' | 'unknown';
export type Phase = 'current' | 'future' | 'optional' | 'conditional' | 'excluded' | 'unknown';
export type QuantityOperator =
  'exact' | 'up_to' | 'at_least' | 'under' | 'over' | 'approx' | 'range' | 'unknown';
export type OwnerType =
  'builder' | 'builder_prework' | 'client' | 'shared' | 'third_party' | 'unknown';
export type Polarity = 'positive' | 'negative';
export type ProcessingStatus = 'ok' | 'partial' | 'blocked_privacy' | 'error';
export type EditorType = 'system' | 'freelancer_edit';
export type ItemConfirmation = 'client_confirmed' | 'not_client_confirmed';

export interface MaskingSpan {
  start_char: number;
  end_char: number;
  label: string;
}

export interface EvidenceSpan {
  span_id: string;
  source_id: string;
  revision_id: string;
  start_char: number;
  end_char: number;
  exact_quote: string;
  clause_id?: string | null;
}

export interface QuantityValue {
  raw_text: string;
  operator: QuantityOperator;
  value: string | null;
  max_value: string | null;
  unit: string | null;
  currency: string | null;
}

export interface ConditionClause {
  condition_type: string;
  condition_text: string;
  polarity: Polarity;
  scope: string | null;
}

export interface RequirementClaim {
  claim_id: string;
  source_id: string;
  revision_id: string;
  actor: string | null;
  action: string;
  object: string | null;
  quantity: QuantityValue | null;
  raw_date_text: string | null;
  normalized_date: string | null;
  phase: Phase;
  modality: Modality;
  polarity: Polarity;
  conditions?: ConditionClause[];
  owner: OwnerType;
  open_details?: string[];
  normalized_key?: string | null;
  evidence_span_ids: string[];
  depends_on_claim_ids?: string[];
}

export interface ClaimAssessment {
  claim_id: string;
  extraction_confidence: number | null;
  confirmation_status: ConfirmationStatus;
  ambiguity_reason: string | null;
  conflict_ids: string[];
  route_used: string;
  verifier_passed: boolean;
  reason_codes: string[];
}

export interface ConflictRecord {
  conflict_id: string;
  conflict_type: string;
  status: string;
  claim_ids: string[];
  summary: string;
  route_used?: string;
  winning_claim_id: string | null;
  reason_codes?: string[];
}

export interface DecisionRecord {
  decision_id: string;
  field_key: string;
  state: DecisionState;
  reason: string;
  source_checklist: string | null;
  related_claim_ids: string[];
  suggested_question: string | null;
}

export interface BriefSectionItem {
  item_id: string;
  text: string;
  confirmation_status: ConfirmationStatus;
  claim_ids: string[];
  decision_ids: string[];
  evidence_span_ids: string[];
  open_details?: string[];
  builder_note?: string | null;
}

export interface BriefSections {
  project_overview: string;
  confirmed_scope: BriefSectionItem[];
  constraints?: BriefSectionItem[];
  assumptions_for_review: BriefSectionItem[];
  client_responsibilities: BriefSectionItem[];
  exclusions: BriefSectionItem[];
  unclear?: BriefSectionItem[];
  missing?: BriefSectionItem[];
  open_decisions: BriefSectionItem[];
  before_work_starts?: BriefSectionItem[];
  no_request_found?: boolean;
}

export interface DeliverableItem {
  deliverable_id: string;
  claim_id: string;
  label: string;
  constraints: string[];
  evidence_span_ids: string[];
  editor_type: EditorType;
  confirmation_status: ItemConfirmation;
}

export interface ClarificationQuestion {
  question_id: string;
  text: string;
  decision_ids: string[];
  conflict_ids: string[];
  claim_ids: string[];
  priority_score: number;
  scope_impact: number;
  cost_impact: number;
  timing_impact: number;
  uncertainty_impact: number;
  is_blocking_conflict: boolean;
  surface_immediately: boolean;
}

export interface ProcessingWarning {
  code: string;
  message: string;
  affected_claim_ids: string[];
}

export interface ProcessingMetrics {
  total_ms: number;
  stage_timings_ms?: Record<string, number>;
  extracted_claims: number;
  duplicate_candidates?: number;
  conflict_pairs?: number;
  verified_claims: number;
  downgraded_claims: number;
  rejected_claims: number;
  questions_generated: number;
  nli_invocations: number;
  llm_invocations: number;
  llm_input_tokens?: number;
  llm_output_tokens?: number;
}

export interface ReviewRequest {
  source_id: string;
  revision_id: string;
  approved_text: string;
  language?: string;
  reference_date?: string | null;
  masking_spans?: MaskingSpan[];
}

export interface ReviewResponse {
  run_id: string;
  source_id: string;
  source_revision_id: string;
  status: ProcessingStatus;
  evidence_spans: EvidenceSpan[];
  claims: RequirementClaim[];
  assessments: ClaimAssessment[];
  conflicts: ConflictRecord[];
  decisions: DecisionRecord[];
  brief: BriefSections;
  deliverables: DeliverableItem[];
  questions: ClarificationQuestion[];
  warnings: ProcessingWarning[];
  processing_metrics: ProcessingMetrics;
}

export interface ErrorFieldDetail {
  field: string;
  issue: string;
}

export interface ErrorResponse {
  error_code: string;
  message: string;
  correlation_id: string;
  retryable: boolean;
  details: ErrorFieldDetail[];
}
