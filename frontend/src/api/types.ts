export type Role = "super_admin" | "tenant_admin" | "user";
export type Theme = "light" | "medium" | "dark";

export interface User {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  tenants: TenantRef[]; // Tenant Admins and Users: the customers they see, plus the General Knowledge Base (read)
  can_manage_general?: boolean; // Tenant Admins who manage the General Knowledge Base
  all_tenants: boolean; // every customer, also future ones
  totp_enabled: boolean;
  mfa_required?: boolean; // false: signs in with the password only (set by an admin)
  preferences: { theme?: Theme };
}

export interface TenantRef {
  id: string;
  name: string;
  is_general?: boolean;
}

export interface AdminUser extends User {
  is_active: boolean;
  locked: boolean;
  manageable: boolean;
}

export interface TenantSettings {
  include_general: boolean;
  require_approval: boolean;
  approval_by_another: boolean;
  read_hidden_sheets: boolean;
  suggested_followups: boolean;
  chat_passages: number | null; // null: platform default (Tenant.chat_passages_default)
  passage_variety: "off" | "normal" | "high";
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  is_global: boolean;
  status: "active" | "onboarding" | "disabled";
  settings: TenantSettings;
  users: number;
  chat_passages_default?: number;
}

export interface Invitation {
  id: string;
  email: string;
  full_name: string;
  role: Role;
  tenants: TenantRef[];
  all_tenants: boolean;
  expires_at: string;
}

export interface InvitationCreated extends Invitation {
  email_sent: boolean;
  invite_url: string | null;
}

export interface Smtp {
  host: string;
  port: number;
  security: "starttls" | "ssl" | "none";
  username: string;
  from_address: string;
  password_set: boolean;
  configured: boolean;
}

export const ROLE_LABEL: Record<Role, string> = {
  super_admin: "Super Admin",
  tenant_admin: "Tenant Admin",
  user: "User",
};

export type VersionStatus = "queued" | "processing" | "ready" | "failed";
export type Approval = "not_required" | "pending" | "approved" | "rejected";

export interface DocVersion {
  id: string;
  version: number;
  original_filename: string;
  file_type: "pdf" | "docx" | "pptx" | "xlsx" | "md" | "json" | "csv" | "tsv" | "yaml" | "png" | "jpg";
  size_bytes: number;
  status: VersionStatus;
  approval: Approval;
  is_active: boolean;
  note: string | null;
  error: string | null;
  stats: { pages?: number; ocr_pages?: number; tables?: number; empty_pages?: number; low_confidence_pages?: number; chars?: number; warnings?: string[] };
  uploaded_at: string;
  processed_at: string | null;
}

export type LinkCheck = "6h" | "1d" | "7d" | "manual";

/** Documentation read from a link: where, how often, and the last check. */
export interface DocLink {
  url: string;
  check: LinkCheck;
  checked_at: string | null;
  next_check_at: string | null;
  status: "new_version" | "unchanged" | "error" | null;
  error: string | null;
}

export interface DocSummary {
  id: string;
  name: string;
  created_at: string;
  active: DocVersion | null;
  latest: DocVersion;
  versions: number;
  link?: DocLink | null;
  category?: string | null;
  authored?: boolean;            // written in Mentis: changes with Edit (0.9.0)
}

/** A document being written in Mentis, not published yet (0.9.0). */
export interface DocDraft {
  id: string;
  document_id: string | null;    // null: a new document; else the next version of a written one
  title: string;
  category: string | null;
  form: string;
  updated_at: string;
  content?: string | null;
}

/** What Edit opens: the draft if there is one, else the version Edit starts from. */
export interface WrittenContent {
  title: string;
  category: string | null;
  content: string;
  version: number | null;
  next_version: number;          // the number Publish gives: the highest version + 1 (0.9.1)
  draft_id: string | null;
}

export interface DocPage {
  index: number;
  kind: "page" | "section" | "slide" | "sheet";
  label: string;
  text: string;
  method: "native" | "ocr";
  ocr_confidence: number | null;
  tables: number;
  has_image: boolean;
  flags: string[];
}

// --- Chat --------------------------------------------------------------------

export interface Citation {
  n: number;
  tenant: string;
  is_general: boolean;
  document: string;
  version: number | null; // null for live records of an integration
  page: string;
  heading: string | null;
  text: string;
  // Live records read from an integration (#): ticket, device, alert, indicator.
  kind?: "document" | "integration";
  integration?: string;
  product?: string;
  record?: string;
  record_kind?: string;
  url?: string | null;
  links?: Record<string, string>;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: "ok" | "not_found" | "declined" | "error" | "pending"; // pending: being written (see progress); declined: the model refused (0.10.5)
  citations: Citation[];
  followups: string[];
  tenants: string[];
  provider_name: string | null;
  model: string | null;
  latency_ms: number | null;
  feedback: 1 | -1 | null;
  created_at: string;
  check?: AnswerCheck | null;
  guide?: boolean;   // the reply to a greeting: what can be asked (no "Not found" badge)
  progress?: Progress | null; // the step of an answer being written
}

/** The steps of an answer being written, in order (backend: services/answer_progress). */
export type Progress = "queued" | "integrations" | "search" | "rerank" | "more" | "write" | "gaps" | "check" | "rewrite";

/** Answer check: level 1 (values in the sources) and level 2 (a model checks each statement). */
export interface CheckIssue {
  level: (1 | 2)[];
  kind: "value" | "statement" | "uncited" | "no_citations" | "language";
  text: string;
  expected?: string;    // the value the source gives; kind "language": the question's language
  reason?: string;
  statement?: string;   // a value issue: the statement it was found in
  value_kind?: string;  // "phone", "command", "role" (a cell of another table row), "name", "url"...
  elsewhere?: boolean;  // the value is in the sources, but for another fact
  wrong_source?: boolean; // right, but another passage of the answer has it (cites: that one)
  cites?: number[];     // the passages the statement cites (also inherited from its parent)
  documented?: boolean; // a name its passages lack but another document of the customer writes
  at?: string;          // where the statement is in an answer in blocks ("b3s1", "b2r0"; 0.10.0)
  spans?: [number, number][]; // what to underline in the answer's text, set by the server from its blocks
  found?: string;       // kind "language": the language the answer is written in ...
}

export interface AnswerCheck {
  level2: "pending" | "ok" | "unavailable" | "off";
  unchecked?: number;      // statements beyond the checker's limit (never reported as matching)
  issues: CheckIssue[];
  checker: { name: string; model: string } | null;
  hidden?: boolean;
  rewritten?: boolean;     // hide mode: a first draft failed the check and was written again
  // Sources the check corrected (0.10.1): the statement was right, its citation wrong or missing.
  recited?: { at: string; text: string; was: number[]; now: number[] }[];
}

export interface ChatSummary {
  id: string;
  title: string;
  scope_tenant_id: string | null;
  scope_name: string;
  updated_at: string;
  use_general?: boolean; // General Knowledge Base searched with the customer
  integration_ids?: string[]; // integrations chosen with #
}

export interface ChatFull extends ChatSummary {
  scope_available: boolean;
  shared?: boolean; // an active share link exists
  messages: ChatMessage[];
}

export interface ShareState {
  url: string | null; // only right after creating it: the link is not stored
  active: boolean;
  expires_at: string | null;
}

export interface SharedChat {
  title: string;
  scope_name: string;
  owner_name: string;
  messages: ChatMessage[];
  hidden: number; // exchanges left out: they used a customer you do not see
}

export interface Exchange {
  chat: ChatSummary;
  question: ChatMessage;
  answer: ChatMessage;
}

export interface ScopeOption {
  id: string | null;
  name: string;
  is_general?: boolean; // the General Knowledge Base alone
}

export interface IntegrationOption {
  id: string;
  name: string;
  product: string;
  type: "ticketing" | "edr" | "siem" | "identity";
}

// --- Integrations (admin) -------------------------------------------------------

export interface SchemaProp {
  type?: "string" | "boolean" | "integer";
  title?: string;
  description?: string;
  format?: string;
  enum?: string[];
  enumLabels?: string[];
  default?: string | boolean | number;
  secret?: boolean;
  maxLength?: number;
  showIf?: Record<string, string>;
}

export interface IntegrationPlugin {
  name: string;
  label: string;
  type: "ticketing" | "edr" | "siem" | "identity";
  vendor: string;
  version: string;
  description: string;
  operations: { name: string; label: string; description: string; returns: string; params: Record<string, string> }[];
  enabled: boolean;
  instances?: number | null;
  config_schema?: { properties: Record<string, SchemaProp>; required: string[] } | null;
}

export interface Integration {
  id: string;
  plugin: string;
  product: string;
  type: string | null;
  name: string;
  config: Record<string, string | boolean | number>;
  secrets_set: Record<string, boolean>;
  enabled: boolean;
  available: boolean;
  updated_at: string;
}

export interface LookupRecord {
  kind: string;
  id: string;
  title: string;
  url: string | null;
  fields: Record<string, string>;
  text: string | null;
  updated: string | null;
  links: Record<string, string>;
}

// --- LLM providers -----------------------------------------------------------

export type LlmKind = "anthropic" | "openai_chat" | "openai_responses" | "mistral";

export interface LlmProvider {
  id: string;
  name: string;
  kind: LlmKind;
  base_url: string;
  model: string;
  api_key_set: boolean;
  options: { reasoning_effort?: string; max_tokens?: number; context_window?: number; price_in?: number; price_out?: number };
  is_default: boolean;
  role: "answers" | "checker" | "planner"; // writes the answers, checks them, or plans the searches (one default per role)
  // Tenant Admins receive only id, name, model, is_default and role.
}

export interface LlmPreset {
  label: string;
  kind: LlmKind;
  base_url: string;
  model: string;
  options: LlmProvider["options"];
}

// API keys (0.11.0): keys other products use on /api/v1.
export type ApiKeyStatus = "active" | "expired" | "revoked" | "suspended";

export interface ApiKeyScope {
  id: string;
  label: string;
  description: string;
}

export interface ApiKeyOptions {
  kind: "tenant" | "platform";
  scopes: ApiKeyScope[];
  lifetimes: number[];
  customers: TenantRef[];
  all_customers: boolean;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  kind: "tenant" | "platform";
  scopes: string[];
  all_customers: boolean;
  customers: TenantRef[];
  allowed_ips: string[];
  created_at: string;
  created_by: string | null;
  expires_at: string;
  last_used_at: string | null;
  last_used_ip: string | null;
  status: ApiKeyStatus;
}

export interface ApiKeyCreated {
  key: ApiKey;
  token: string;
}
