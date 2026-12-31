import { useState } from 'react'
import { Check, X, Ban } from 'lucide-react'
import { api, errMsg } from '../api'
import type { Task } from '../types'
import { StatusBadge, TERMINAL, fmtDate } from './ui'

export default function TaskList({ tasks, onChanged, compact }: { tasks: Task[]; onChanged?: () => void; compact?: boolean }) {
  const [busy, setBusy] = useState<string | number | null>(null)
  const [error, setError] = useState('')
  const act = async (id: string | number, fn: (id: string | number) => Promise<unknown>) => {
    setBusy(id); setError('')
    try { await fn(id); onChanged?.() } catch (e) { setError(errMsg(e)) } finally { setBusy(null) }
  }
  if (!tasks.length) return <p className="py-4 text-sm text-slate-500">No tasks yet. Run an agent or use “Create task”.</p>
  return <div className="space-y-3">
    {error && <p className="text-sm text-rose-300">{error}</p>}
    {tasks.map(t => <div key={t.id} className="rounded-xl border border-slate-700/50 bg-slate-950/40 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-slate-100">{t.title}</span>
        <StatusBadge status={t.status}/>
        {t.agent && <span className="badge bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/40">{t.agent}</span>}
        <span className="ml-auto text-xs text-slate-500">{fmtDate(t.created_at)}</span>
      </div>
      {t.description && !compact && <p className="mt-1 text-sm text-slate-400">{t.description}</p>}
      {typeof t.progress === 'number' && <div className="mt-3">
        <div className="h-2 overflow-hidden rounded-full bg-slate-800"><div className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-violet-500 transition-all duration-500" style={{ width: `${Math.min(100, Math.max(0, t.progress))}%` }}/></div>
        <div className="mt-1 text-xs text-slate-500">{Math.round(t.progress)}%</div>
      </div>}
      {!!t.steps?.length && !compact && <ul className="mt-3 space-y-1 text-sm">
        {t.steps.map((s, i) => <li key={i} className="flex gap-2 text-slate-300"><span className="text-cyan-300">•</span><span>{s.name} <span className="text-slate-500">— {s.status}{s.detail ? `: ${s.detail}` : ''}</span></span></li>)}
      </ul>}
      {t.result && <pre className="mt-3 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-900/80 p-3 text-sm text-slate-200">{t.result}</pre>}
      <div className="mt-3 flex flex-wrap gap-2">
        {t.status === 'Waiting for approval' && <>
          <button className="btn-primary" disabled={busy === t.id} onClick={() => act(t.id, api.approveTask)}><Check className="h-4 w-4"/>Approve</button>
          <button className="btn-danger" disabled={busy === t.id} onClick={() => act(t.id, api.rejectTask)}><X className="h-4 w-4"/>Reject</button>
        </>}
        {!TERMINAL.includes(t.status) && <button className="btn-ghost" disabled={busy === t.id} onClick={() => act(t.id, api.cancelTask)}><Ban className="h-4 w-4"/>Cancel task</button>}
      </div>
    </div>)}
  </div>
}
