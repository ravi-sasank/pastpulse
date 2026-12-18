import { type FormEvent, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { CircleHelp, FileText, LoaderCircle, Pill, TriangleAlert } from 'lucide-react'
import { api } from './api'
import { capital, dollars, showDate, tieDates } from './format'
import type { OrderCheck as Checked } from './types'

// Medicines that cause trouble in the sample ward, so a first try always has something to find.
const IDEAS = ['Ibuprofen', 'Enoxaparin', 'Amoxicillin']

interface Props { id: string; name: string; cost: number; onChecked: () => void }

// Before a medicine is ordered, look for earlier reactions to it or to a relative. Memory
// reports what happened. Code traces each report to the original record and writes the
// verdict. "No reaction recorded" is never presented as safe.
export default function OrderCheck({ id, name, cost, onChecked }: Props) {
  const [medicine, setMedicine] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Checked | null>(null)

  async function check(text: string) {
    const wanted = text.trim()
    if (busy || wanted.length < 2) return
    setBusy(true)
    setError('')
    try {
      setResult(await api.checkOrder(id, wanted))
      onChecked()
    } catch (problem) {
      setError((problem as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); check(medicine) }
  const review = result?.verdict === 'review'

  return (
    <section className="ask order" aria-label={`Check a new order for ${name}`}>
      <h3><Pill size={18} aria-hidden="true" />Check a new order</h3>
      <form onSubmit={submit}>
        <input type="text" aria-label="Medicine to order" maxLength={60} value={medicine}
          placeholder={`Medicine you plan to order for ${name}`}
          onChange={(e) => setMedicine(e.target.value)} disabled={busy} />
        <button className="primary" type="submit" disabled={busy || medicine.trim().length < 2}>
          {busy && <LoaderCircle className="spin" size={18} />}
          {busy ? 'Checking' : cost > 0 ? `Check, about ${dollars(cost)}` : 'Check'}
        </button>
      </form>
      {!result && !busy && (
        <div className="ideas">
          {IDEAS.map((idea) => (
            <button key={idea} className="ghost" onClick={() => { setMedicine(idea); check(idea) }}>{idea}</button>
          ))}
        </div>
      )}
      {error && <p className="caution" role="alert"><TriangleAlert size={16} aria-hidden="true" />{error}</p>}
      <AnimatePresence mode="wait" initial={false}>
        {result && !busy && (
          <motion.div key={result.medicine + result.summary} className="answer" initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
            <p className={`verdict ${review ? 'review' : 'none'}`} role="status">
              {review ? <TriangleAlert size={20} aria-hidden="true" /> : <CircleHelp size={20} aria-hidden="true" />}
              <span>
                <strong>{review ? `Review before ordering ${result.medicine}`
                  : result.verdict === 'no_records' ? 'No records to check' : 'No reaction recorded'}</strong>
                {tieDates(result.summary)}
                {result.already_taking && <em>{capital(result.medicine)} is already on {name}’s current list.</em>}
              </span>
            </p>
            {result.reactions.length > 0 && (
              <ul className="reactions">
                {result.reactions.map((r) => (
                  <li key={r.date + r.what_happened}>
                    <span className={`tag ${r.same_medicine ? 'same' : 'related'}`}>
                      {r.same_medicine ? 'Same medicine' : 'Related medicine'}
                    </span>
                    <p><strong>{capital(r.what_happened)}</strong>, {showDate(r.date)}</p>
                    <p className="effect">{tieDates(capital(r.effect === 'none' ? r.medicine : `${r.medicine}. ${capital(r.effect)}`))}</p>
                    {!r.record_id && <p className="caution"><TriangleAlert size={15} aria-hidden="true" />
                      No original record was found for this. Please read the full file.</p>}
                  </li>
                ))}
              </ul>
            )}
            {result.sources.length > 0 && (
              <>
                <h4><FileText size={16} aria-hidden="true" />From the original records</h4>
                {result.sources.map((source) => (
                  <blockquote key={source.date + source.text}>
                    {source.text}<footer>Written {showDate(source.date)}</footer>
                  </blockquote>
                ))}
              </>
            )}
            <p className="fineprint">PastPulse points things out. The doctor decides.</p>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  )
}
