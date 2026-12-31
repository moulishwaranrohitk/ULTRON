import { useCallback, useEffect, useState } from 'react'
import { FolderGit2, File, Folder, Plus, Send, Trash2, Hammer, Eye, Wrench, CheckCircle2 } from 'lucide-react'
import { api, errMsg, API_BASE } from '../api'
import type { Project, ProjectFile } from '../types'
import { PageHead, Loading, ErrorBox, Empty, ModeBadge, fmtSize } from '../components/ui'


function BuilderCard() {
  const [templates, setTemplates] = useState<{id:string;description:string}[]>([])
  const [template, setTemplate] = useState('portfolio')
  const [bname, setBname] = useState('My Portfolio')
  const [built, setBuilt] = useState<any[]>([])
  const [msg, setMsg] = useState(''); const [busy, setBusy] = useState(false)
  const loadBuilt = useCallback(async () => { try { setBuilt(await api.builderProjects()) } catch {} }, [])
  useEffect(() => { api.builderTemplates().then(setTemplates).catch(() => {}); loadBuilt() }, [loadBuilt])
  const create = async () => {
    if (!confirm(`Create '${bname}' (${template}) files in projects-built, Sir?`)) return
    setBusy(true); setMsg('')
    try { const r = await api.builderCreate(template, bname.trim() || template)
      setMsg(`Done, Sir — created in ${r.folder}. Check ${r.check?.ok ? 'passed' : 'found issues'}.`); loadBuilt() }
    catch (e) { setMsg(errMsg(e)) } finally { setBusy(false) }
  }
  const checkFix = async (slug: string, fix: boolean) => {
    setBusy(true); setMsg('')
    try { const r = fix ? await api.builderFix(slug) : await api.builderCheck(slug)
      const c = fix ? r.check : r
      setMsg(c.ok ? `${slug}: check passed, Sir.` : `${slug}: ${(c.issues || []).join(' ')}`) }
    catch (e) { setMsg(errMsg(e)) } finally { setBusy(false) }
  }
  return <div className="glass mb-5 p-5">
    <h2 className="flex items-center gap-2 font-semibold text-white"><Hammer className="h-5 w-5 text-cyan-300"/>Builder Agent</h2>
    <p className="mt-1 text-sm text-slate-400">ULTRON creates real website files (index.html, style.css, app.js), checks them, and previews them here. Or say in chat: “build a portfolio website” / “todo app create pannu”.</p>
    <div className="mt-4 grid gap-3 md:grid-cols-[1fr_1.2fr_auto] md:items-end">
      <div><label className="label">Template</label>
        <select className="input" value={template} onChange={e => setTemplate(e.target.value)}>
          {templates.map(t => <option key={t.id} value={t.id}>{t.id} — {t.description}</option>)}
        </select></div>
      <div><label className="label">Project name</label><input className="input" value={bname} onChange={e => setBname(e.target.value)}/></div>
      <button className="btn-primary" disabled={busy} onClick={create}><Hammer className="h-4 w-4"/>{busy ? 'Building…' : 'Build it, Sir'}</button>
    </div>
    {msg && <p className="mt-3 break-all text-sm text-cyan-200">{msg}</p>}
    {built.length > 0 && <ul className="mt-4 space-y-2">{built.map((b: any) =>
      <li key={b.slug} className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-700/60 px-3 py-2 text-sm">
        <span className="font-medium text-white">{b.name}</span><span className="text-slate-500">{b.template}</span>
        <span className="ml-auto flex gap-2">
          <a className="btn-ghost !py-1" href={`${API_BASE}${b.preview_url}`} target="_blank" rel="noreferrer"><Eye className="h-4 w-4"/>Preview</a>
          <button className="btn-ghost !py-1" disabled={busy} onClick={() => checkFix(b.slug, false)}><CheckCircle2 className="h-4 w-4"/>Check</button>
          <button className="btn-ghost !py-1" disabled={busy} onClick={() => checkFix(b.slug, true)}><Wrench className="h-4 w-4"/>Fix</button>
        </span></li>)}</ul>}
  </div>
}

export default function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null)
  const [name, setName] = useState(''); const [path, setPath] = useState(''); const [desc, setDesc] = useState('')
  const [selected, setSelected] = useState<Project | null>(null)
  const [files, setFiles] = useState<ProjectFile[]>([]); const [filesLoading, setFilesLoading] = useState(false)
  const [question, setQuestion] = useState(''); const [answer, setAnswer] = useState<{answer:string;files_used?:string[];mode?:string} | null>(null)
  const [asking, setAsking] = useState(false); const [error, setError] = useState('')

  const load = useCallback(async () => { try { const p = await api.projects(); setProjects(Array.isArray(p) ? p : []) } catch (e) { setError(errMsg(e)); setProjects([]) } }, [])
  useEffect(() => { load() }, [load])

  const create = async () => {
    if (!name.trim() || !path.trim()) return
    setError('')
    try { await api.createProject({ name: name.trim(), path: path.trim(), description: desc.trim() }); setName(''); setPath(''); setDesc(''); load() }
    catch (e) { setError(errMsg(e)) }
  }
  const select = async (p: Project) => {
    setSelected(p); setAnswer(null); setFiles([]); setFilesLoading(true); setError('')
    try { const r = await api.projectFiles(p.id); setFiles(r.files || []) } catch (e) { setError(errMsg(e)) } finally { setFilesLoading(false) }
  }
  const remove = async (p: Project) => {
    if (!confirm(`Remove project “${p.name}” from ULTRON? (Your files on disk are not deleted.)`)) return
    try { await api.deleteProject(p.id); if (selected?.id === p.id) setSelected(null); load() } catch (e) { setError(errMsg(e)) }
  }
  const ask = async () => {
    if (!selected || !question.trim()) return
    setAsking(true); setError('')
    try { setAnswer(await api.projectAsk(selected.id, question.trim())) } catch (e) { setError(errMsg(e)) } finally { setAsking(false) }
  }

  return <div>
    <PageHead title="Projects" sub="Point ULTRON at a folder on your PC, browse its files, and ask questions about the code."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    <BuilderCard/>
    <div className="glass mb-5 grid gap-3 p-5 md:grid-cols-[1fr_1.4fr_1fr_auto] md:items-end">
      <div><label className="label">Name</label><input className="input" placeholder="My project" value={name} onChange={e => setName(e.target.value)}/></div>
      <div><label className="label">Folder path on this PC</label><input className="input font-mono" placeholder="C:\Users\mouli\Documents\ULTRON" value={path} onChange={e => setPath(e.target.value)}/></div>
      <div><label className="label">Description</label><input className="input" placeholder="Optional" value={desc} onChange={e => setDesc(e.target.value)}/></div>
      <button className="btn-primary" disabled={!name.trim() || !path.trim()} onClick={create}><Plus className="h-4 w-4"/>Add project</button>
    </div>
    {projects === null ? <Loading/> : projects.length === 0 ? <Empty msg="No projects yet — add one above with its folder path."/> :
    <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
      <div className="space-y-3">
        {projects.map(p => <div key={p.id} className={`glass cursor-pointer p-4 transition hover:border-cyan-400/40 ${selected?.id === p.id ? '!border-cyan-400/60' : ''}`} onClick={() => select(p)}>
          <div className="flex items-center gap-2"><FolderGit2 className="h-4 w-4 text-cyan-300"/><span className="font-medium text-white">{p.name}</span>
            <button className="ml-auto text-slate-500 hover:text-rose-300" title="Remove project" onClick={e => { e.stopPropagation(); remove(p) }}><Trash2 className="h-4 w-4"/></button></div>
          <p className="mt-1 break-all font-mono text-xs text-slate-500">{p.path}</p>
          {p.description && <p className="mt-1 text-sm text-slate-400">{p.description}</p>}
        </div>)}
      </div>
      <div className="glass p-5">
        {!selected ? <p className="text-sm text-slate-500">Select a project to see its files and ask questions.</p> : <>
          <h2 className="font-semibold text-white">{selected.name} — files</h2>
          {filesLoading ? <Loading label="Reading folder…"/> : files.length === 0 ? <p className="py-4 text-sm text-slate-500">No files returned (empty folder, or path not readable by the backend).</p> :
          <ul className="mt-3 max-h-72 space-y-1 overflow-auto font-mono text-[13px]">
            {files.map((f, i) => <li key={i} className="flex items-center gap-2 text-slate-300">
              {f.is_dir ? <Folder className="h-4 w-4 shrink-0 text-cyan-300"/> : <File className="h-4 w-4 shrink-0 text-slate-500"/>}
              <span className="break-all">{f.path}</span>{!f.is_dir && <span className="ml-auto shrink-0 text-xs text-slate-600">{fmtSize(f.size)}</span>}</li>)}
          </ul>}
          <div className="mt-5 border-t border-slate-700/50 pt-4">
            <label className="label">Ask about this project</label>
            <div className="flex gap-2">
              <input className="input" placeholder="e.g. What does the main file do?" value={question} onChange={e => setQuestion(e.target.value)} onKeyDown={e => e.key === 'Enter' && ask()}/>
              <button className="btn-primary shrink-0" disabled={asking || !question.trim()} onClick={ask}><Send className="h-4 w-4"/>{asking ? 'Asking…' : 'Ask'}</button>
            </div>
            {answer && <div className="mt-4 rounded-xl border border-slate-700/60 bg-slate-950/50 p-4">
              <div className="mb-2"><ModeBadge mode={answer.mode}/></div>
              <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-100">{answer.answer}</p>
              {!!answer.files_used?.length && <p className="mt-3 text-xs text-slate-500">Files used: {answer.files_used.join(', ')}</p>}
            </div>}
          </div>
        </>}
      </div>
    </div>}
  </div>
}
