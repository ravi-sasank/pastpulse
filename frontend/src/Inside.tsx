import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Database, LoaderCircle, TriangleAlert } from 'lucide-react'
import { api } from './api'
import { capital, showDate } from './format'
import type { Inside as InsideData } from './types'

const KIND: Record<string, string> = {
  experience: 'Something that happened',
  world: 'Background fact',
  observation: 'Pattern it noticed',
}
const SHOWN = 8

// A free look inside one patient's Hindsight memory: the facts it made out of the records.
export default function Inside({ id, name }: { id: string; name: string }) {
  const [data, setData] = useState<InsideData | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [all, setAll] = useState(false)

  const look = async () => {
    setBusy(true); setError('')
    try { setData(await api.inside(id)); setAll(false) }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not look inside.') }
    finally { setBusy(false) }
  }
  const facts = data ? (all ? data.facts : data.facts.slice(0, SHOWN)) : []

  return (
    <section className="ask inside" aria-label={`Inside ${name}'s memory`}>
      <h3><Database size={18} aria-hidden="true" />What Hindsight stored for {name}</h3>
      <p className="soft">Hindsight reads each record and keeps the separate facts in it. This look is free.</p>
      <button onClick={look} disabled={busy}>
        {busy ? <LoaderCircle className="spin" size={18} /> : <Database size={18} />}
        {data ? 'Look again' : 'Look inside'}
      </button>
      {error && <p className="caution"><TriangleAlert size={16} aria-hidden="true" />{error}</p>}

      <AnimatePresence initial={false}>
        {data && (
          <motion.div className="inside-body" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.3 }}>
            {!data.available ? (
              <p className="inside-note">Practice mode has no Hindsight inside. Start the app in live mode to see the real memory.</p>
            ) : (
              <>
                <p className="inside-sum">
                  <strong>{data.records}</strong> {data.records === 1 ? 'record' : 'records'} became <strong>{data.total}</strong> stored facts.
                </p>
                <ul className="inside-kinds">
                  {Object.entries(data.kinds).map(([kind, n]) => <li key={kind}><b>{n}</b> {KIND[kind] ?? capital(kind)}</li>)}
                </ul>
                {data.rules.length > 0 && (
                  <details className="inside-rules">
                    <summary>{data.rules.length} standing {data.rules.length === 1 ? 'rule' : 'rules'} on this memory</summary>
                    <ul>{data.rules.map((rule) => <li key={rule}>{rule}</li>)}</ul>
                  </details>
                )}
                <ol className="inside-facts">
                  {facts.map((fact) => (
                    <li key={fact.id}>
                      <span className={`inside-kind ${fact.kind}`}>{KIND[fact.kind] ?? capital(fact.kind)}</span>
                      <p>{fact.text}</p>
                      <span className="inside-meta">
                        {fact.date && <time>{showDate(fact.date.slice(0, 10))}</time>}
                        {fact.entities.slice(0, 5).map((entity) => <i key={entity}>{entity}</i>)}
                        {fact.seen > 1 && <em>seen {fact.seen} times</em>}
                      </span>
                    </li>
                  ))}
                </ol>
                {data.facts.length > SHOWN && (
                  <button className="ghost" onClick={() => setAll(!all)}>
                    {all ? 'Show fewer' : `Show all ${data.facts.length}`}
                  </button>
                )}
              </>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  )
}
