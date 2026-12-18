import { type DragEvent, type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { Check, Copy, FileCheck, FileUp, Plus, X } from 'lucide-react'
import { api, ApiError } from './api'
import { capital, isRising, showDate, today } from './format'
import type { Alert, HandoverNote, Person, RememberedEvent, Report, Result, TestInfo } from './types'

type Form = Record<string, string>
type Save = (body: unknown) => Promise<void>

// The name is kept for the next form, until the page is closed.
let lastName = ''

export function Dialog({ title, children, onClose, className }: {
  title: string; children: ReactNode; onClose: () => void; className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current!.showModal() }, [])
  return (
    <dialog ref={ref} className={className} onClose={onClose} aria-labelledby="dialog-title">
      <header>
        <h2 id="dialog-title">{title}</h2>
        <button type="button" className="icon" aria-label="Close" onClick={onClose}><X size={20} /></button>
      </header>
      {children}
    </dialog>
  )
}

interface FormDialogProps {
  title: string
  action: string
  children: ReactNode
  onClose: () => void
  onSave: (form: Form) => Promise<void>
}

function FormDialog({ title, action, onClose, onSave, children }: FormDialogProps) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = Object.fromEntries(new FormData(event.currentTarget)) as Form
    lastName = form.doctor ?? form.entered_by ?? lastName
    setBusy(true)
    setError('')
    try {
      await onSave(form)
      onClose()
    } catch (problem) {
      setError((problem as Error).message)
      setBusy(false)
    }
  }
  return (
    <Dialog title={title} onClose={onClose}>
      <form onSubmit={submit}>
        {children}
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="actions">
          <button className="primary" disabled={busy}><Check size={18} />{busy ? 'Saving…' : action}</button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  )
}

const Doctor = () => (
  <label>Doctor’s name<input name="doctor" required maxLength={100} defaultValue={lastName} /></label>
)

const EnteredBy = () => (
  <label>Your name<input name="entered_by" required maxLength={100} defaultValue={lastName} /></label>
)

// One medicine or procedure on each line. Commas work too.
const splitLines = (text: string) =>
  [...new Set(text.split(/[\n,]/).map((item) => item.trim()).filter(Boolean))]

const Treatment = ({ start }: { start?: string[] }) => (
  <label>
    Current medicines and recent procedures, one on each line
    <textarea name="exposures" required rows={6} defaultValue={start?.join('\n')}
      placeholder={'aspirin\ncontrast dye\ninsulin glargine 18 units'} />
  </label>
)

export function PatientDialog({ onClose, onSave }: { onClose: () => void; onSave: Save }) {
  return (
    <FormDialog title="Add a patient" action="Add patient" onClose={onClose}
      onSave={(form) => onSave({ ...form, age: Number(form.age), exposures: splitLines(form.exposures) })}>
      <p>Use invented details only. This demo is not ready for real patients.</p>
      <label>Patient’s name<input name="name" required maxLength={100} /></label>
      <div className="pair">
        <label>Age<input name="age" type="number" min={0} max={120} required /></label>
        <label>Sex<select name="sex"><option>female</option><option>male</option></select></label>
      </div>
      <label>Why they are here<textarea name="summary" required rows={2} maxLength={4000} /></label>
      <Treatment />
      <EnteredBy />
    </FormDialog>
  )
}

export function TreatmentDialog({ patient, onClose, onSave }: {
  patient: Person; onClose: () => void; onSave: Save
}) {
  return (
    <FormDialog title="Change current treatment" action="Save treatment" onClose={onClose}
      onSave={(form) => onSave({ entered_by: form.entered_by, exposures: splitLines(form.exposures) })}>
      <p>Memory compares this list with what {patient.name} was given before past problems.</p>
      <Treatment start={patient.exposures} />
      <EnteredBy />
    </FormDialog>
  )
}

export function ClearDialog({ alert, results, onClose, onSave }: {
  alert: Alert; results: Result[]; onClose: () => void; onSave: Save
}) {
  const [limited, setLimited] = useState(false)
  const rising = alert.trends[0] ? isRising(alert.trends[0].now) : true
  return (
    <FormDialog title={`Clear the ${alert.system} alert`} action="Clear alert" onClose={onClose}
      onSave={(form) => onSave({
        system: alert.system, doctor: form.doctor, note: form.note,
        limit: limited ? { test: form.test, side: form.side, value: Number(form.value) } : null,
      })}>
      <p>This covers only the results on screen now. New results can raise the alert again.</p>
      <Doctor />
      <label>Why it needs no action<textarea name="note" required rows={3} /></label>
      <label className="check">
        <input type="checkbox" checked={limited} onChange={(e) => setLimited(e.target.checked)} />
        Stay quiet until a limit is crossed
      </label>
      {limited && (
        <div className="limit">
          <label>Test<select name="test" defaultValue={alert.tests[0]}>
            {results.filter((row) => row.system === alert.system)
              .map((row) => <option key={row.name}>{row.name}</option>)}
          </select></label>
          <label>Goes<select name="side" defaultValue={rising ? 'above' : 'below'}>
            <option>below</option><option>above</option>
          </select></label>
          <label>Value<input name="value" type="number" step="any" required /></label>
        </div>
      )}
    </FormDialog>
  )
}

export function WrongDialog({ event, onClose, onSave }: {
  event: RememberedEvent; onClose: () => void; onSave: Save
}) {
  return (
    <FormDialog title="Mark this history as wrong" action="Mark as wrong" onClose={onClose}
      onSave={(form) => onSave({ body_system: event.body_system, date: event.date, ...form })}>
      <p>
        {capital(event.what_happened)}, {showDate(event.date)}. It will stop raising alerts for this
        patient. You can undo this later.
      </p>
      <Doctor />
      <label>What is wrong<textarea name="note" required rows={3}
        placeholder="For example, this note belongs to another patient" /></label>
    </FormDialog>
  )
}

interface Row { key: number; test: string; value: string; line?: string; why?: string }

// A place to drop the laboratory's PDF. It fills the form, and a person checks it.
function ReportDrop({ busy, onFile }: { busy: boolean; onFile: (file: File) => void }) {
  const [over, setOver] = useState(false)
  const drop = (event: DragEvent) => {
    event.preventDefault()
    setOver(false)
    const file = event.dataTransfer.files[0]
    if (file && !busy) onFile(file)
  }
  return (
    <label className={`drop ${over ? 'over' : ''} ${busy ? 'reading' : ''}`} onDrop={drop}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}>
      <FileUp size={24} aria-hidden="true" />
      <span><strong>{busy ? 'Reading the report…' : 'Drop a lab report here, or choose a PDF'}</strong>
        It fills in the form for you to check. You can also type the results.</span>
      <input type="file" accept="application/pdf,.pdf" disabled={busy}
        onChange={(e) => { if (e.target.files?.[0]) onFile(e.target.files[0]); e.target.value = '' }} />
    </label>
  )
}

export function ResultsDialog({ patient, tests, onClose, onSave }: {
  patient: Person; tests: TestInfo[]; onClose: () => void; onSave: Save
}) {
  const nextKey = useRef(1)
  const blank = (test: string): Row => ({ key: nextKey.current++, test, value: '' })
  const [rows, setRows] = useState<Row[]>([{ key: 0, test: tests[0]?.name ?? '', value: '' }])
  const [date, setDate] = useState(today())
  const [report, setReport] = useState<(Report & { file: string }) | null>(null)
  const [reading, setReading] = useState(false)
  const [problem, setProblem] = useState('')
  const [conflict, setConflict] = useState(false) // a different number is already saved

  // A file dropped beside the box must not make the browser leave the page.
  useEffect(() => {
    const stop = (event: Event) => event.preventDefault()
    window.addEventListener('dragover', stop)
    window.addEventListener('drop', stop)
    return () => {
      window.removeEventListener('dragover', stop)
      window.removeEventListener('drop', stop)
    }
  }, [])

  const change = (key: number, part: Partial<Row>) =>
    setRows((all) => all.map((row) => (row.key === key ? { ...row, ...part } : row)))

  async function read(file: File) {
    setReading(true)
    setProblem('')
    try {
      const found = await api.readReport(patient.id, file)
      const unclear = new Map(found.unclear.map((u) => [u.test, u])) // one row for each test
      setReport({ ...found, file: file.name })
      setConflict(false)
      setDate(found.date ?? '')
      setRows([
        ...[...unclear.values()].map((u) => ({ ...blank(u.test), line: u.line, why: u.why })),
        ...found.found.map((f) => ({ ...blank(f.test), value: String(f.value), line: f.line })),
      ])
    } catch (error) {
      setProblem((error as Error).message)
    } finally {
      setReading(false)
    }
  }

  return (
    <FormDialog title={`Add results for ${patient.name}`} action={report ? 'Save checked results' : 'Add results'}
      onClose={onClose} onSave={async (form) => {
        const values: Record<string, number> = {}
        for (const { test, value } of rows) {
          if (test in values) throw new Error(`${capital(test)} is entered twice. Keep one of them.`)
          values[test] = Number(value)
        }
        try {
          await onSave({ date, values, entered_by: form.entered_by, replace: 'replace' in form })
        } catch (error) {
          if (error instanceof ApiError && error.status === 409) setConflict(true)
          throw error
        }
      }}>
      <ReportDrop busy={reading} onFile={read} />
      {problem && <p className="form-error" role="alert">{problem}</p>}
      {report && (
        <p className="read-note" role="status">
          <FileCheck size={18} aria-hidden="true" />
          <span><strong>{report.found.length} {report.found.length === 1 ? 'result' : 'results'} read from {report.file}.</strong>{' '}
            Check each one against the report.
            {report.found.length < rows.length && ' The ones marked in orange need you to type the number.'}
            {!report.date && ' The report shows no date, so please enter it.'}</span>
        </p>
      )}
      {report?.right_patient === false && (
        <label className="check wrong-patient">
          <input type="checkbox" required />
          <span><strong>This report says {report.printed_name}, but you have {patient.name} open.</strong>{' '}
            Tick only if you are sure it belongs to {patient.name}.</span>
        </label>
      )}
      <label>Date of the results<input name="date" type="date" required value={date} onChange={(e) => setDate(e.target.value)} /></label>
      <div className="result-rows">
        {rows.map((row, i) => (
          <motion.div className={`result-row ${row.why ? 'unclear' : ''}`} key={row.key}
            initial={report ? { opacity: 0, y: 8 } : false} animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: Math.min(i, 12) * 0.035 }}>
            <label><span className={i ? 'hidden' : ''}>Test</span><select name={`test${i}`} value={row.test} onChange={(e) => change(row.key, { test: e.target.value })}>
              {tests.map((t) => <option key={t.name} value={t.name}>{capital(t.name)} ({t.unit})</option>)}
            </select></label>
            <label><span className={i ? 'hidden' : ''}>Value</span><input name={`value${i}`} type="number" step="any" required value={row.value}
              onChange={(e) => change(row.key, { value: e.target.value })} /></label>
            <button type="button" className="icon ghost" aria-label={`Remove ${row.test}`} disabled={rows.length === 1}
              onClick={() => setRows(rows.filter((r) => r.key !== row.key))}><X size={17} /></button>
            {row.line && <small>{row.why && <strong>{row.why}. </strong>}In the report: {row.line}</small>}
          </motion.div>
        ))}
      </div>
      <button type="button" className="ghost" disabled={rows.length === tests.length}
        onClick={() => setRows([...rows, blank(tests.find((t) => rows.every((r) => r.test !== t.name))!.name)])}>
        <Plus size={17} />Add another test
      </button>
      <EnteredBy />
      {conflict && (
        <label className="check"><input type="checkbox" name="replace" />Replace the saved number</label>
      )}
    </FormDialog>
  )
}

export function NoteDialog({ practice, onClose, onSave }: {
  practice: boolean; onClose: () => void; onSave: Save
}) {
  return (
    <FormDialog title="Add a note" action="Add note" onClose={onClose} onSave={onSave}>
      {practice && <p>Practice mode saves this note, but cannot understand it. Live mode can.</p>}
      <label>Date it happened<input name="date" type="date" required defaultValue={today()} /></label>
      <label>What happened<textarea name="text" required rows={5} maxLength={4000} /></label>
      <EnteredBy />
    </FormDialog>
  )
}

export function HandoverDialog({ note, onClose }: { note: HandoverNote; onClose: () => void }) {
  const [copied, setCopied] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText([note.title, note.summary, ...note.points].join('\n'))
      setCopied('Copied')
    } catch {
      setCopied('Select the text and press Cmd + C')
    }
  }
  return (
    <Dialog title="Handover note" onClose={onClose}>
      <p><strong>{note.title}.</strong> {note.summary}</p>
      <ul className="handover">{note.points.map((point) => <li key={point}>{point}</li>)}</ul>
      <div className="actions">
        <button className="primary" onClick={copy}><Copy size={18} />{copied || 'Copy note'}</button>
      </div>
    </Dialog>
  )
}
