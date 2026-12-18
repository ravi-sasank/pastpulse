import { LoaderCircle, UserPlus } from 'lucide-react'
import { wardStatus } from './wardStatus'
import type { Card } from './types'

interface Props {
  cards: Card[]
  reading: string | null
  onOpen: (id: string) => void
  onAdd: () => void
}

// Every patient on the ward in one clean list. Each row opens that patient.
export default function Patients({ cards, reading, onOpen, onAdd }: Props) {
  return (
    <article className="page patients-page">
      <header className="page-head">
        <div>
          <h2>Patients</h2>
          <p className="soft">{cards.length} {cards.length === 1 ? 'patient' : 'patients'} on the ward. Select one to open the file.</p>
        </div>
        <div className="actions">
          <button onClick={onAdd}><UserPlus size={18} />Add a patient</button>
        </div>
      </header>

      <ul className="pt-list">
        <li className="pt-heading" aria-hidden="true">
          <span>Patient</span><span>Ranges alone</span><span>With memory</span>
        </li>
        {cards.map((card) => {
          const memory = wardStatus(card, true)
          const range = wardStatus(card, false)
          const reads = reading === card.id
          return (
            <li key={card.id}>
              <button className={`pt-row ${memory.tone}`} onClick={() => onOpen(card.id)}
                aria-label={`Open ${card.name}, ${card.age}. ${memory.text}`}>
                <span className="pt-who">
                  <strong>{card.name}</strong>
                  <span className="pt-age">{card.age}, {card.sex}</span>
                  <span className="pt-summary">{card.summary}</span>
                </span>
                <span className={`state ${range.tone} pt-range`}><range.Icon size={16} aria-hidden="true" /><span><i>Ranges alone</i>{range.text}</span></span>
                <span className={`state ${memory.tone} pt-mem`}>
                  {reads ? <LoaderCircle className="spin" size={16} /> : <memory.Icon size={16} aria-hidden="true" />}
                  <span><i>With memory</i>{reads ? 'Reading memory' : memory.text}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </article>
  )
}
