export type Page = 'command'|'chat'|'brain'|'agents'|'projects'|'research'|'browser'|'files'|'computer'|'automations'|'memory'|'settings'
export interface Health { status: string; version?: string; time?: string; database?: string;
  operator?: { available: boolean; reason?: string; mock?: boolean };
  providers?: { selected?: string; model?: string; configured?: boolean; mode?: string } }
export interface ProviderLastTest { tested_at?: string; ok?: boolean; text_ok?: boolean; vision_ok?: boolean; message?: string; hint?: string }
export type GeminiLastTest = ProviderLastTest
export interface GeminiStatus { key_saved?: boolean; operator_provider?: string; operator_model?: string; last_test?: GeminiLastTest | null }
/** One entry of /api/status.providers_status. Every field optional and
 *  alias-tolerant: older backends omit the whole block and the UI falls
 *  back to /api/providers configured flags. A key VALUE is never part of
 *  this shape and must never be rendered — only key_saved Yes/No. */
export interface ProviderStatusEntry {
  id?: string; provider?: string; name?: string;
  key_saved?: boolean; configured?: boolean; has_key?: boolean;
  downloaded?: boolean; running?: boolean; state?: string;
  cloud?: boolean; env?: string;
  model?: string; vision_model?: string; operator_model?: string;
  selected_chat?: boolean; is_chat?: boolean; chat_selected?: boolean;
  selected_operator?: boolean; is_operator?: boolean; operator_selected?: boolean;
  last_test?: ProviderLastTest | null; hint?: string; message?: string;
}
export type ProvidersStatus = Record<string, ProviderStatusEntry> | ProviderStatusEntry[]
export interface TestProviderResult { ok: boolean; provider?: string; model?: string; message?: string; text_ok?: boolean; vision_ok?: boolean; hint?: string; tested_at?: string }
export interface BrainSummary { state?: string; running_model?: string | null; error?: string; log_tail?: string | string[]; download?: BrainDownload | null }
export interface Status { backend?: string; database?: string; provider?: string; model?: string; provider_configured?: boolean; mode?: string; active_tasks?: number; total_tasks?: number; agents?: number|string[]; workspace_root?: string; version?: string; brain?: BrainSummary; gemini?: GeminiStatus; providers_status?: ProvidersStatus; settings?: { brain_autostart?: boolean; brain_engine?: BrainEnginePref | string }; memory_count?: number; disk_free_bytes?: number | null }
export interface Provider { id: string; name: string; configured: boolean; models: string[]; default_model?: string; env?: string; vision_models?: string[]; default_vision_model?: string; cloud?: boolean }
export type OperatorMode = 'ask'|'auto'
export type BrainEnginePref = 'cpu' | 'gpu'
export interface Settings { provider: string; model: string; workspace_root: string; vision_model?: string; operator_provider?: string; operator_provider_effective?: string; operator_mode?: OperatorMode; operator_max_steps?: number; tts_voice?: string; speech_lang?: string; brain_autostart?: boolean; brain_engine?: BrainEnginePref | string }
export interface TtsVoice { id: string; label: string; lang: string; tamil: boolean; default?: boolean }
export interface ChatReply { reply: string; conversation_id?: number|string; provider?: string; model?: string; mode?: string;
  // Defensive optional fast-path fields (older backends omit them):
  action?: unknown; direct_action?: boolean | unknown; instant?: boolean; fast_path?: boolean;
  duration_ms?: number; elapsed_ms?: number; narration?: string }
export interface Conversation { id: number|string; title: string; created_at?: string; message_count?: number }
export interface Message { role: string; content: string; created_at?: string }
export interface ConversationDetail { id: number|string; title: string; messages: Message[] }
export interface Memory { id: number|string; key: string; value: string; created_at?: string; updated_at?: string }
export interface Project { id: number|string; name: string; path: string; description?: string }
export interface ProjectFile { path: string; is_dir: boolean; size?: number }
export interface Agent { id: string; name: string; description?: string; capabilities?: string[]; status?: string }
export interface TaskStep { name: string; status: string; detail?: string }
export interface Task { id: number|string; title: string; description?: string; agent?: string; status: string; progress?: number; steps?: TaskStep[]; result?: string; created_at?: string }
export interface Automation { id: number|string; name: string; description?: string; schedule_minutes: number; action_type: string; payload?: string; enabled: boolean; last_run_at?: string|null; next_run_at?: string|null; run_count?: number }
export interface FileEntry { name: string; path: string; is_dir: boolean; size?: number }
export interface Audit { id: number|string; action: string; detail?: string; created_at?: string }
export interface ResearchResult { title?: string; summary?: string; sources?: {title:string;url:string;snippet?:string}[]; mode?: string; error?: string }

// ---- Operator (computer control) ----
export interface ScreenSize { width: number; height: number }
export interface OperatorStatus {
  available: boolean; reason?: string; mock?: boolean; screen?: ScreenSize | null;
  failsafe?: boolean; emergency_stopped?: boolean; active_run_id?: number | null;
  provider?: string; model?: string; vision_model?: string; provider_configured?: boolean;
  operator_provider?: string; operator_provider_name?: string; operator_provider_explicit?: string;
  operator_model?: string; operator_provider_configured?: boolean; operator_cloud?: boolean;
  chat_provider?: string; chat_model?: string;
  demo_available?: boolean; default_mode?: OperatorMode; default_max_steps?: number;
  brain?: BrainSummary; gemini?: GeminiStatus;
}
export interface OperatorScreenshot {
  image_base64: string; format?: string; width: number; height: number;
  original_width: number; original_height: number; scale?: number;
}
export type OperatorRisk = 'safe' | 'risky'
export interface OperatorActionResult {
  status: 'executed' | 'needs_approval' | string; risk?: OperatorRisk | string;
  reason?: string; result?: unknown;
}
export interface OperatorActionLog {
  id: number | string; action: string; params?: Record<string, unknown> | string | null;
  risk?: string; status?: string; result?: unknown; created_at?: string;
  duration_ms?: number; elapsed_ms?: number; narration?: string;
  direct_action?: boolean; instant?: boolean; fast_path?: boolean;
  assessor?: { verdict: string; note: string; phases?: string[] }; phases?: string[];
}
export interface LabStep { idx: number; phase: string; action: string; thought: string; risk: string; risk_reason?: string; simulated: boolean }
export interface LabReport { goal: string; verdict: string; summary: string; dry_run: boolean; can_run_for_real: boolean; steps: LabStep[]; approvals_needed: { idx: number; action: string; reason: string }[] }
export interface SelfTest { checks: { name: string; ok: boolean; detail: string }[]; passed: number; total: number; score: string; summary: string }
export type RunStatus = 'running' | 'waiting_approval' | 'paused' | 'completed' | 'failed' | 'stopped'
export interface OperatorStep {
  id: number | string; idx: number; thought?: string; action?: string;
  params?: Record<string, unknown> | string | null; risk?: string; risk_reason?: string;
  status?: string; result?: unknown; screenshot_b64?: string | null; created_at?: string;
  // Defensive optional timing/narration/fast-path fields:
  duration_ms?: number; elapsed_ms?: number; narration?: string;
  started_at?: string; finished_at?: string;
  direct_action?: boolean; instant?: boolean; fast_path?: boolean;
  assessor?: { verdict: string; note: string; phases?: string[] }; phases?: string[];
}
export interface LabStep { idx: number; phase: string; action: string; thought: string; risk: string; risk_reason?: string; simulated: boolean }
export interface LabReport { goal: string; verdict: string; summary: string; dry_run: boolean; can_run_for_real: boolean; steps: LabStep[]; approvals_needed: { idx: number; action: string; reason: string }[] }
export interface SelfTest { checks: { name: string; ok: boolean; detail: string }[]; passed: number; total: number; score: string; summary: string }
export interface OperatorRun {
  id: number; goal: string; mode: OperatorMode | string; status: RunStatus | string;
  max_steps?: number; step_count?: number; summary?: string | null; error?: string | null;
  provider?: string; model?: string; demo?: boolean; created_at?: string; updated_at?: string;
  steps?: OperatorStep[];
  // Defensive optional progress/narration/fast-path fields:
  narration?: string; progress?: number; duration_ms?: number; elapsed_ms?: number;
  direct_action?: boolean; instant?: boolean; fast_path?: boolean;
  assessor?: { verdict: string; note: string; phases?: string[] }; phases?: string[];
}
export interface LabStep { idx: number; phase: string; action: string; thought: string; risk: string; risk_reason?: string; simulated: boolean }
export interface LabReport { goal: string; verdict: string; summary: string; dry_run: boolean; can_run_for_real: boolean; steps: LabStep[]; approvals_needed: { idx: number; action: string; reason: string }[] }
export interface SelfTest { checks: { name: string; ok: boolean; detail: string }[]; passed: number; total: number; score: string; summary: string }
export interface Diagnostics {
  version?: string; python?: string; platform?: string; database?: string;
  operator?: { available: boolean; reason?: string; mock?: boolean; screen?: ScreenSize | null };
  provider?: { selected?: string; model?: string; vision_model?: string; configured?: boolean; mode?: string; cloud?: boolean; operator_provider?: string; operator_model?: string; operator_cloud?: boolean };
  operator_provider?: { selected?: string; name?: string; explicit?: string; model?: string; vision_model?: string; configured?: boolean; cloud?: boolean; mode?: string };
  providers?: { id: string; name: string; configured: boolean; env?: string }[];
  ollama_reachable?: boolean | null; workspace_root?: string; time?: string;
  brain?: BrainSummary & { port?: number; engine?: BrainEngineStatus };
  gemini?: GeminiStatus;
  providers_status?: ProvidersStatus;
}

// ---- ULTRON Brain (built-in local model) ----
export interface BrainModel {
  id: string; name: string; kind: 'vision' | 'text'; recommended?: boolean;
  description: string; ram_gb: number; ram_note: string; size_bytes: number;
  installed: boolean; partial_bytes: number; running: boolean; downloading: boolean;
  // Optional catalog label fields (newer backends may send some/all of
  // these; the UI renders whatever is present and falls back gracefully):
  badge?: string; badges?: string[]; label?: string; labels?: string[];
  tier?: string; speed?: string; speed_label?: string;
  quality?: string; quality_label?: string; intelligence?: string;
  params?: string; params_b?: number; parameter_count?: string;
  recommended_for?: string; note?: string;
}
/** Brain engine block on /api/brain/status. `preference` is the saved
 *  cpu|gpu choice; `active` is what the running brain actually uses
 *  (may differ, e.g. GPU fell back to CPU — see `message`). */
export interface BrainEngineStatus {
  installed?: boolean; tag?: string; binary?: string;
  preference?: BrainEnginePref | string; active?: BrainEnginePref | string | null;
  message?: string; fallback_message?: string; fallback?: boolean;
  gpu_available?: boolean;
}
/** POST /api/brain/benchmark result. Field aliases are tolerated because
 *  exact naming may vary between backend builds. */
export interface BrainBenchmark {
  ok?: boolean;
  tokens_per_second?: number; tokens_per_sec?: number; tok_per_sec?: number;
  tok_s?: number; tps?: number; speed?: number;
  model?: string; model_id?: string; running_model?: string;
  engine?: string; engine_active?: string; active_engine?: string;
  preference?: string; tokens?: number; duration_ms?: number; elapsed_ms?: number;
  message?: string;
}
export interface BrainDownload {
  model_id: string; phase: string; file: string;
  downloaded_bytes: number; total_bytes: number; percent: number;
}
export interface BrainStatus {
  state: string; error?: string; log_tail?: string | string[]; port: number; base_url: string;
  engine: BrainEngineStatus & { installed: boolean };
  running_model?: string | null; download?: BrainDownload | null;
  models: BrainModel[]; disk_free_bytes?: number; data_dir?: string;
  settings?: Settings;
}

// ---- Opensky Bridge / Skydive Mode (v0.6.0) ----
export type EngineId = 'ultron' | 'opensky'
export type OpenskyDownloadState = 'idle'|'downloading'|'verifying'|'ready'|'error'|'cancelled'
export interface OpenskyDownload {
  state: OpenskyDownloadState | string
  progress_bytes?: number | null; total_bytes?: number | null
  version?: string | null; asset_name?: string | null
  error?: string | null; verified?: boolean | null
}
export interface OpenskyRelease {
  version: string; asset_name?: string | null; size?: number | null
  sha256?: string | null; url?: string | null; checksums_url?: string | null
  published_at?: string | null
}
export interface OpenskyStatus {
  installed: boolean; running: boolean; version?: string | null
  exe_path?: string | null; active_engine: EngineId | string
  download: OpenskyDownload; release: OpenskyRelease | null
  repo_url?: string | null; license?: string | null; author?: string | null
}
export interface OpenskyCheckReleaseResult { release: OpenskyRelease | null }
export interface OpenskySwitchResult { active_engine: EngineId | string; reply?: string; installed?: boolean }
export interface OpenskyActionResult {
  ok?: boolean; reply?: string; message?: string; detail?: string
  installed?: boolean; running?: boolean; active_engine?: EngineId | string
  download?: OpenskyDownload; release?: OpenskyRelease | null; version?: string | null
}
export interface OperatorLocateResult {
  x: number; y: number; provider?: string; model?: string; thought?: string
  // Defensive extras a backend may add; never required.
  moved?: boolean; message?: string; reply?: string
}
/** Reminder shape is backend-defined; every field optional/defensive. */
export interface Reminder {
  id?: number | string; title?: string; text?: string; message?: string
  due_at?: string | null; remind_at?: string | null; time?: string | null
  scheduled_at?: string | null; status?: string; created_at?: string
}

// ---- Call Me (agentring) v0.6.0 — shape is backend-defined, defensive ----
export interface CallMeLastCall {
  at?: string; started_at?: string; ended_at?: string; status?: string
  duration_seconds?: number; transcript?: string | { role?: string; text?: string; content?: string }[]
  summary?: string
}
export interface CallMeSettings {
  auto_call_enabled?: boolean
  triggers?: Record<string, boolean>
  task_completed?: boolean; approval_needed?: boolean; reminder_due?: boolean
  quiet_hours_enabled?: boolean; quiet_hours_start?: string; quiet_hours_end?: string
  quiet_hours?: { enabled?: boolean; start?: string; end?: string }
}
export interface CallMeStatus {
  configured?: boolean; key_saved?: boolean; paired?: boolean; connected?: boolean
  phone?: string; device?: string; plan?: string; message?: string
  last_call?: CallMeLastCall | null; last_transcript?: string | null
  last_message_at?: string | null; settings?: CallMeSettings | null
}
export interface CallMeActionResult {
  ok?: boolean; reply?: string; message?: string; detail?: string; status?: string
}
