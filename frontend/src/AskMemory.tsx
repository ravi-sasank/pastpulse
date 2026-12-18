import { type FormEvent, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { FileText, LoaderCircle, MessageCircleQuestion, TriangleAlert } from 'lucide-react'
import { api } from './api'
import { dollars, showDate, tieDates } from './format'
import type { Asked } from './types'

const IDEAS = [
  'Has this patient reacted badly to anything they are taking now?',
  'What went wrong the last time they were in hospital?',
  'Which medicines have caused them trouble?',
]

// Hindsight writes the answer in markdown. A doctor only needs the words.
// Dates come back as 2026-03-10. A doctor reads 10 March 2026, so the screen rewrites them.
const plain = (text: string) => tieDates(
  text.replace(/[*_#`>]/g, '').replace(/\n{3,}/g, '\n\n')
    .replace(/\b\d{4}-\d{2}-\d{2}\b/g, (iso) => showDate(iso)).trim())

interface Props { id: string; name: string; cost: number; onAsked: () => void }

// A free question for one patient's memory. The answer always comes with the original
// records it rests on, and says so when it rests on none.
export default function AskMemory({ id, name, cost, onAsked }: Props) {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [answer, setAnswer] = useState<Asked | null>(null)

  async function ask(text: string) {
    if (busy || text.trim().length < 3) return
    setBusy(true)
    setError('')
    try {
      setAnswer(await api.ask(id, text))
      onAsked()
    } catch (problem) {
      setError((problem as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); ask(question) }

  return (
    <section className="ask" aria-label={`Ask ${name}’s memory`}>
      <h3><MessageCircleQuestion size={18} aria-hidden="true" />Ask {name}’s memory</h3>
      <form onSubmit={submit}>
        <input type="text" aria-label="Your question" maxLength={300} value={question}
          placeholder="For example: has this patient reacted to contrast dye before?"
          onChange={(e) => setQuestion(e.target.value)} disabled={busy} />
        <button className="primary" type="submit" disabled={busy || question.trim().length < 3}>
          {busy && <LoaderCircle className="spin" size={18} />}
          {busy ? 'Asking' : cost > 0 ? `Ask, about ${dollars(cost)}` : 'Ask'}
        </button>
      </form>
      {!answer && !busy && (
        <div className="ideas">
          {IDEAS.map((idea) => (
            <button key={idea} className="ghost" onClick={() => { setQuestion(idea); ask(idea) }}>{idea}</button>
          ))}
        </div>
      )}
      {error && <p className="caution" role="alert"><TriangleAlert size={16} aria-hidden="true" />{error}</p>}
      <AnimatePresence mode="wait" initial={false}>
        {answer && !busy && (
          <motion.div key={answer.question + answer.answer} className="answer" initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}>
            <p className="asked">{answer.question}</p>
            <p className="said">{plain(answer.answer)}</p>
            {answer.sources.length > 0 ? (
              <>
                <h4><FileText size={16} aria-hidden="true" />From the original records</h4>
                {answer.sources.map((source) => (
                  <blockquote key={source.date + source.text}>
                    {source.text}<footer>Written {showDate(source.date)}</footer>
                  </blockquote>
                ))}
              </>
            ) : (
              <p className="caution"><TriangleAlert size={16} aria-hidden="true" />
                No original record supports this answer. Please read the full file.</p>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  )
}
