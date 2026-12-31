import { useCallback, useEffect, useState } from 'react'
import { Play, Plus, Trash2, Timer } from 'lucide-react'
import { api, errMsg } from '../api'
import type { Automation } from '../types'
import { PageHead, Loading, ErrorBox, Empty, fmtDate } from '../components/ui'

const ACTION_TYPES = [
  { value: 'task', label: 'task — create & run a task from the payload' },
  { value: 'memory_note', label: 'memory_note — save payload as a memory note' },
  { value: 'status_check', label: 'status_check — record a system status check' },
]

export default function Automations() {
  const [items, setItems] = useState<Automation[] | null>(null)
  const [name, setName] = useState(''); const [desc, setDesc] = useState('')
  const [minutes, setMinutes] = useState(60); const [action, setAction] = useState('task'); const [payload, setPayload] = useState('')
  const [error, setError] = useState(''); const [notice, setNotice] = useState('')

  const load = useCallback(async () => { try { const a = await api.automations(); setItems(Array.isArray(a) ? a : []) } catch (e) { setError(errMsg(e)); setItems([]) } }, [])
  useEffect(() => { load() }, [load])

  const create = async () => {
    if (!name.trim() || minutes < 1) return
    setError('')
    try {
      await api.createAutomation({ name: name.trim(), description: desc.trim(), schedule_minutes: minutes, action_type: action, payload: payload.trim(), enabled: true })
      setName(''); setDesc(''); setPayload(''); load()
    } catch (e) { setError(errMsg(e)) }
  }
  const toggle = async (a: Automation) => { try { await api.updateAutomation(a.id, { ...a, enabled: !a.enabled }); load() } catch (e) { setError(errMsg(e)) } }
  const runNow = async (a: Automation) => {
    setNotice('')
    try { await api.runAutomation(a.id); setNotice(`“${a.name}” ran just now.`); load() } catch (e) { setError(errMsg(e)) }
  }
  const remove = async (a: Automation) => {
    if (!confirm(`Delete automation “${a.name}”?`)) return
    try { await api.deleteAutomation(a.id); load() } catch (e) { setError(errMsg(e)) }
  }

  return <div>
    <PageHead title="Automations" sub="Things ULTRON repeats on a schedule while the backend is running."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    {notice && <p className="mb-4 text-sm text-emerald-300">{notice}</p>}
    <div className="glass mb-5 p-5">
      <h2 className="mb-3 font-semibold text-white">New automation</h2>
      <div className="grid gap-3 md:grid-cols-2">
        <div><label className="label">Name</label><input className="input" placeholder="Morning briefing" value={name} onChange={e => setName(e.target.value)}/></div>
        <div><label className="label">Description</label><input className="input" placeholder="Optional" value={desc} onChange={e => setDesc(e.target.value)}/></div>
        <div><label className="label">Run every (minutes)</label><input className="input" type="number" min={1} value={minutes} onChange={e => setMinutes(Number(e.target.value))}/></div>
        <div><label className="label">Action type</label>
          <select className="input" value={action} onChange={e => setAction(e.target.value)}>{ACTION_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}</select></div>
        <div className="md:col-span-2"><label className="label">Payload (what to do — e.g. the prompt/question)</label>
          <textarea className="input" rows={2} placeholder="e.g. Give me today's date and a short status summary" value={payload} onChange={e => setPayload(e.target.value)}/></div>
      </div>
      <button className="btn-primary mt-4" disabled={!name.trim() || minutes < 1} onClick={create}><Plus className="h-4 w-4"/>Create automation</button>
    </div>
    {items === null ? <Loading/> : items.length === 0 ? <Empty msg="No automations yet — create your first one above."/> :
    <div className="space-y-3">{items.map(a => <div key={a.id} className="glass flex flex-wrap items-center gap-4 p-5">
      <Timer className="h-5 w-5 shrink-0 text-cyan-300"/>
      <div className="min-w-[220px] flex-1">
        <div className="flex flex-wrap items-center gap-2"><span className="font-medium text-white">{a.name}</span>
          <span className="badge bg-violet-400/15 text-violet-300 ring-1 ring-violet-400/40">{a.action_type}</span>
          <span className={`badge ring-1 ${a.enabled ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/40' : 'bg-slate-400/15 text-slate-400 ring-slate-400/40'}`}>{a.enabled ? 'enabled' : 'disabled'}</span></div>
        {a.description && <p className="mt-0.5 text-sm text-slate-400">{a.description}</p>}
        <p className="mt-1 text-xs text-slate-500">Every {a.schedule_minutes} min · ran {a.run_count ?? 0}× · last: {fmtDate(a.last_run_at)} · next: {fmtDate(a.next_run_at)}</p>
        {a.payload && <p className="mt-1 truncate text-xs text-slate-500">Payload: {a.payload}</p>}
      </div>
      <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300" title={a.enabled ? 'Disable' : 'Enable'}>
        <input type="checkbox" className="h-4 w-4 accent-cyan-400" checked={a.enabled} onChange={() => toggle(a)}/>Enabled</label>
      <button className="btn-ghost" onClick={() => runNow(a)}><Play className="h-4 w-4"/>Run now</button>
      <button className="btn-danger" onClick={() => remove(a)}><Trash2 className="h-4 w-4"/>Delete</button>
    </div>)}</div>}
  </div>
}
