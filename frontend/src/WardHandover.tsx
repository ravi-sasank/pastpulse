import { useMemo, useState } from 'react'
import { Check, CircleCheck, CircleDashed, Copy, History, Printer, Unplug } from 'lucide-react'
import { tieDates } from './format'
import type { Status, WardHandover as Ward } from './types'

const SHOWN: Record<Status, { tone: string; label: string; Icon: typeof History }> = {
  review: { tone: 'watch', label: 'Needs review', Icon: History },
  memory_unavailable: { tone: 'danger', label: 'Memory unavailable', Icon: Unplug },
  not_checked: { tone: 'plain', label: 'Memory not read', Icon: CircleDashed },
  clear: { tone: 'clear', label: 'Nothing to review', Icon: CircleCheck },
}

const stamp = () => new Intl.DateTimeFormat('en-IN', {
  weekday: 'short', day: 'numeric', month: 'long', year: 'numeric', hour: 'numeric', minute: '2-digit',
}).format(new Date())

// One page for the next doctor: everyone on the ward, those who need review first. It is built
// from what is already known, so it costs nothing. A patient whose memory is not read says so.
export default function WardHandover({ ward }: { ward: Ward | null }) {
  const [copied, setCopied] = useState('')
  const prepared = useMemo(stamp, [])
  if (!ward) return <p className="empty">Preparing the handover…</p>
  const unread = ward.counts.not_checked + ward.counts.memory_unavailable
  const counts = [
    [ward.counts.review, 'to review'], [ward.counts.clear, 'with nothing to review'],
    [ward.counts.not_checked, 'not read'], [ward.counts.memory_unavailable, 'unavailable'],
  ].filter(([n]) => Number(n) > 0).map(([n, text]) => `${n} ${text}`).join(', ')

  async function copy() {
    const text = [`Ward handover, ${prepared}`, counts, '', ...(ward?.patients ?? []).flatMap((p) => [
      `${p.title} (${SHOWN[p.status].label})`, p.summary, ...p.points.map((point) => `- ${point}`), '',
    ])].join('\n')
    try {
      await navigator.clipboard.writeText(text)
      setCopied('Copied')
    } catch {
      setCopied('Select the text and press Cmd + C')
    }
  }

  return (
    <article className="page ward-handover">
      <header className="page-head">
        <div>
          <h2>Ward handover</h2>
          <p className="prepared">Prepared {prepared}. {counts}.</p>
        </div>
        <div className="actions no-print">
          <button className="primary" onClick={copy}>{copied ? <Check size={18} /> : <Copy size={18} />}{copied || 'Copy handover'}</button>
          <button onClick={() => window.print()}><Printer size={18} />Print or save as PDF</button>
        </div>
      </header>
      {unread > 0 && (
        <p className="unread-note">
          Memory has not been read for {unread} {unread === 1 ? 'patient' : 'patients'}. Read it before handing
          over, so nothing in the past is missed.
        </p>
      )}
      <div className="ward-list">
        {ward.patients.map((p) => {
          const { tone, label, Icon } = SHOWN[p.status]
          return (
            <section key={p.id} className="ward-patient">
              <header>
                <h3>{p.title}</h3>
                <span className={`state ${tone}`}><Icon size={16} aria-hidden="true" />{label}</span>
              </header>
              <p className="soft">{tieDates(p.summary)}</p>
              <ul className="handover">{p.points.map((point) => <li key={point}>{tieDates(point)}</li>)}</ul>
            </section>
          )
        })}
      </div>
      <p className="fineprint">Invented patients, for a demo. PastPulse points things out. The doctor decides.</p>
    </article>
  )
}
