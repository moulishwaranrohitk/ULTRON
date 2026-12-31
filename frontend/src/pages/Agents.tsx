import { useEffect, useState } from 'react'
import { Bot, Play, ArrowRight, ShieldAlert } from 'lucide-react'
import { api, errMsg } from '../api'
import type { Agent, Page, Task } from '../types'
import { PageHead, Loading, ErrorBox, Empty } from '../components/ui'
import TaskList from '../components/TaskList'

function AgentCard({ agent, go }: { agent: Agent; go: (p: Page) => void }) {
  const [input, setInput] = useState(''); const [url, setUrl] = useState(''); const [path, setPath] = useState('')
  const [task, setTask] = useState<Task | null>(null); const [busy, setBusy] = useState(false); const [error, setError] = useState('')
  const isComputer = /computer/i.test(agent.id + agent.name)
  const run = async () => {
    if (!input.trim()) return
    setBusy(true); setError('')
    try { setTask(await api.runAgent(agent.id, input.trim(), url.trim() || undefined, path.trim() || undefined)) }
    catch (e) { setError(errMsg(e)) } finally { setBusy(false) }
  }
  const refresh = async () => { try { const all = await api.tasks(); const t = all.find(x => String(x.id) === String(task?.id)); if (t) setTask(t) } catch {} }
  return <div className="glass flex flex-col p-5">
    <div className="flex items-center gap-2"><Bot className="h-5 w-5 text-cyan-300"/><h3 className="font-semibold text-white">{agent.name}</h3>
      {agent.status && <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40">{agent.status}</span>}</div>
    {agent.description && <p className="mt-1.5 text-sm text-slate-400">{agent.description}</p>}
    {!!agent.capabilities?.length && <div className="mt-2 flex flex-wrap gap-1.5">{agent.capabilities.map(c =>
      <span key={c} className="badge bg-violet-400/10 text-violet-300 ring-1 ring-violet-400/30">{c}</span>)}</div>}
    {isComputer && <p className="mt-3 flex gap-2 rounded-lg border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-200">
      <ShieldAlert className="h-4 w-4 shrink-0"/>Limited: screenshot/status only for now. Mouse &amp; keyboard control is not yet available — see Computer Control.</p>}
    <div className="mt-4 space-y-2">
      <div><label className="label">Task for this agent</label>
        <textarea className="input" rows={2} placeholder="Describe what to do…" value={input} onChange={e => setInput(e.target.value)}/></div>
      <div className="grid gap-2 sm:grid-cols-2">
        <input className="input" placeholder="URL (optional)" value={url} onChange={e => setUrl(e.target.value)}/>
        <input className="input" placeholder="File/folder path (optional)" value={path} onChange={e => setPath(e.target.value)}/>
      </div>
      <button className="btn-primary" disabled={busy || !input.trim()} onClick={run}><Play className="h-4 w-4"/>{busy ? 'Starting…' : 'Run agent'}</button>
    </div>
    {error && <div className="mt-3"><ErrorBox msg={error}/></div>}
    {task && <div className="mt-4">
      <TaskList tasks={[task]} onChanged={refresh}/>
      <button className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-cyan-300 hover:underline" onClick={() => go('command')}>
        View all tasks in Command Center <ArrowRight className="h-4 w-4"/></button>
    </div>}
  </div>
}

export default function Agents({ go }: { go: (p: Page) => void }) {
  const [agents, setAgents] = useState<Agent[] | null>(null); const [error, setError] = useState('')
  useEffect(() => { api.agents().then(a => setAgents(Array.isArray(a) ? a : [])).catch(e => { setError(errMsg(e)); setAgents([]) }) }, [])
  return <div>
    <PageHead title="Agents" sub="Specialist agents. Running one creates a real task — risky steps pause for your approval."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    {agents === null ? <Loading label="Loading agents…"/> : agents.length === 0 ? <Empty msg="No agents returned by the backend."/>
    : <div className="grid gap-5 lg:grid-cols-2">{agents.map(a => <AgentCard key={a.id} agent={a} go={go}/>)}</div>}
  </div>
}
