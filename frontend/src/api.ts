import type * as T from './types'
export const API_BASE = (import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8000').replace(/\/$/, '')

export class ApiError extends Error { status?: number; constructor(m: string, s?: number){ super(m); this.status=s } }

async function req<R>(path: string, init?: RequestInit): Promise<R> {
  let res: Response
  try { res = await fetch(`${API_BASE}${path}`, { headers: { 'Content-Type': 'application/json' }, ...init }) }
  catch { throw new ApiError(`Cannot reach backend at ${API_BASE}. Is it running?`) }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try { const j = await res.json(); msg = j.detail || j.message || j.error || msg; if (typeof msg !== 'string') msg = JSON.stringify(msg) } catch { try { const t = await res.text(); if (t) msg = t.slice(0,300) } catch {} }
    throw new ApiError(msg, res.status)
  }
  if (res.status === 204) return undefined as R
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('application/json')) return res.json() as Promise<R>
  return (await res.text()) as unknown as R
}
const post = <R,>(p: string, body?: unknown) => req<R>(p, { method: 'POST', body: body===undefined?undefined:JSON.stringify(body) })
const put = <R,>(p: string, body: unknown) => req<R>(p, { method: 'PUT', body: JSON.stringify(body) })
const del = <R,>(p: string) => req<R>(p, { method: 'DELETE' })
const q = (s: string) => encodeURIComponent(s)

export const api = {
  health: () => req<T.Health>('/api/health'),
  status: () => req<T.Status>('/api/status'),
  providers: () => req<T.Provider[]>('/api/providers'),
  settings: () => req<T.Settings>('/api/settings'),
  saveSettings: (s: T.Settings) => put<T.Settings>('/api/settings', s),
  testProvider: (provider?: string, model?: string) => post<T.TestProviderResult>('/api/settings/test-provider', { ...(provider ? { provider } : {}), ...(model ? { model } : {}) }),
  chat: (message: string, conversation_id?: number|string) => post<T.ChatReply>('/api/chat', { message, ...(conversation_id!=null?{conversation_id}:{}) }),
  conversations: () => req<T.Conversation[]>('/api/conversations'),
  conversation: (id: number|string) => req<T.ConversationDetail>(`/api/conversations/${id}`),
  deleteConversation: (id: number|string) => del<void>(`/api/conversations/${id}`),
  memories: () => req<T.Memory[]>('/api/memories'),
  createMemory: (key: string, value: string) => post<T.Memory>('/api/memories', { key, value }),
  updateMemory: (id: number|string, key: string, value: string) => put<T.Memory>(`/api/memories/${id}`, { key, value }),
  deleteMemory: (id: number|string) => del<void>(`/api/memories/${id}`),
  projects: () => req<T.Project[]>('/api/projects'),
  createProject: (p: {name:string;path:string;description:string}) => post<T.Project>('/api/projects', p),
  deleteProject: (id: number|string) => del<void>(`/api/projects/${id}`),
  projectFiles: (id: number|string) => req<{files:T.ProjectFile[]}>(`/api/projects/${id}/files`),
  builderTemplates: () => req<{id:string;description:string}[]>('/api/builder/templates'),
  builderPlan: (template:string,name:string) => post<any>('/api/builder/plan',{template,name}),
  builderCreate: (template:string,name:string,overwrite=false) => post<any>('/api/builder/create',{template,name,confirm:true,overwrite}),
  builderProjects: () => req<any[]>('/api/builder/projects'),
  builderCheck: (slug:string) => req<any>(`/api/builder/projects/${q(slug)}/check`),
  builderFix: (slug:string) => post<any>(`/api/builder/projects/${q(slug)}/fix`,{confirm:true}),
  projectAsk: (id: number|string, question: string) => post<{answer:string;files_used?:string[];mode?:string}>(`/api/projects/${id}/ask`, { question }),
  agents: () => req<T.Agent[]>('/api/agents'),
  runAgent: (id: string, input: string, url?: string, path?: string) => post<T.Task>(`/api/agents/${q(id)}/run`, { input, ...(url?{url}:{}), ...(path?{path}:{}) }),
  tasks: () => req<T.Task[]>('/api/tasks'),
  createTask: (title: string, description: string, agent?: string) => post<T.Task>('/api/tasks', { title, description, ...(agent?{agent}:{}) }),
  approveTask: (id: number|string) => post<T.Task>(`/api/tasks/${id}/approve`, {}),
  rejectTask: (id: number|string) => post<T.Task>(`/api/tasks/${id}/reject`, {}),
  cancelTask: (id: number|string) => post<T.Task>(`/api/tasks/${id}/cancel`, {}),
  automations: () => req<T.Automation[]>('/api/automations'),
  createAutomation: (a: Partial<T.Automation>) => post<T.Automation>('/api/automations', a),
  updateAutomation: (id: number|string, a: Partial<T.Automation>) => put<T.Automation>(`/api/automations/${id}`, a),
  deleteAutomation: (id: number|string) => del<void>(`/api/automations/${id}`),
  runAutomation: (id: number|string) => post<unknown>(`/api/automations/${id}/run`, {}),
  files: (path = '') => req<{path:string;entries:T.FileEntry[]}>(`/api/files?path=${q(path)}`),
  readFile: (path: string) => req<{path:string;content:string;truncated?:boolean}>(`/api/files/read?path=${q(path)}`),
  searchFiles: (query: string) => req<{results:{path:string;line?:number;snippet?:string}[]}>(`/api/files/search?q=${q(query)}`),
  research: (query?: string, url?: string) => post<T.ResearchResult>('/api/research', { ...(query?{query}:{}), ...(url?{url}:{}) }),
  browserFetch: (url: string) => post<{url:string;title?:string;text?:string}>('/api/browser/fetch', { url }),
  computerStatus: () => req<{screenshot_supported?:boolean;mouse_keyboard?:boolean|string;message?:string}>('/api/computer/status'),
  audit: () => req<T.Audit[]>('/api/audit'),
  screenshotUrl: () => `${API_BASE}/api/computer/screenshot`,
  diagnostics: () => req<T.Diagnostics>('/api/diagnostics'),
  ttsVoices: () => req<{voices: T.TtsVoice[]; default: string; needs_internet: boolean}>('/api/tts/voices'),
  tts: async (text: string, voice?: string): Promise<Blob> => {
    let res: Response
    try {
      res = await fetch(`${API_BASE}/api/tts`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, ...(voice ? { voice } : {}) }),
      })
    } catch { throw new ApiError(`Cannot reach backend at ${API_BASE}. Is it running, Sir?`) }
    if (!res.ok) {
      let msg = `Voice failed (${res.status})`
      try { const j = await res.json(); msg = j.detail || msg } catch { /* keep default */ }
      throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status)
    }
    return res.blob()
  },
  brainStatus: () => req<T.BrainStatus>('/api/brain/status'),
  brainDownload: (model_id: string) => post<T.BrainStatus>('/api/brain/download', { model_id }),
  brainCancelDownload: () => post<T.BrainStatus>('/api/brain/download/cancel', {}),
  brainStart: (model_id: string) => post<T.BrainStatus>('/api/brain/start', { model_id }),
  brainDownloadAndStart: (model_id: string) => post<T.BrainStatus>('/api/brain/download-and-start', { model_id }),
  brainStop: () => post<T.BrainStatus>('/api/brain/stop', {}),
  brainUse: (model_id: string) => post<T.BrainStatus>('/api/brain/use', { model_id }),
  brainDeleteModel: (model_id: string) => del<{ok:boolean;status:T.BrainStatus}>(`/api/brain/models/${q(model_id)}`),
  // Real speed test on the running brain; backend returns 400 if stopped.
  brainBenchmark: () => post<T.BrainBenchmark>('/api/brain/benchmark', {}),
  operatorStatus: () => req<T.OperatorStatus>('/api/operator/status'),
  operatorScreenshot: () => post<T.OperatorScreenshot>('/api/operator/screenshot', {}),
  operatorAction: (action: string, params: Record<string, unknown> = {}, approved = false) =>
    post<T.OperatorActionResult>('/api/operator/action', { action, params, approved }),
  operatorActions: (limit = 50) => req<T.OperatorActionLog[]>(`/api/operator/actions?limit=${limit}`),
  operatorStop: () => post<unknown>('/api/operator/stop', {}),
  operatorResetStop: () => post<unknown>('/api/operator/reset-stop', {}),
  createRun: (goal: string, mode: T.OperatorMode, max_steps: number, demo: boolean) =>
    post<T.OperatorRun>('/api/operator/runs', { goal, mode, max_steps, demo }),
  runs: () => req<T.OperatorRun[]>('/api/operator/runs'),
  run: (id: number|string) => req<T.OperatorRun>(`/api/operator/runs/${id}/replay`),
  labReport: (goal: string) => post<T.LabReport>('/api/operator/lab', { goal }),
  selfTest: () => req<T.SelfTest>('/api/self-test'),
  pauseRun: (id: number|string) => post<T.OperatorRun>(`/api/operator/runs/${id}/pause`, {}),
  resumeRun: (id: number|string) => post<T.OperatorRun>(`/api/operator/runs/${id}/resume`, {}),
  stopRun: (id: number|string) => post<T.OperatorRun>(`/api/operator/runs/${id}/stop`, {}),
  approveRun: (id: number|string) => post<T.OperatorRun>(`/api/operator/runs/${id}/approve`, {}),
  rejectRun: (id: number|string) => post<T.OperatorRun>(`/api/operator/runs/${id}/reject`, {}),
  // ---- Opensky Bridge / Skydive Mode (v0.6.0) ----
  openskyStatus: () => req<T.OpenskyStatus>('/api/opensky/status'),
  openskyCheckRelease: () => post<T.OpenskyCheckReleaseResult>('/api/opensky/check-release', {}),
  openskyDownload: () => post<T.OpenskyActionResult>('/api/opensky/download', { confirm: true }),
  openskyCancelDownload: () => post<T.OpenskyActionResult>('/api/opensky/download/cancel', {}),
  openskyInstall: () => post<T.OpenskyActionResult>('/api/opensky/install', { confirm: true }),
  openskyOpen: () => post<T.OpenskyActionResult>('/api/opensky/open', {}),
  openskySwitch: (engine: T.EngineId) => post<T.OpenskySwitchResult>('/api/opensky/switch', { engine }),
  operatorLocate: (target: string, move: boolean) =>
    post<T.OperatorLocateResult>('/api/operator/locate', { target, move }),
  // ---- Reminders (defensive: older backends 404) ----
  reminders: () => req<T.Reminder[] | { reminders: T.Reminder[] }>('/api/reminders'),
  // ---- Call Me (agentring), defensive ----
  callMeStatus: () => req<T.CallMeStatus>('/api/callme/status'),
  callMeTestMessage: () => post<T.CallMeActionResult>('/api/callme/test-message', { confirm: true }),
  callMeCall: () => post<T.CallMeActionResult>('/api/callme/call', { reason: 'Sir pressed Call me now in ULTRON Settings and wants to talk to ULTRON.' }),
  callMeSettings: () => req<T.CallMeSettings | { settings: T.CallMeSettings }>('/api/callme/settings'),
  saveCallMeSettings: async (body: Record<string, unknown>): Promise<unknown> => {
    try { return await post<unknown>('/api/callme/settings', body) }
    catch (e: any) {
      if (e?.status === 404 || e?.status === 405) return put<unknown>('/api/callme/settings', body)
      throw e
    }
  },
  cancelReminder: async (id: number|string): Promise<unknown> => {
    try { return await post<unknown>(`/api/reminders/${q(String(id))}/cancel`, {}) }
    catch (e: any) {
      // Shape not in the contract: fall back to DELETE on 404/405 only.
      if (e?.status === 404 || e?.status === 405) return del<unknown>(`/api/reminders/${q(String(id))}`)
      throw e
    }
  },
}

/** Stream chat via SSE-over-fetch. Calls onDelta per chunk; resolves with final meta. Throws if streaming unavailable. */
export async function streamChat(message: string, conversation_id: number|string|undefined,
  onDelta: (d: string) => void): Promise<{conversation_id?: number|string; mode?: string}> {
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, ...(conversation_id!=null?{conversation_id}:{}) }),
  })
  if (!res.ok || !res.body) throw new ApiError(`Streaming failed (${res.status})`, res.status)
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ''; let meta: {conversation_id?:number|string;mode?:string} = {}
  for (;;) {
    const { done, value } = await reader.read(); if (done) break
    buf += dec.decode(value, { stream: true })
    const lines = buf.split('\n'); buf = lines.pop() || ''
    for (const line of lines) {
      const s = line.trim(); if (!s.startsWith('data:')) continue
      const payload = s.slice(5).trim(); if (!payload || payload === '[DONE]') continue
      try { const j = JSON.parse(payload)
        if (typeof j.delta === 'string') onDelta(j.delta)
        else if (typeof j.reply === 'string') onDelta(j.reply)
        if (j.done || j.conversation_id != null) meta = { conversation_id: j.conversation_id ?? meta.conversation_id, mode: j.mode ?? meta.mode }
      } catch { /* ignore keep-alive lines */ }
    }
  }
  return meta
}
export const errMsg = (e: unknown) => e instanceof Error ? e.message : String(e)
