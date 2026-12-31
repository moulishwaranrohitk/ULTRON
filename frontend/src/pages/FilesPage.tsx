import { useCallback, useEffect, useState } from 'react'
import { ArrowUp, File, Folder, Search } from 'lucide-react'
import { api, errMsg } from '../api'
import type { FileEntry } from '../types'
import { PageHead, Loading, ErrorBox, fmtSize } from '../components/ui'

export default function FilesPage() {
  const [path, setPath] = useState(''); const [entries, setEntries] = useState<FileEntry[]>([])
  const [loading, setLoading] = useState(true); const [error, setError] = useState('')
  const [file, setFile] = useState<{path:string;content:string;truncated?:boolean} | null>(null)
  const [query, setQuery] = useState(''); const [results, setResults] = useState<{path:string;line?:number;snippet?:string}[] | null>(null)
  const [searching, setSearching] = useState(false)

  const browse = useCallback(async (p: string) => {
    setLoading(true); setError('')
    try { const r = await api.files(p); setPath(r.path ?? p); setEntries(r.entries || []) }
    catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])
  useEffect(() => { browse('') }, [browse])

  const up = () => {
    const parts = path.replace(/[\\/]+$/, '').split(/[\\/]/); parts.pop()
    browse(parts.join(path.includes('\\') ? '\\' : '/'))
  }
  const open = async (e: FileEntry) => {
    if (e.is_dir) { browse(e.path); return }
    setError('')
    try { setFile(await api.readFile(e.path)) } catch (err) { setError(errMsg(err)) }
  }
  const search = async () => {
    if (!query.trim()) return
    setSearching(true); setError('')
    try { const r = await api.searchFiles(query.trim()); setResults(r.results || []) }
    catch (e) { setError(errMsg(e)) } finally { setSearching(false) }
  }

  return <div>
    <PageHead title="Files" sub="Browse and read files inside ULTRON's workspace (set in Settings). Reading only — nothing is changed here."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    <div className="glass mb-5 flex gap-2 p-4">
      <input className="input" placeholder="Search file contents…" value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => e.key === 'Enter' && search()}/>
      <button className="btn-primary shrink-0" disabled={searching || !query.trim()} onClick={search}><Search className="h-4 w-4"/>{searching ? 'Searching…' : 'Search'}</button>
      {results !== null && <button className="btn-ghost shrink-0" onClick={() => setResults(null)}>Clear</button>}
    </div>
    {results !== null && <div className="glass mb-5 p-5">
      <h2 className="mb-3 font-semibold text-white">{results.length} result{results.length === 1 ? '' : 's'} for “{query}”</h2>
      {results.length === 0 ? <p className="text-sm text-slate-500">No matches.</p> :
      <ul className="max-h-80 space-y-2 overflow-auto text-sm">{results.map((r, i) =>
        <li key={i}><button className="break-all font-mono text-cyan-300 hover:underline" onClick={() => open({ name: r.path, path: r.path, is_dir: false })}>{r.path}{r.line != null ? `:${r.line}` : ''}</button>
        {r.snippet && <div className="truncate font-mono text-xs text-slate-500">{r.snippet}</div>}</li>)}</ul>}
    </div>}
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="glass p-5">
        <div className="flex items-center gap-2">
          <button className="btn-ghost !px-2.5" onClick={up} title="Go to parent folder"><ArrowUp className="h-4 w-4"/></button>
          <span className="break-all font-mono text-sm text-slate-300">{path || '(workspace root)'}</span>
        </div>
        {loading ? <Loading label="Reading folder…"/> : entries.length === 0 ? <p className="py-6 text-sm text-slate-500">Empty folder.</p> :
        <ul className="mt-3 max-h-[55vh] space-y-0.5 overflow-auto">
          {entries.map((e, i) => <li key={i}>
            <button className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm text-slate-200 transition hover:bg-slate-800/60" onClick={() => open(e)}>
              {e.is_dir ? <Folder className="h-4 w-4 shrink-0 text-cyan-300"/> : <File className="h-4 w-4 shrink-0 text-slate-500"/>}
              <span className="break-all">{e.name}</span>
              {!e.is_dir && <span className="ml-auto shrink-0 text-xs text-slate-600">{fmtSize(e.size)}</span>}
            </button></li>)}
        </ul>}
      </div>
      <div className="glass p-5">
        <h2 className="font-semibold text-white">{file ? 'File contents' : 'Select a file'}</h2>
        {file ? <>
          <p className="mt-1 break-all font-mono text-xs text-slate-500">{file.path}{file.truncated ? ' · truncated by backend (file too large to show fully)' : ''}</p>
          <pre className="mt-3 max-h-[55vh] overflow-auto whitespace-pre-wrap rounded-xl bg-slate-950/60 p-4 font-mono text-[13px] leading-relaxed text-slate-200">{file.content || '(empty file)'}</pre>
        </> : <p className="py-6 text-sm text-slate-500">Click a file on the left to read it here. Click a folder to open it.</p>}
      </div>
    </div>
  </div>
}
