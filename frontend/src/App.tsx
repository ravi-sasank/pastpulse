import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, MotionConfig, motion } from 'motion/react'
import {
  BrainCircuit, ClipboardList, GraduationCap, LoaderCircle, Plus, Search, ChevronRight, Keyboard, Printer, TriangleAlert, Unplug, UserPlus,
} from 'lucide-react'
import { api, ApiError } from './api'
import { BACKEND_VERSION, NAME } from './brand'
import {
  ClearDialog, Dialog, HandoverDialog, NoteDialog, PatientDialog, ResultsDialog, TreatmentDialog, WrongDialog,
} from './dialogs'
import { dollars, inRange } from './format'
import Home from './Home'
import Intro, { shouldPlayIntro } from './Intro'
import Patient, { type ReplayState } from './Patient'
import Proof from './Proof'
import Patients from './Patients'
import Compare from './Compare'
import Palette, { type Jump } from './Palette'
import Toasts, { type Toast } from './Toasts'
import TopNav, { type Page } from './TopNav'
import { wardStatus } from './wardStatus'
import WardHandover from './WardHandover'
import type {
  Alert, Card, HandoverNote, PatientView, RememberedEvent, TestInfo, Trace, Usage, WardHandover as Ward,
} from './types'

export type DialogState =
  | { type: 'clear'; alert: Alert }
  | { type: 'wrong'; event: RememberedEvent }
  | { type: 'results' }
  | { type: 'note' }
  | { type: 'patient' }
  | { type: 'treatment' }
  | { type: 'handover'; note: HandoverNote }
  | { type: 'keys' }
  | { type: 'find' }

// The whole ward in one line: one segment for each patient, then the counts in words.
function WardSummary({ cards, memoryOn }: { cards: Card[]; memoryOn: boolean }) {
  const count = (test: (card: Card) => boolean) => cards.filter(test).length
  const parts = memoryOn
    ? [
        [count((c) => c.status === 'review'), 'to review'],
        [count((c) => c.status === 'clear'), 'clear'],
        [count((c) => c.status === 'not_checked'), 'not read'],
        [count((c) => c.status === 'memory_unavailable'), 'unavailable'],
      ]
    : [[count((c) => !inRange(c)), 'out of range'], [count(inRange), 'in range']]
  return (
    <div className="ward-sum">
      <div className="ward-bar" aria-hidden="true">
        {cards.map((card) => <i key={card.id} className={wardStatus(card, memoryOn).tone} />)}
      </div>
      <p>{parts.filter(([n]) => n).map(([n, text]) => `${n} ${text}`).join(', ')}</p>
    </div>
  )
}

function useTheme() {
  const [theme, setTheme] = useState(() => {
    try { return localStorage.getItem('theme') ?? 'night' } catch { return 'night' }
  })
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('theme', theme) } catch { /* private window */ }
  }, [theme])
  return [theme, () => setTheme(theme === 'night' ? 'day' : 'night')] as const
}

const PAGES = ['patients', 'handover', 'tested', 'compare']

export default function App() {
  const [theme, switchTheme] = useTheme()
  const [intro, setIntro] = useState(shouldPlayIntro)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [cards, setCards] = useState<Card[]>([])
  const [tests, setTests] = useState<TestInfo[]>([])
  // Where we are. A link such as #venkat opens that patient. #handover and #tested open those pages.
  const start0 = decodeURIComponent(location.hash.slice(1))
  const [page, setPage] = useState<Page>(() =>
    PAGES.includes(start0) ? (start0 as Page) : start0 && start0 !== 'home' ? 'patient' : 'home')
  const [selected, setSelected] = useState(() => (page === 'patient' ? start0 : ''))
  const [ward, setWard] = useState<Ward | null>(null)
  const [view, setView] = useState<PatientView | null>(null)
  const [memoryOn, setMemoryOn] = useState(true)
  const [reading, setReading] = useState('') // id of the patient whose memory is being read
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(false)
  const [dialog, setDialog] = useState<DialogState | null>(null)
  const [search, setSearch] = useState('')
  const [replay, setReplay] = useState<ReplayState | null>(null)
  // What each patient's latest memory read did. Fresh means it happened in this window.
  const [traces, setTraces] = useState<Record<string, { data: Trace; fresh: boolean }>>({})
  const [pulsed, setPulsed] = useState('') // the patient whose memory was just read
  const [toasts, setToasts] = useState<Toast[]>([])
  const notify = useCallback((text: string) => {
    const id = Date.now() + Math.random()
    setToasts((now) => [...now.slice(-2), { id, text }])
    setTimeout(() => setToasts((now) => now.filter((toast) => toast.id !== id)), 3200)
  }, [])
  const current = useRef(selected)
  const where = useRef<string>(start0 || 'home') // what the address bar says, so a pasted link is noticed

  // A slow reply must not replace the patient the doctor has opened since.
  const show = useCallback((id: string, next: PatientView) => {
    if (current.current === id) setView(next)
  }, [])

  const refresh = useCallback(async () => {
    const [newUsage, newCards] = await Promise.all([api.status(), api.patients()])
    setUsage(newUsage)
    setCards(newCards)
    return newCards
  }, [])

  const open = useCallback(async (id: string) => {
    if (current.current !== id) setReplay(null)
    current.current = id
    where.current = id
    setSelected(id)
    setPage('patient')
    history.replaceState(null, '', `#${encodeURIComponent(id)}`)
    show(id, await api.patient(id))
    // What the last read did is free to show, and only exists if one happened.
    api.trace(id).then((data) => {
      if (data.steps.length) setTraces((now) => (now[id]?.fresh ? now : { ...now, [id]: { data, fresh: false } }))
    }).catch(() => { /* the trace is only a bonus */ })
  }, [show])

  // Leaves the patient pages. The patient on screen is forgotten, so no other patient flashes up.
  const leave = useCallback((next: Page) => {
    current.current = ''
    where.current = next
    setSelected('')
    setView(null)
    setReplay(null)
    setPage(next)
    history.replaceState(null, '', `${location.pathname}${location.search}#${next}`)
  }, [])
  const openHome = useCallback(() => leave('home'), [leave])
  const openPage = useCallback(async (next: 'patients' | 'handover' | 'tested' | 'compare') => {
    leave(next)
    if (next === 'handover') setWard(await api.wardHandover())
  }, [leave])

  const attempt = useCallback(async (work: () => Promise<unknown>) => {
    try {
      await work()
      setError('')
      setOffline(false)
    } catch (problem) {
      setError((problem as Error).message)
      setOffline(problem instanceof ApiError && problem.status === 0)
    }
  }, [])

  const start = useCallback(() => attempt(async () => {
    const [newCards, newTests] = await Promise.all([refresh(), api.tests()])
    setTests(newTests)
    const wanted = newCards.find((card) => card.id === current.current)
    if (wanted) await open(wanted.id)
    else if (current.current) openHome() // that patient no longer exists
    else if (where.current === 'handover') setWard(await api.wardHandover())
  }), [attempt, open, openHome, refresh])
  useEffect(() => { start() }, [start])

  // A link pasted into this tab, or the address edited by hand, should go there.
  useEffect(() => {
    const follow = () => {
      const id = decodeURIComponent(location.hash.slice(1)) || 'home'
      if (id === where.current) return
      if (id === 'home') openHome()
      else if (PAGES.includes(id)) attempt(() => openPage(id as 'patients' | 'handover' | 'tested' | 'compare'))
      else attempt(() => open(id))
    }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [attempt, open, openHome, openPage])

  // Keep trying while the backend is out of reach.
  useEffect(() => {
    if (!offline) return
    const timer = setInterval(start, 4000)
    return () => clearInterval(timer)
  }, [offline, start])

  // Another doctor may have changed something, so look again when this tab is reopened.
  useEffect(() => {
    const again = () => {
      if (document.visibilityState === 'visible') start()
    }
    document.addEventListener('visibilitychange', again)
    window.addEventListener('online', again)
    return () => {
      document.removeEventListener('visibilitychange', again)
      window.removeEventListener('online', again)
    }
  }, [start])

  // While memory is read, ask what the backend is doing so the steps appear as they happen.
  useEffect(() => {
    if (!reading) return
    let live = true
    const look = () => api.trace(reading).then((data) => {
      if (live) setTraces((now) => ({ ...now, [reading]: { data, fresh: true } }))
    }).catch(() => { /* the read itself reports problems */ })
    look()
    const timer = setInterval(look, 450)
    return () => { live = false; clearInterval(timer) }
  }, [reading])

  const readMemory = (ids: string[]) => attempt(async () => {
    try {
      for (const id of ids) {
        setReading(id)
        show(id, await api.check(id))
        const data = await api.trace(id).catch(() => null)
        if (data?.steps.length) setTraces((now) => ({ ...now, [id]: { data, fresh: true } }))
        await refresh()
        setPulsed(id)
        setTimeout(() => setPulsed((now) => (now === id ? '' : now)), 1600)
      }
      notify(ids.length === 1 ? 'Memory read' : `Memory read for ${ids.length} patients`)
    } finally {
      setReading('')
    }
  })

  // Dialogs show their own errors, so this lets a failure pass through.
  const save = (send: (id: string, body: never) => Promise<PatientView>) => async (body: unknown) => {
    const id = view!.patient.id
    show(id, await send(id, body as never))
    await refresh()
    notify('Saved')
  }

  async function addPatient(body: unknown) {
    const next = await api.addPatient(body)
    await refresh()
    setSearch('')
    await open(next.patient.id)
    notify(`${next.patient.name} added`)
  }

  // The browser tab names where you are.
  useEffect(() => {
    const names: Record<string, string> = { home: 'Home', patients: 'Patients', handover: 'Ward handover', tested: 'How it was tested', compare: 'Compare' }
    const who = page === 'patient' ? view?.patient.name : names[page]
    document.title = who ? `${who} · ${NAME}` : NAME
  }, [page, view, ])

  // Keyboard: / or Cmd+K finds, ? lists the shortcuts. Ignored while typing or in a dialog.
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      const el = event.target as HTMLElement
      const typing = el.closest('input, textarea, select, dialog, [contenteditable]')
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); setDialog({ type: 'find' }); return }
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key === '/') { event.preventDefault(); setDialog({ type: 'find' }) }
      if (event.key === '?') setDialog({ type: 'keys' })
    }
    window.addEventListener('keydown', keys)
    return () => window.removeEventListener('keydown', keys)
  }, [])

  const jump = (to: Jump) => {
    close()
    if ('patient' in to) { const id = to.patient; attempt(() => open(id)) }
    else if (to.to === 'home') openHome()
    else { const next = to.to; attempt(() => openPage(next)) }
  }

  const watch = () => attempt(async () => {
    const id = selected
    const steps = await api.learning(id)
    if (current.current !== id) return
    setMemoryOn(true)
    setReplay({ steps, at: 0 })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  })
  const step = useCallback((at: number) => setReplay((now) => now && { ...now, at }), [])

  const close = () => setDialog(null)
  const cost = usage?.cost_per_history_check_usd ?? 0
  const unread = cards.filter((card) => card.status === 'not_checked').map((card) => card.id)
  const side = page === 'patient' // the patient list shows beside patient pages only
  const loading = side && view?.patient.id !== selected
  const canReplay = Boolean(view?.history_up_to_date && view.records.length)
  const listed = cards.filter((card) => card.name.toLowerCase().includes(search.trim().toLowerCase()))

  return (
    <MotionConfig reducedMotion="user">
    <AnimatePresence>{intro && <Intro onDone={() => setIntro(false)} />}</AnimatePresence>
    <TopNav page={page} selected={selected} cards={cards} usage={usage} theme={theme} onTheme={switchTheme}
      onHome={openHome} onSearch={() => setDialog({ type: 'find' })} onGo={(next) => attempt(() => openPage(next))}
      onOpen={(id) => attempt(() => open(id))} onAdd={() => setDialog({ type: 'patient' })} />
    <div className={`app ${memoryOn ? 'with-memory' : 'without-memory'}${side ? '' : ' at-home'}`}>
      <aside className="ward" inert={!side}>
        <div className="ward-inner">
        {cards.length > 0 && <WardSummary cards={cards} memoryOn={memoryOn} />}
        {cards.length > 7 && (
          <label className="search">
            <Search size={17} aria-hidden="true" />
            <input type="search" aria-label="Find a patient" placeholder="Find a patient"
              value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
        )}
        <nav aria-label="Patients">
          {listed.length === 0 && search && <p className="empty">No patient has this name.</p>}
          {listed.map((card) => {
            const busy = reading === card.id
            const { tone, Icon, text } = wardStatus(card, memoryOn)
            return (
              <button key={card.id} aria-current={card.id === selected || undefined}
                className={pulsed === card.id ? 'pulse' : undefined} onClick={() => attempt(() => open(card.id))}>
                {card.id === selected && (
                  <motion.i layoutId="chosen" className="chosen" transition={{ type: 'spring', duration: 0.45, bounce: 0.12 }} />
                )}
                <span className="who"><strong>{card.name}</strong>{card.age}</span>
                <span className={`state ${tone}`}>
                  {busy ? <LoaderCircle className="spin" size={16} /> : <Icon size={16} />}
                  {busy ? 'Reading memory' : text}
                </span>
              </button>
            )
          })}
        </nav>
        <button className="ghost add-patient" onClick={() => setDialog({ type: 'patient' })}>
          <UserPlus size={18} />Add a patient
        </button>
        {memoryOn && unread.length > 1 && (
          <button className="read-all" disabled={Boolean(reading)} onClick={() => readMemory(unread)}>
            <BrainCircuit size={19} />
            <span>Read memory for {unread.length} patients{cost > 0 && <small>Up to {dollars(cost * unread.length)}</small>}</span>
          </button>
        )}
        </div>
      </aside>

      <main aria-busy={loading}>
        {error && (
          <div className="notice problem" role="alert">
            <Unplug size={22} />
            <p>{error}{view && ' The page still shows what was loaded before.'}</p><button onClick={start}>Try again</button>
          </div>
        )}
        {usage && usage.version !== BACKEND_VERSION && (
          <div className="notice problem" role="alert">
            <TriangleAlert size={22} />
            <p>
              The app was updated while it was running, so some results may be shown wrongly.
              In Terminal, press Ctrl + C, start it again, then reload this page.
            </p>
          </div>
        )}
        <motion.div key={page} className="page-fade" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.28, ease: 'easeOut' }}>
        {page === 'home' ? (
          <Home cards={cards} usage={usage} reading={reading} unread={unread} cost={cost}
            onOpen={(id) => attempt(() => open(id))} onRead={() => readMemory(unread)}
            onWard={() => attempt(() => openPage('handover'))}
            onProof={() => attempt(() => openPage('tested'))} onAdd={() => setDialog({ type: 'patient' })} />
        ) : page === 'patients' ? (
          <Patients cards={cards} reading={reading} onOpen={(id) => attempt(() => open(id))}
            onAdd={() => setDialog({ type: 'patient' })} />
        ) : page === 'compare' ? (
          <Compare cards={cards} />
        ) : page === 'handover' ? (
          <WardHandover ward={ward} />
        ) : page === 'tested' ? (
          <Proof />
        ) : (
        /* Locked while another patient is opening, so nothing is saved to the wrong one. */
        <div className="sheet" inert={loading}>
          <nav className="crumbs" aria-label="Where you are">
            <button className="ghost" onClick={openHome}>Home</button>
            <ChevronRight size={15} aria-hidden="true" />
            <span aria-current="page">{view?.patient.name ?? '…'}</span>
            <button className="ghost print-btn" onClick={() => window.print()} disabled={!view}>
              <Printer size={16} />Print summary
            </button>
          </nav>
          <p className="print-only">{NAME} patient summary. Printed {new Date().toLocaleString('en-IN', { dateStyle: 'long', timeStyle: 'short' })}. Invented patient, for a demo.</p>
          <div className="toolbar">
            <div className="switch" role="group" aria-label="Memory">
              {[false, true].map((on) => (
                <button key={String(on)} aria-pressed={memoryOn === on} onClick={() => { setMemoryOn(on); setReplay(null) }}>
                  {memoryOn === on && (
                    <motion.i layoutId="switch" className="thumb" transition={{ type: 'spring', duration: 0.5, bounce: 0.15 }} />
                  )}
                  <span>{on && <BrainCircuit size={18} />}{on ? 'With memory' : 'Without memory'}</span>
                </button>
              ))}
            </div>
            <div className="tools">
              <button className="watch-it" onClick={watch} disabled={Boolean(replay) || !canReplay}
                title={canReplay ? 'Replay this patient’s memory, one record at a time'
                  : 'Read this patient’s memory first. A patient needs at least one record.'}>
                <GraduationCap size={19} />Watch it learn
              </button>
              <button disabled={Boolean(replay)} onClick={() => attempt(async () => {
                setDialog({ type: 'handover', note: await api.handover(selected) })
              })}><ClipboardList size={18} />Handover note</button>
              <button disabled={Boolean(replay)} onClick={() => setDialog({ type: 'results' })}><Plus size={18} />Results</button>
              <button disabled={Boolean(replay)} onClick={() => setDialog({ type: 'note' })}><Plus size={18} />Note</button>
            </div>
          </div>

          {view ? (
            <AnimatePresence mode="wait" initial={false}>
              <motion.div key={view.patient.id} initial={{ opacity: 0 }}
                animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.16 }}>
                <Patient view={view} memoryOn={memoryOn} cost={cost} busy={reading === view.patient.id}
                  trace={traces[view.patient.id] ?? null}
                  askCost={usage?.cost_per_question_usd ?? 0} orderCost={usage?.cost_per_order_check_usd ?? 0} onAsked={() => { refresh() }}
                  onRead={() => readMemory([view.patient.id])}
                  onUndo={(correction) => attempt(() => save(api.undoCorrection)(correction.id))}
                  onDialog={setDialog} replay={replay} onStep={step} onCloseReplay={() => setReplay(null)} />
              </motion.div>
            </AnimatePresence>
          ) : !error && (
            <div className="skeleton" aria-label="Opening the patient">
              <i /><i /><i /><i />
            </div>
          )}
        </div>
        )}
        </motion.div>
        <footer className="foot">
          <span>{NAME}. Invented patients, for a demo. The app points things out. The doctor decides.</span>
          <span>
            <a href="https://hindsight.vectorize.io/" target="_blank" rel="noreferrer">Memory by Hindsight</a>
            <button className="ghost" onClick={() => setDialog({ type: 'keys' })}><Keyboard size={15} />Shortcuts</button>
          </span>
        </footer>
      </main>

      {view && dialog?.type === 'clear' && (
        <ClearDialog alert={dialog.alert} results={view.results} onClose={close} onSave={save(api.clearAlert)} />
      )}
      {dialog?.type === 'wrong' && <WrongDialog event={dialog.event} onClose={close} onSave={save(api.correct)} />}
      {view && dialog?.type === 'results' && (
        <ResultsDialog patient={view.patient} tests={tests} onClose={close} onSave={save(api.addResults)} />
      )}
      {dialog?.type === 'note' && (
        <NoteDialog practice={usage?.mode === 'practice'} onClose={close} onSave={save(api.addRecord)} />
      )}
      {dialog?.type === 'patient' && <PatientDialog onClose={close} onSave={addPatient} />}
      {view && dialog?.type === 'treatment' && (
        <TreatmentDialog patient={view.patient} onClose={close} onSave={save(api.setTreatment)} />
      )}
      {dialog?.type === 'find' && <Palette cards={cards} onGo={jump} onClose={close} />}
      {dialog?.type === 'keys' && (
        <Dialog title="Keyboard shortcuts" onClose={close} className="keys">
          <dl>
            <dt><kbd>/</kbd> or <kbd>⌘</kbd> <kbd>K</kbd></dt><dd>Find a patient or a page</dd>
            <dt><kbd>↑</kbd> <kbd>↓</kbd> <kbd>Enter</kbd></dt><dd>Move and open in the finder</dd>
            <dt><kbd>?</kbd></dt><dd>Show this list</dd>
            <dt><kbd>Esc</kbd></dt><dd>Close a menu or window</dd>
          </dl>
        </Dialog>
      )}
      {dialog?.type === 'handover' && <HandoverDialog note={dialog.note} onClose={close} />}
    </div>
    <Toasts toasts={toasts} />
    </MotionConfig>
  )
}
