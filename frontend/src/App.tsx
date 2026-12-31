import { useEffect, useState } from 'react'
import { Bot, Brain, Cpu, FolderGit2, FolderOpen, Globe, LayoutDashboard, Menu, MessagesSquare, MonitorSmartphone, Search, Settings, Timer, X } from 'lucide-react'
import { api, API_BASE } from './api'
import type { Page, Status } from './types'
import { ModeBadge } from './components/ui'
import CommandCenter from './pages/CommandCenter'
import Chat from './pages/Chat'
import Agents from './pages/Agents'
import Projects from './pages/Projects'
import { Research, BrowserPage } from './pages/ResearchBrowser'
import FilesPage from './pages/FilesPage'
import Computer from './pages/Computer'
import Automations from './pages/Automations'
import MemoryPage from './pages/MemoryPage'
import SettingsPage from './pages/SettingsPage'
import BrainPage from './pages/BrainPage'

const NAV: { id: Page; label: string; icon: typeof Bot }[] = [
  { id: 'command', label: 'Command Center', icon: LayoutDashboard },
  { id: 'chat', label: 'AI Chat', icon: MessagesSquare },
  { id: 'brain', label: 'ULTRON Brain', icon: Cpu },
  { id: 'agents', label: 'Agents', icon: Bot },
  { id: 'projects', label: 'Projects', icon: FolderGit2 },
  { id: 'research', label: 'Research', icon: Search },
  { id: 'browser', label: 'Browser', icon: Globe },
  { id: 'files', label: 'Files', icon: FolderOpen },
  { id: 'computer', label: 'Operator', icon: MonitorSmartphone },
  { id: 'automations', label: 'Automations', icon: Timer },
  { id: 'memory', label: 'Memory', icon: Brain },
  { id: 'settings', label: 'Settings', icon: Settings },
]

export default function App() {
  const [page, setPage] = useState<Page>('command')
  const [status, setStatus] = useState<Status | null>(null)
  const [online, setOnline] = useState<boolean | null>(null)
  const [chatPrompt, setChatPrompt] = useState<string | undefined>()
  const [menuOpen, setMenuOpen] = useState(false)
  const [clock, setClock] = useState(new Date())

  useEffect(() => {
    const poll = async () => { try { setStatus(await api.status()); setOnline(true) } catch { setOnline(false) } }
    poll(); const id = setInterval(poll, 5000); return () => clearInterval(id)
  }, [])
  useEffect(() => { const id = setInterval(() => setClock(new Date()), 1000); return () => clearInterval(id) }, [])

  const go = (p: Page) => { setPage(p); setMenuOpen(false) }
  const askChat = (q: string) => { setChatPrompt(q); go('chat') }

  const sidebar = <div className="flex h-full flex-col">
    <div className="flex items-center gap-3 px-5 py-3 lg:flex-col lg:gap-1 lg:px-2 lg:text-center">
      <img src="/ultron.svg" alt="" className="h-9 w-9 rounded-xl shadow-glow"/>
      <div><div className="bg-gradient-to-r from-cyan-300 to-violet-400 bg-clip-text text-lg font-extrabold tracking-[0.18em] text-transparent">ULTRON</div>
      <div className="text-[10px] uppercase tracking-widest text-slate-500">Personal AI</div></div>
    </div>
    <nav className="flex-1 space-y-1 overflow-y-auto px-3 pb-4">
      {NAV.map(n => <button key={n.id} onClick={() => go(n.id)}
        className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition lg:flex-col lg:gap-0.5 lg:px-1 lg:py-[5px] lg:text-center lg:text-[10.5px] lg:leading-tight ${page === n.id
          ? 'bg-gradient-to-r from-cyan-500/20 to-violet-500/15 text-cyan-100 ring-1 ring-cyan-400/30 shadow-glow'
          : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100'}`}>
        <n.icon className={`h-[18px] w-[18px] shrink-0 ${page === n.id ? 'text-cyan-300' : ''}`}/>{n.label}
      </button>)}
    </nav>
    <div className="border-t border-slate-800/80 px-5 py-3 text-xs text-slate-500 lg:px-2 lg:text-center">
      <div className="flex items-center gap-2 lg:justify-center">
        <span className={`h-2 w-2 rounded-full ${online ? 'bg-emerald-400 pulse-dot' : online === false ? 'bg-rose-400' : 'bg-slate-500'}`}/>
        {online ? 'Backend online' : online === false ? 'Backend offline' : 'Checking backend…'}
      </div>
      <div className="mt-1 break-all font-mono text-[10px] lg:hidden xl:block">{API_BASE}</div>
    </div>
  </div>

  return <div className="flex h-full">
    <aside className="hidden w-[104px] shrink-0 border-r border-cyan-400/10 bg-slate-950/70 backdrop-blur-md lg:block">{sidebar}</aside>
    {menuOpen && <div className="fixed inset-0 z-40 lg:hidden">
      <div className="absolute inset-0 bg-black/60" onClick={() => setMenuOpen(false)}/>
      <aside className="absolute left-0 top-0 h-full w-64 border-r border-cyan-400/10 bg-[#070d1d]">{sidebar}</aside>
    </div>}
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="flex items-center gap-3 border-b border-cyan-400/10 bg-slate-950/50 px-4 py-2 backdrop-blur-md sm:px-5">
        <button className="btn-ghost !px-2.5 lg:hidden" onClick={() => setMenuOpen(v => !v)} aria-label="Toggle menu">
          {menuOpen ? <X className="h-4 w-4"/> : <Menu className="h-4 w-4"/>}</button>
        <span className="font-semibold text-white lg:hidden">ULTRON</span>
        <div className="ml-auto flex flex-wrap items-center gap-2 text-sm">
          <span className={`badge ring-1 ${online ? 'bg-emerald-400/15 text-emerald-300 ring-emerald-400/50' : online === false ? 'bg-rose-400/15 text-rose-300 ring-rose-400/50' : 'bg-slate-400/15 text-slate-300 ring-slate-400/40'}`}>
            <span className={`h-2 w-2 rounded-full ${online ? 'bg-emerald-400 pulse-dot' : online === false ? 'bg-rose-400' : 'bg-slate-500'}`}/>
            {online ? 'ONLINE' : online === false ? 'OFFLINE' : 'CHECKING'}
          </span>
          {status?.version && <span className="badge bg-slate-400/15 text-slate-300 ring-1 ring-slate-400/40" title="ULTRON backend version">v{status.version}</span>}
          {status?.provider && <span className="hidden text-slate-400 sm:inline">{status.provider}{status.model ? ` · ${status.model}` : ''}</span>}
          <ModeBadge mode={status?.mode}/>
          <span className="font-mono text-xs text-slate-500">{clock.toLocaleTimeString()}</span>
        </div>
      </header>
      <main className="flex-1 overflow-y-auto px-3 py-3 sm:px-5 lg:px-5">
        <div className="mx-auto max-w-[1560px]" key={page}>
          {page === 'command' && <CommandCenter go={go} askChat={askChat}/>}
          {page === 'brain' && <BrainPage go={go}/>}
          {page === 'chat' && <Chat initialPrompt={chatPrompt} clearInitial={() => setChatPrompt(undefined)}/>}
          {page === 'agents' && <Agents go={go}/>}
          {page === 'projects' && <Projects/>}
          {page === 'research' && <Research/>}
          {page === 'browser' && <BrowserPage/>}
          {page === 'files' && <FilesPage/>}
          {page === 'computer' && <Computer/>}
          {page === 'automations' && <Automations/>}
          {page === 'memory' && <MemoryPage go={go}/>}
          {page === 'settings' && <SettingsPage/>}
        </div>
      </main>
    </div>
  </div>
}
