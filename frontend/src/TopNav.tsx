import { useEffect, useRef, useState } from 'react'
import { Bell, ChevronDown, ClipboardList, FlaskConical, GitCompareArrows, History, House, Menu, Moon, Search, Sun, UserPlus, Users, X } from 'lucide-react'
import { NAME } from './brand'
import { dollars } from './format'
import { wardStatus } from './wardStatus'
import type { Card, Usage } from './types'

export type Page = 'home' | 'patients' | 'patient' | 'handover' | 'tested' | 'compare'

interface Props {
  page: Page
  selected: string
  cards: Card[]
  usage: Usage | null
  theme: string
  onTheme: () => void
  onHome: () => void
  onGo: (page: 'patients' | 'handover' | 'tested' | 'compare') => void
  onSearch: () => void
  onOpen: (id: string) => void
  onAdd: () => void
}

// The menu that stays on every screen. The patient list opens beneath "Patients". On a phone
// the links fold into one menu button.
export default function TopNav({ page, selected, cards, usage, theme, onTheme, onHome, onGo, onOpen, onAdd, onSearch }: Props) {
  const [menu, setMenu] = useState(false)     // the folded menu on a phone
  const [patients, setPatients] = useState(false)
  const [bell, setBell] = useState(false)
  const root = useRef<HTMLElement>(null)

  // Close whatever is open on a click elsewhere, or Escape.
  useEffect(() => {
    const away = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) { setPatients(false); setMenu(false); setBell(false) }
    }
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setPatients(false); setMenu(false); setBell(false) }
    }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', escape) }
  }, [])

  const done = () => { setPatients(false); setMenu(false); setBell(false) }
  const review = cards.filter((card) => card.status === 'review')
  const current = (on: boolean) => (on ? 'page' : undefined)

  return (
    <header className="topnav" ref={root}>
      <h1 className="hidden">{NAME}</h1>
      <button className="tn-brand" onClick={() => { done(); onHome() }} aria-label={`${NAME}, home`}>
        <img src="/icon.svg" alt="" width={26} height={26} />{NAME}
      </button>

      <button className="icon tn-burger" aria-expanded={menu} aria-controls="main-menu"
        aria-label={menu ? 'Close the menu' : 'Open the menu'} onClick={() => { setMenu(!menu); setPatients(false) }}>
        {menu ? <X size={20} /> : <Menu size={20} />}
      </button>

      <nav id="main-menu" className={`tn-links${menu ? ' open' : ''}`} aria-label="Main">
        <button aria-current={current(page === 'home')} onClick={() => { done(); onHome() }}>
          <House size={17} aria-hidden="true" />Home
        </button>

        <div className="tn-patients" onMouseEnter={() => setPatients(true)} onMouseLeave={() => setPatients(false)}>
          <button aria-current={current(page === 'patients' || page === 'patient')} aria-expanded={patients}
            aria-haspopup="true" aria-controls="patient-menu"
            onClick={() => { done(); const id = selected || cards[0]?.id; if (id) onOpen(id); else onGo('patients') }}
            onKeyDown={(e) => { if (e.key === 'ArrowDown') { e.preventDefault(); setPatients(true) } }}>
            <Users size={17} aria-hidden="true" />Patients
            <ChevronDown className={`tn-chevron${patients ? ' up' : ''}`} size={16} aria-hidden="true" />
          </button>
          {patients && (
            <div className="tn-menu" id="patient-menu">
              {cards.map((card) => {
                const { tone, Icon, text } = wardStatus(card, true)
                return (
                  <button key={card.id} title={text} aria-current={current(page === 'patient' && card.id === selected)}
                    onClick={() => { done(); onOpen(card.id) }}>
                    <span className={`tn-dot ${tone}`}><Icon size={15} aria-hidden="true" /></span>
                    <span className="tn-name">{card.name}</span>
                    <span className="tn-age">{card.age}</span>
                  </button>
                )
              })}
              <button className="tn-add" onClick={() => { done(); onAdd() }}>
                <UserPlus size={16} aria-hidden="true" /><span className="tn-name">Add a patient</span>
              </button>
            </div>
          )}
        </div>

        <button aria-current={current(page === 'compare')} onClick={() => { done(); onGo('compare') }}>
          <GitCompareArrows size={17} aria-hidden="true" />Compare
        </button>
        <button aria-current={current(page === 'handover')} onClick={() => { done(); onGo('handover') }}>
          <ClipboardList size={17} aria-hidden="true" />Ward handover
        </button>
        <button aria-current={current(page === 'tested')} onClick={() => { done(); onGo('tested') }}>
          <FlaskConical size={17} aria-hidden="true" />How it was tested
        </button>
      </nav>

      <div className="tn-right">
        <button className="tn-search" onClick={() => { done(); onSearch() }} aria-label="Search patients and pages">
          <Search size={17} aria-hidden="true" /><span>Search</span><kbd>/</kbd>
        </button>
        <div className="tn-bell">
          <button className="icon" aria-expanded={bell} aria-haspopup="true" aria-controls="bell-panel"
            aria-label={review.length ? `${review.length} patients need review` : 'No patients need review'}
            onClick={() => { setBell(!bell); setPatients(false) }}>
            <Bell size={19} />{review.length > 0 && <b className="tn-badge" key={review.length}>{review.length}</b>}
          </button>
          {bell && (
            <div className="tn-menu tn-alerts" id="bell-panel">
              <p className="tn-title">{review.length ? 'Needs review' : 'Nothing needs review'}</p>
              {review.length === 0 && <p className="tn-none">Read each patient’s memory to see who needs a closer look.</p>}
              {review.map((card) => (
                <button key={card.id} onClick={() => { done(); onOpen(card.id) }}>
                  <span className="tn-dot watch"><History size={15} aria-hidden="true" /></span>
                  <span className="tn-name">{card.name}</span>
                  <span className="tn-age">{card.age}</span>
                  <span className="tn-why">{wardStatus(card, true).text}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {usage && (
          <span className={`tn-mode ${usage.mode}`} title={usage.mode === 'practice'
            ? 'Sample answers, free' : `${dollars(usage.estimated_cost_usd)} of credit used`}>
            <i aria-hidden="true" />{usage.mode === 'practice' ? 'Practice mode' : 'Live memory'}
          </span>
        )}
        <button className="icon" onClick={onTheme}
          aria-label={theme === 'night' ? 'Switch to day colours' : 'Switch to night colours'}>
          {theme === 'night' ? <Sun size={19} /> : <Moon size={19} />}
        </button>
      </div>
    </header>
  )
}
