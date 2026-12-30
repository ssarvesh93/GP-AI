export type Status = "draft" | "under_review" | "finalized";
export type Severity = "critical" | "important" | "info";
export type Channel = "sms" | "email" | "whatsapp";

export interface Place { city: string; district: string; state: string; country: string }

export interface Me {
  user: { id: string; name: string; email: string; mfa_enabled: boolean };
  roles: string[];
  registration: { number: string; verified: boolean; council: string; qualification: string; specialty: string };
  clinic: { id: string; name: string; timezone: string; address: string; phone: string; privacy_notice_version: string } & Place;
  subscription_status: string;
  mfa_setup_required: boolean;
  environment: string;
  ai_provider: string;
  features: Record<"listening" | "spoken_values" | "report_reading" | "mismatch_check" | "area_monitor" | "continuous_questions" | "spoken_medicines" | "drishti", boolean>;
  pictures_to_ai: boolean; speech_off: string;
  messaging_mode: string;
  idle_minutes: number;
}

export interface PatientSummary {
  id: string; local_id: string; name: string; age: number | null; sex: string; phone: string; abha_status: string;
}

export interface Patient extends PatientSummary, Place {
  locality: string | null; pin_code: string | null;
  birth_date: string | null; age_years: number | null; age_estimated: boolean; email: string | null; address: string | null;
  abha_id: string | null; family_history: string; social_history: string;
  allergy_status: "unknown" | "none_known" | "recorded";
  contact_permissions: Partial<Record<Channel, boolean>>; preferred_channel: Channel | "none"; created_at: string;
}

interface Entry { id: string; source: string; verification: string; status: string; created_at: string; updated_at: string; original: Record<string, unknown> | null }
export interface Condition extends Entry { name: string; onset: string; notes: string }
export interface Allergy extends Entry { substance: string; reaction: string; severity: string }
export interface Medication extends Entry {
  drug: string; strength: string; dose: string; route: string; frequency: string; started_on: string | null; ended_on: string | null;
}

export interface Encounter {
  id: string; patient_id: string; doctor_id: string; doctor_name: string; status: Status; revision: number;
  complaint: string; duration_value: number | null; duration_unit: string; history: string; examination: string; assessment: string;
  plan: string; investigations_ordered: string; follow_up_date: string | null; follow_up_note: string; question_mode: boolean;
  reminder_channel: Channel | null; amendment_reason: string; created_at: string; updated_at: string; finalized_at: string | null; finalized_by_name: string;
}

export type VitalKey = "systolic" | "diastolic" | "pulse" | "temperature" | "resp_rate" | "spo2" | "glucose" | "weight";
/** Heard in the conversation. Not part of the record until the doctor saves it. */
export interface HeardValue { id: string; value: number; at: string; quote: string }
export interface Vital { value: number; unit: string; measured_at: string; source: string; verification: string; quote: string }

export interface Alert {
  id: string; rule_id: string; rule_version: string; rule_status: string; severity: Severity; title: string; trigger: string;
  action: string; status: "active" | "acknowledged" | "no_longer_triggered"; disposition: string;
  acknowledged_by_name: string; acknowledged_at: string | null; created_at: string;
}

export type AnswerStatus = "unanswered" | "answered" | "negative" | "unknown" | "declined";
export interface Question {
  id: string; text: string; original_text: string; reason: string; origin: "ai" | "doctor"; status: "proposed" | "authorized" | "rejected";
  answer_status: AnswerStatus; answer: string; answer_original: string | null; answered_by: string; verified: boolean; created_at: string;
}

/** The doctor's one permission to ask, and how far each topic is. */
export interface Interview {
  state: "asking" | "complete" | "stopped" | "limit" | "alert"; at: string; by: string; prepared: boolean;
  topics: { key: string; label: string; quote: string; state: "known" | "missing" | "unavailable" | "not_needed" | "unclear" }[];
}

export type SuggestionState = "pending" | "accepted" | "modified" | "rejected" | "incorrect";
export interface Suggestion {
  id: string; kind: "differential" | "red_flag" | "investigation" | "management"; action: SuggestionState; modified_text: string; note: string;
  content: {
    condition?: string; rationale?: string; supporting?: string[]; against?: string[]; missing?: string[];
    evidence_strength?: "stronger" | "partial" | "limited"; text?: string; reason?: string; evidence_refs: string[];
  };
}
export interface Evidence { ref: string; title: string; publisher: string; version: string; content: string; approved: boolean; review_overdue: boolean }
export interface Reasoning {
  id: string; provider: string; model: string; at: string; outdated: boolean; last_attempt_failed: boolean; suggestions: Suggestion[];
  output: {
    problem_representation: string; sufficient_information: boolean; missing_information: string[]; uncertainty: string; limitations: string;
    evidence: Evidence[];
  };
}

export interface LabResult {
  id: string; document_id: string; analyte: string; analyte_key: string; value_text: string; value: number | null; unit: string;
  ref_low: number | null; ref_high: number | null; flag: "low" | "high" | "within" | "no_range"; report_date: string | null;
  certainty: "clear" | "uncertain" | "manual"; source_line: string; status: "proposed" | "confirmed" | "rejected";
  original: { value_text: string; unit: string } | null;
}
export interface ReportReading {
  readable: boolean; summary: string; findings: { text: string; importance: "urgent" | "important" | "routine" }[]; fits_case: string[]; to_check: string[];
  provider: string; read_as: "text" | "pictures"; at: string;
}
export interface ReportFile {
  analysis: ReportReading | null; analysis_status: "none" | "done" | "failed"; analysis_error: string; analysis_reviewed_at: string | null;
  id: string; filename: string; mime: string; extraction: string; extraction_note: string; report_date: string | null; created_at: string;
  encounter_id: string | null; labs?: LabResult[];
}

export interface OrderFields { drug: string; strength: string; dose: string; route: string; frequency: string; duration: string; instructions: string }
export interface Order extends OrderFields { id: string }
export interface Finding {
  check: string; status: "warning" | "no_match" | "not_checked" | "advisory"; severity: Severity; title: string; detail: string; drugs: string[];
}
export interface MedicationCheck {
  id: string; source: string; source_version: string; findings: Finding[]; reviewed_at: string | null; decision_note: string; outdated: boolean; created_at: string;
}

export interface Note {
  id: string; version: number; content: Record<string, string>; status: "draft" | "approved"; edited: boolean; approved_at: string | null;
  approved_by_name: string; outdated: boolean;
}
export interface Message { id: string; channel: Channel; body: string; send_at: string; status: string; error: string; sent_at: string | null; attempts: number }

export interface RecordingPart { id: string; seq: number; text: string; status: "waiting" | "done" | "silent" | "failed"; error: string; typed: boolean; language: string; at: string; command?: string }
export interface Recording {
  id: string; status: "recording" | "stopped" | "deleted"; language: string; created_at: string; stopped_at: string | null; deleted_reason: string;
  seconds: number; has_audio: boolean; parts: RecordingPart[];
}
interface Point { text: string; reason: string }
export interface LiveSuggestions { id: string; at: string; provider: string; warning_signs: Point[]; questions: Point[]; considerations: Point[] }
export interface ConversationSummary {
  id: string; content: Record<string, string>; status: "draft" | "approved"; edited: boolean; outdated: boolean; provider: string;
  created_at: string; reviewed_at: string | null; reviewed_by_name: string;
}
export interface Listening {
  speech_off: string; languages: Record<string, string>; listen_only_languages: Record<string, string>;
  revision: number; heard_waiting: string[]; heard_medicines: string[]; patient_language: string; recordings: Recording[]; suggestions: LiveSuggestions | null; summary: ConversationSummary | null;
}
export interface HistorySummary {
  id: string; created_at: string; outdated: boolean; provider: string; reviewed_at: string | null; reviewed_by_name: string;
  content: { overview: string; problems: string[]; medicines_and_allergies: string[]; visits: { date: string; text: string }[]; results: string[]; to_check: string[] };
}

export interface Mismatch { severity: "important" | "caution"; title: string; detail: string; based_on: string[]; consider: string }
export interface Mismatches {
  fixed: Mismatch[]; status: string; basis: string; worth_checking: boolean; ai_error: string;
  ai: { at: string; provider: string; outdated: boolean; items: (Mismatch & { id: string; action: SuggestionState; note: string })[] } | null;
}

/** A medicine the doctor said. It is not in the prescription until the doctor saves it. */
export interface HeardMedicine extends OrderFields { id: string; rev: number; quote: string; check: (keyof OrderFields)[]; changes: boolean }

/** The patient's saved contact, partly hidden, and what keeps a message from arriving. */
export interface ReminderOption { channel: Channel; to: string; allowed: boolean; preferred: boolean; problem: string }

export interface Workspace {
  reminder_options: ReminderOption[];
  heard_medicines: HeardMedicine[]; mismatches: Mismatches; heard_waiting: Partial<Record<VitalKey, HeardValue>>; heard_alerts: Pick<Alert, "severity" | "title" | "trigger" | "action">[];
  encounter: Encounter; patient: Patient; allergies: Allergy[]; medications: Medication[]; conditions: Condition[];
  vitals: Partial<Record<VitalKey, Vital>>; missing: string[]; alerts: Alert[]; questions: Question[];
  interview: Interview | null; interview_topics: { key: string; label: string }[];
  ai: Partial<Record<"history" | "reasoning", { status: string; error: string; provider: string; model: string; at: string }>>;
  reasoning: Reasoning | null; documents: ReportFile[]; labs: LabResult[]; orders: Order[]; medication_check: MedicationCheck | null;
  notes: Partial<Record<"soap" | "instructions", Note>>; messages: Message[]; blockers: string[]; note_blockers: string[];
}
