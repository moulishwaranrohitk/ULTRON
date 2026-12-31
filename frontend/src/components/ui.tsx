import { AlertTriangle, Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'

export const fmtDate = (s?: string | null) => { if (!s) return '—'; const d = new Date(s); return isNaN(d.getTime()) ? s : d.toLocaleString() }
export const fmtSize = (n?: number) => n == null ? '' : n < 1024 ? `${n} B` : n < 1048576 ? `${(n/1024).toFixed(1)} KB` : `${(n/1048576).toFixed(1)} MB`

export function PageHead({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-3 fade-up">
    <div><h1 className="text-2xl font-bold tracking-tight text-white">{title}</h1>{sub && <p className="mt-1 text-sm text-slate-400">{sub}</p>}</div>
    {children && <div className="flex gap-2">{children}</div>}
  </div>
}
export function Loading({ label = 'Loading…' }: { label?: string }) {
  return <div className="flex items-center gap-2 py-8 text-sm text-slate-400"><Loader2 className="h-4 w-4 animate-spin text-cyan-300"/>{label}</div>
}
export function ErrorBox({ msg }: { msg: string }) {
  return <div className="flex gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0"/><span className="whitespace-pre-wrap">{msg}</span></div>
}
export function Empty({ msg }: { msg: string }) {
  return <div className="rounded-xl border border-dashed border-slate-700/70 px-4 py-8 text-center text-sm text-slate-500">{msg}</div>
}
export function ModeBadge({ mode }: { mode?: string }) {
  if (!mode) return null
  if (mode === 'local-demo') return <span className="badge bg-amber-400/15 text-amber-300 ring-1 ring-amber-400/40" title="No AI provider key configured — replies come from the built-in local demo. Add a key in backend/.env (see Settings).">LOCAL DEMO</span>
  return <span className="badge bg-cyan-400/15 text-cyan-300 ring-1 ring-cyan-400/40">{mode}</span>
}
export function StatusBadge({ status }: { status: string }) {
  const map: Record<string,string> = {
    'Completed':'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40',
    'Running':'bg-cyan-400/15 text-cyan-300 ring-cyan-400/40',
    'Planning':'bg-blue-400/15 text-blue-300 ring-blue-400/40',
    'Pending':'bg-slate-400/15 text-slate-300 ring-slate-400/40',
    'Waiting for approval':'bg-amber-400/15 text-amber-300 ring-amber-400/40',
    'Failed':'bg-rose-400/15 text-rose-300 ring-rose-400/40',
    'Cancelled':'bg-slate-500/15 text-slate-400 ring-slate-500/40',
  }
  return <span className={`badge ring-1 ${map[status] || 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>{status}</span>
}
export const TERMINAL = ['Completed','Failed','Cancelled']
