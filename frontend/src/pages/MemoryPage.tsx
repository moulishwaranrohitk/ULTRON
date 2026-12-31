import { useCallback, useEffect, useState } from 'react'
import { Brain, Pencil, Plus, Trash2, X, Check } from 'lucide-react'
import { api, errMsg } from '../api'
import type { Conversation, Memory, Page } from '../types'
import { PageHead, Loading, ErrorBox, Empty, fmtDate } from '../components/ui'

export default function MemoryPage({ go }: { go: (p: Page) => void }) {
  const [memories, setMemories] = useState<Memory[] | null>(null)
  const [convs, setConvs] = useState<Conversation[]>([])
  const [key, setKey] = useState(''); const [value, setValue] = useState('')
  const [editId, setEditId] = useState<number | string | null>(null)
  const [editKey, setEditKey] = useState(''); const [editValue, setEditValue] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try { const m = await api.memories(); setMemories(Array.isArray(m) ? m : []) } catch (e) { setError(errMsg(e)); setMemories([]) }
    try { const c = await api.conversations(); setConvs(Array.isArray(c) ? c : []) } catch {}
  }, [])
  useEffect(() => { load() }, [load])

  const create = async () => {
    if (!key.trim()) return
    setError('')
    try { await api.createMemory(key.trim(), value.trim()); setKey(''); setValue(''); load() } catch (e) { setError(errMsg(e)) }
  }
  const saveEdit = async () => {
    if (editId == null) return
    try { await api.updateMemory(editId, editKey.trim(), editValue.trim()); setEditId(null); load() } catch (e) { setError(errMsg(e)) }
  }
  const remove = async (m: Memory) => {
    if (!confirm(`Forget “${m.key}”? ULTRON will no longer remember this.`)) return
    try { await api.deleteMemory(m.id); load() } catch (e) { setError(errMsg(e)) }
  }

  return <div>
    <PageHead title="Memory" sub="Facts ULTRON remembers about you, stored in its local database."/>
    {error && <div className="mb-4"><ErrorBox msg={error}/></div>}
    <div className="glass mb-5 grid gap-3 p-5 md:grid-cols-[1fr_1.6fr_auto] md:items-end">
      <div><label className="label">Key</label><input className="input" placeholder="e.g. favourite_colour" value={key} onChange={e => setKey(e.target.value)}/></div>
      <div><label className="label">Value</label><input className="input" placeholder="e.g. cyan" value={value} onChange={e => setValue(e.target.value)} onKeyDown={e => e.key === 'Enter' && create()}/></div>
      <button className="btn-primary" disabled={!key.trim()} onClick={create}><Plus className="h-4 w-4"/>Remember</button>
    </div>
    {memories === null ? <Loading/> : memories.length === 0 ? <Empty msg="ULTRON doesn't remember anything yet — add a fact above."/> :
    <div className="glass overflow-x-auto p-2">
      <table className="w-full text-left text-sm">
        <thead><tr className="text-xs uppercase tracking-wider text-slate-500">
          <th className="px-3 py-2">Key</th><th className="px-3 py-2">Value</th><th className="px-3 py-2">Updated</th><th className="px-3 py-2 text-right">Actions</th></tr></thead>
        <tbody>{memories.map(m => editId === m.id ?
          <tr key={m.id} className="border-t border-slate-800">
            <td className="px-3 py-2"><input className="input" value={editKey} onChange={e => setEditKey(e.target.value)}/></td>
            <td className="px-3 py-2"><input className="input" value={editValue} onChange={e => setEditValue(e.target.value)}/></td>
            <td className="px-3 py-2 text-slate-500">{fmtDate(m.updated_at || m.created_at)}</td>
            <td className="px-3 py-2"><div className="flex justify-end gap-2">
              <button className="btn-primary !px-3" onClick={saveEdit}><Check className="h-4 w-4"/>Save</button>
              <button className="btn-ghost !px-3" onClick={() => setEditId(null)}><X className="h-4 w-4"/>Cancel</button></div></td>
          </tr> :
          <tr key={m.id} className="border-t border-slate-800 hover:bg-slate-800/30">
            <td className="px-3 py-3 font-mono text-cyan-200">{m.key}</td>
            <td className="px-3 py-3 text-slate-200">{m.value}</td>
            <td className="px-3 py-3 text-slate-500">{fmtDate(m.updated_at || m.created_at)}</td>
            <td className="px-3 py-3"><div className="flex justify-end gap-2">
              <button className="btn-ghost !px-3" onClick={() => { setEditId(m.id); setEditKey(m.key); setEditValue(m.value) }}><Pencil className="h-4 w-4"/>Edit</button>
              <button className="btn-danger !px-3" onClick={() => remove(m)}><Trash2 className="h-4 w-4"/>Forget</button></div></td>
          </tr>)}
        </tbody>
      </table>
    </div>}
    <div className="glass mt-5 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-white"><Brain className="h-5 w-5 text-violet-300"/>Conversations</h2>
      <p className="mt-2 text-sm text-slate-400">ULTRON has {convs.length} saved conversation{convs.length === 1 ? '' : 's'}. Open, continue or delete them in AI Chat.</p>
      <button className="btn-ghost mt-3" onClick={() => go('chat')}>Open AI Chat</button>
    </div>
  </div>
}
