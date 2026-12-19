import { type ReactNode, useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { BrainCircuit, ChevronRight, LoaderCircle, Pencil, ShieldCheck } from 'lucide-react'
import type { DialogState } from './App'
import AlertPanel, { headline } from './AlertPanel'
import AskMemory from './AskMemory'
import Inside from './Inside'
import OrderCheck from './OrderCheck'
import MemoryThread from './MemoryThread'
import ReadTrace from './ReadTrace'
import Replay from './Replay'
import Results, { type Level, Lights, readSignals, Strip } from './Results'
import { dollars, eventKey, list, showDate, showTime, tieDates } from './format'
import type { Correction, Lesson, PatientView, Trace } from './types'

export interface ReplayState { steps: Lesson[]; at: number }

interface Props {
  view: PatientView
  memoryOn: boolean
  cost: number
  busy: boolean
  trace: { data: Trace; fresh: boolean } | null
  askCost: number
  orderCost: number
  onAsked: () => void
  onRead: () => void
  onUndo: (correction: Correction) => void
  onDialog: (dialog: DialogState) => void
  replay: ReplayState | null
  onStep: (at: number) => void
  onCloseReplay: () => void
}

// Counts up in plain words: "just now", "3 minutes ago". It refreshes itself.
function ago(at: string, now: number): string {
  const seconds = Math.max(0, Math.round((now - new Date(at).getTime()) / 1000))
  if (seconds < 45) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} ${minutes === 1 ? 'minute' : 'minutes'} ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} ${hours === 1 ? 'hour' : 'hours'} ago`
  return showTime(at)
}

function ReadStrip({ view }: { view: PatientView }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 20_000); return () => clearInterval(timer) }, [])
  const read = view.activity.find((item) => /^Read this patient/.test(item.what))
  const stale = !view.history_up_to_date && Boolean(read)
  return (
    <p className={`read-strip ${read ? (stale ? 'stale' : 'fresh') : 'none'}`}>
      <i aria-hidden="true" />
      <span>
        {read
          ? <>Memory read <time dateTime={read.at}>{ago(read.at, now)}</time>{stale ? '. Something was added since.' : '.'}</>
          : 'Memory not read yet.'}
      </span>
    </p>
  )
}

function noticeText(view: PatientView): string {
  if (view.memory_error) return `Memory could not be read. ${view.memory_error} Please read the full file.`
  if (view.past_events.length === 0) return 'This patient’s history has not been read yet.'
  // A doctor's decision or correction is a new record. It reaches Hindsight on the next read.
  const latest = view.activity[0]
  if (latest && /^Cleared the /.test(latest.what)) {
    return `${latest.who}’s decision is saved as a new record. Read memory so Hindsight learns from it.`
  }
  if (latest && /^Marked /.test(latest.what)) {
    return `${latest.who}’s correction is saved as a new record. Read memory so Hindsight learns from it.`
  }
  return 'Something new was added since the history was last read.'
}

// The headline comes into focus word by word. Screen readers get it as one sentence.
function Title({ text }: { text: string }) {
  return (
    <h2 aria-label={text}>
      {text.split(' ').map((word, i) => (
        <motion.span key={i} aria-hidden="true" initial={{ opacity: 0, filter: 'blur(6px)', y: 6 }}
          animate={{ opacity: 1, filter: 'blur(0px)', y: 0 }} transition={{ duration: 0.32, delay: i * 0.028 }}>
          {word}{' '}
        </motion.span>
      ))}
    </h2>
  )
}

// Opens and closes smoothly, so it is clear what memory adds to the page.
// It only hides what sticks out while it is moving, so chart labels are never cut off.
function Unfold({ children }: { children: ReactNode }) {
  const [moving, setMoving] = useState(false)
  return (
    <motion.div style={{ overflow: moving ? 'hidden' : 'visible' }}
      onAnimationStart={() => setMoving(true)} onAnimationComplete={() => setMoving(false)}
      initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }}
      exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.38, ease: [0.3, 0, 0.1, 1] }}>
      {children}
    </motion.div>
  )
}

export default function Patient({
  view: full, memoryOn, cost, busy, trace, askCost, orderCost, onAsked, onRead, onUndo, onDialog, replay, onStep, onCloseReplay,
}: Props) {
  // A replay swaps in what was known at one step. Everything else on the page stays.
  const view = replay ? { ...full, ...replay.steps[replay.at] } : full
  const { patient, status } = view
  // One body system can be out of range and also match the past. Show that as one
  // alert, because the doctor clears both together.
  const outOfRange = view.alerts.filter((a) => a.kind === 'out_of_range')
  const fromMemory = memoryOn ? view.alerts.filter((a) => a.kind === 'memory') : []
  const alerts = [
    ...outOfRange.filter((a) => !fromMemory.some((m) => m.system === a.system)),
    ...fromMemory,
  ]
  const headlineKey = [memoryOn, status, ...alerts.map((a) => a.kind + a.system)].join()
  const latest = view.results.flatMap((r) => r.readings.map((x) => x.date)).sort().at(-1)
  const signals = readSignals(view.results, memoryOn ? view.alerts : [])
  const [chosen, setOnly] = useState<Level | null>(null)
  const only = signals.some((r) => r.level === chosen) ? chosen : null // that light may have gone out
  return (
    <>
      <header className="person">
        <p><strong>{patient.name}</strong>, {patient.age}, {patient.sex}. {tieDates(patient.summary)}</p>
        <ReadStrip view={view} />
        <p className="taking">
          Now: {list(patient.exposures)}
          {!replay && (
            <button className="ghost" aria-label="Change current treatment"
              onClick={() => onDialog({ type: 'treatment' })}><Pencil size={15} />Change</button>
          )}
        </p>
      </header>

      <AnimatePresence initial={false}>
        {replay && (
          <Unfold key="replay">
            <Replay steps={replay.steps} at={replay.at} onStep={onStep} onClose={onCloseReplay} />
          </Unfold>
        )}
      </AnimatePresence>

      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={headlineKey} className="headlines" initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.18 }}>
          {alerts.map((alert) => <Title key={alert.kind + alert.system} text={headline(alert)} />)}
          {!memoryOn && alerts.length === 0 && (
            <><Title text={view.without_memory} /><p>An ordinary system stops here.</p></>
          )}
          {memoryOn && status === 'clear' && (
            <>
              <Title text="Nothing to review." />
              <p>
                {view.without_memory}{' '}
                {view.cleared.length
                  ? 'What matches the past has already been reviewed by a doctor.'
                  : view.past_events.length
                  ? 'Nothing in this patient’s past matches what is happening now.'
                  : 'There is no earlier history to compare with.'}
              </p>
            </>
          )}
          {memoryOn && status === 'not_checked' && <Title text={view.without_memory} />}
        </motion.div>
      </AnimatePresence>

      {signals.length > 0 && (
        <div className="overview">
          <Lights signals={signals} only={only} onOnly={setOnly} />
          <Strip signals={signals} only={only} />
        </div>
      )}

      {memoryOn && !view.history_up_to_date && (
        <div className="notice">
          <BrainCircuit size={22} />
          <p>{noticeText(view)}</p>
          <button className="primary" onClick={onRead} disabled={busy}>
            {busy && <LoaderCircle className="spin" size={18} />}
            {busy ? 'Reading memory' : `Read memory${cost > 0 ? `, about ${dollars(cost)}` : ''}`}
          </button>
        </div>
      )}

      <AnimatePresence initial={false}>
        {memoryOn && !replay && trace && (
          <Unfold key="trace">
            <ReadTrace trace={trace.data} name={patient.name} fresh={trace.fresh} />
          </Unfold>
        )}
        {memoryOn && full.past_events.length > 0 && (
          <Unfold key="thread">
            <MemoryThread events={full.past_events} latest={latest} alerts={view.alerts} reviewed={view.cleared.length > 0} onUndo={onUndo}
              known={replay ? new Set(view.past_events.map(eventKey)) : undefined}
              onWrong={(event) => onDialog({ type: 'wrong', event })} />
          </Unfold>
        )}
        {alerts.map((alert) => (
          <Unfold key={alert.kind + alert.system}>
            <AlertPanel alert={alert}
              outOfRange={outOfRange.find((a) => a.system === alert.system)?.message}
              onClear={replay ? undefined : () => onDialog({ type: 'clear', alert })} />
          </Unfold>
        ))}
      </AnimatePresence>

      {memoryOn && view.cleared.map((alert) => {
        const by = alert.cleared_by
        return (
          <p className="notice cleared" key={alert.kind + alert.system}>
            <ShieldCheck size={22} />
            <span>
              <strong>{by.doctor} cleared {alert.system}.</strong> {by.note}
              {by.limit_test && ` The alert returns if ${by.limit_test} goes ${by.limit_side} ${by.limit_value}.`}
            </span>
          </p>
        )
      })}

      {memoryOn && !replay && view.records.length > 0 && (
        <>
          <OrderCheck id={patient.id} name={patient.name} cost={orderCost} onChecked={onAsked} />
          <AskMemory id={patient.id} name={patient.name} cost={askCost} onAsked={onAsked} />
          <Inside key={patient.id} id={patient.id} name={patient.name} />
        </>
      )}

      <Results signals={signals} only={only} />

      <details>
        <summary><ChevronRight size={18} />Original records ({view.records.length})</summary>
        {[...view.records].reverse().map((record) => (
          <article key={record.id}>
            <h3>{showDate(record.date)}, {record.kind}</h3>
            <p>{record.text}</p>
          </article>
        ))}
      </details>
      {view.activity.length > 0 && (
        <details>
          <summary><ChevronRight size={18} />Activity ({view.activity.length})</summary>
          <ul className="activity">
            {view.activity.map((item) => (
              <li key={item.at + item.what}>
                <time dateTime={item.at}>{showTime(item.at)}</time>
                <span><strong>{item.who}</strong> {item.what}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="disclaimer">Invented patients, for a demo. The app points things out. The doctor decides.</p>
    </>
  )
}
