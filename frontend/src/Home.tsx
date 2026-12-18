import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { BrainCircuit, ClipboardList, FlaskConical, LoaderCircle, UserPlus } from 'lucide-react'
import { dollars, inRange } from './format'
import { wardStatus } from './wardStatus'
import type { Card, Usage } from './types'

// A line that draws itself once. The grey one is today. The blue one under it is the past.
const BEAT = 'M0 40H170L186 40L204 12L226 68L244 40H420L434 33L448 40H620L636 40L656 8L682 72L704 40H890L904 32L918 40H1200'

const greeting = () => {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}
const today = () => new Intl.DateTimeFormat('en-IN', {
  weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
}).format(new Date())

// Counts up once, so a number arrives instead of appearing.
function useCount(target: number) {
  const reduce = useReducedMotion()
  const [value, setValue] = useState(reduce ? target : 0)
  const last = useRef(reduce ? target : 0)
  useEffect(() => {
    if (reduce) { setValue(target); last.current = target; return }
    const from = last.current
    const start = performance.now()
    let frame = 0
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / 800)
      setValue(Math.round(from + (target - from) * (1 - (1 - t) ** 3)))
      if (t < 1) frame = requestAnimationFrame(tick)
      else last.current = target
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [target, reduce])
  return value
}

function Stat({ label, number, of, text, memory }: {
  label: string; number: number | null; of: number; text: string; memory?: boolean
}) {
  const shown = useCount(number ?? 0)
  return (
    <div className={`stat${memory ? ' memory' : ''}`}>
      <span className="stat-label">{label}</span>
      <strong aria-label={number === null ? 'not known yet' : `${number} of ${of}`}>
        {number === null ? '–' : shown}<small>{number === null ? '' : ` of ${of}`}</small>
      </strong>
      <span className="stat-text">{text}</span>
    </div>
  )
}

interface Props {
  cards: Card[]
  usage: Usage | null
  reading: string
  unread: string[]
  cost: number
  onOpen: (id: string) => void
  onRead: () => void
  onWard: () => void
  onProof: () => void
  onAdd: () => void
}

// The first screen: the whole ward, and the idea of the app in two numbers. What an ordinary
// range check would flag, and what memory finds in the patient's own past.
export default function Home({ cards, usage, reading, unread, cost, onOpen, onRead, onWard, onProof, onAdd }: Props) {
  const total = cards.length
  const flagged = cards.filter((card) => !inRange(card)).length
  const review = cards.filter((card) => card.status === 'review').length
  const unavailable = cards.filter((card) => card.status === 'memory_unavailable').length
  const ready = total > 0 && unread.length === 0 && unavailable === 0
  const hidden = cards.filter((card) => card.status === 'review' && inRange(card)).length
  const busy = Boolean(reading)

  const headline = !ready ? 'Here is your ward.'
    : review === 0 ? 'Nothing on this ward needs review.'
    : `${review} of ${total} ${total === 1 ? 'patient needs' : 'patients need'} a closer look.`
  const sub = !ready
    ? 'Read each patient’s memory to see who needs a closer look.'
    : hidden > 0
      ? `${hidden} of them look normal on ranges alone. Memory found a warning in their own past.`
      : 'Every warning here comes from the numbers or from the patient’s past.'

  return (
    <motion.div className="home" initial="hidden" animate="shown"
      variants={{ shown: { transition: { staggerChildren: 0.06, delayChildren: 0.05 } } }}>
      <motion.header className="home-hero" variants={rise}>
        <p className="home-date">{today()}</p>
        <h2>{greeting()}. {headline}</h2>
        <p className="home-sub">{sub}</p>
        <div className="home-actions">
          {unread.length > 0 && (
            <button className="primary" disabled={busy} onClick={onRead}>
              {busy ? <LoaderCircle className="spin" size={18} /> : <BrainCircuit size={18} />}
              {busy ? 'Reading memory' : `Read memory for ${unread.length} ${unread.length === 1 ? 'patient' : 'patients'}${cost > 0 ? `, up to ${dollars(cost * unread.length)}` : ''}`}
            </button>
          )}
          <button onClick={onWard}><ClipboardList size={18} />Ward handover</button>
          <button onClick={onProof}><FlaskConical size={18} />How it was tested</button>
          <button className="ghost" onClick={onAdd}><UserPlus size={18} />Add a patient</button>
        </div>
      </motion.header>

      <motion.svg className="home-pulse" viewBox="0 0 1200 80" aria-hidden="true" variants={rise}>
        <motion.path className="pulse-past" d={BEAT} transform="translate(0 9)" vectorEffect="non-scaling-stroke"
          initial={{ pathLength: 0, opacity: 0 }} animate={{ pathLength: 1, opacity: 1 }}
          transition={{ duration: 1.6, delay: 0.5, ease: 'easeInOut' }} />
        <motion.path className="pulse-now" d={BEAT} vectorEffect="non-scaling-stroke"
          initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.6, ease: 'easeInOut' }} />
      </motion.svg>

      <motion.section className="home-stats" aria-label="The ward in two numbers" variants={rise}>
        <Stat label="An ordinary range check" number={total ? flagged : null} of={total}
          text={flagged === 1 ? 'patient flagged' : 'patients flagged'} />
        <Stat label="With memory" memory number={ready ? review : null} of={total}
          text={ready ? (review === 1 ? 'patient to review' : 'patients to review') : 'memory not read yet'} />
      </motion.section>

      <section className="home-grid" aria-label="Patients">
        {cards.map((card) => {
          const memory = wardStatus(card, true)
          const range = wardStatus(card, false)
          const reads = reading === card.id
          return (
            <motion.button key={card.id} className={`patient-card ${memory.tone}`} variants={rise}
              whileHover={{ y: -3 }} whileTap={{ scale: 0.99 }} onClick={() => onOpen(card.id)}
              aria-label={`Open ${card.name}, ${card.age}. ${memory.text}`}>
              <span className="pc-top">
                <span className="pc-name"><strong>{card.name}</strong>{card.age}, {card.sex}</span>
                <span className={`state ${memory.tone}`}>
                  {reads ? <LoaderCircle className="spin" size={16} /> : <memory.Icon size={16} aria-hidden="true" />}
                </span>
              </span>
              <span className="pc-summary">{card.summary}</span>
              <span className="pc-rows">
                <span className="pc-row"><span>Ranges alone</span><span className={`state ${range.tone}`}>{range.text}</span></span>
                <span className="pc-row"><span>With memory</span>
                  <span className={`state ${memory.tone}`}>{reads ? 'Reading memory' : memory.text}</span></span>
              </span>
            </motion.button>
          )
        })}
      </section>

      {usage && (
        <motion.p className="home-mode" variants={rise}>
          <strong>{usage.mode === 'practice' ? 'Practice mode' : 'Live memory'}</strong>
          {usage.mode === 'practice' ? ' with sample answers, free.' : `, ${dollars(usage.estimated_cost_usd)} of credit used.`}
          {' '}Invented patients, for a demo. The app points things out. The doctor decides.
        </motion.p>
      )}
    </motion.div>
  )
}

const rise = {
  hidden: { opacity: 0, y: 14 },
  shown: { opacity: 1, y: 0, transition: { duration: 0.45, ease: [0.22, 1, 0.36, 1] as const } },
}
