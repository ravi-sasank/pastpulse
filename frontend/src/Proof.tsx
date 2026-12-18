// How the design was tested. These are the real scores from runs against Hindsight, kept here
// so a reader can see why the agent asks the past one question and leaves the decision to code.
const STEPS = [
  { score: 12, title: 'Gave Hindsight today’s results', note: 'It found the old event, then argued itself out of it because the numbers were in range.' },
  { score: 19, title: 'Asked only about the past', note: 'Hindsight reports what harmed the patient. Code compares that with today.' },
  { score: 20, title: 'Added normal ranges and the hospital time zone', note: 'Some dates had been moving back by one day.' },
  { score: 21, title: 'Removed a faulty rule of our own', note: 'It was throwing away a correct answer.' },
]

const PAIR: [string, string, string][] = [
  ['Creatinine', '0.9, 1.0, 1.1', '0.9, 1.0, 1.1'],
  ['Without memory', 'All results in range', 'All results in range'],
  ['What memory knows', 'This dye injured his kidneys in March', 'He has had this dye safely'],
  ['With memory', 'Review kidneys', 'Nothing to review'],
]

const RULES = [
  ['Memory reports, code decides', 'Hindsight is never shown today’s results. Ordinary code compares its answer with them.'],
  ['Ask twice when a miss is costly', 'Two answers are read in parallel. Either can raise an alert, and both must be readable before “nothing to review”.'],
  ['Silence never means failure', 'If memory cannot be reached, the screen says so. It never shows a reassuring green.'],
  ['Every alert shows its source', 'Each warning opens the original hospital record, and says so when no record supports it.'],
]

export default function Proof() {
  return (
    <article className="page proof">
      <header className="page-head"><div>
        <h2>How it was tested</h2>
      <p className="soft">
        21 checks on invented patients with the real Hindsight. In these runs five patients shared one
        identical chart on purpose, so only memory could explain a different answer.
      </p>
      </div></header>

      <ol className="score-list" aria-label="Score after each change">
        {STEPS.map((step) => (
          <li key={step.title}>
            <div className="score-row">
              <strong>{step.title}</strong>
              <span className="score-num">{step.score}<small> of 21</small></span>
            </div>
            <div className="bar" role="img" aria-label={`${step.score} of 21 checks passed`}>
              <i style={{ width: `${(step.score / 21) * 100}%` }} />
            </div>
            <p className="soft">{step.note}</p>
          </li>
        ))}
      </ol>

      <h3>The matched pair</h3>
      <p className="soft">Same dye, same day, same creatinine. No threshold can separate these two patients.</p>
      <table className="pair-table">
        <thead><tr><th scope="col"><span className="hidden">Measure</span></th><th scope="col">Venkat</th><th scope="col">Prakash</th></tr></thead>
        <tbody>
          {PAIR.map(([label, venkat, prakash]) => (
            <tr key={label}><th scope="row">{label}</th><td>{venkat}</td><td>{prakash}</td></tr>
          ))}
        </tbody>
      </table>

      <h3>Four rules it follows</h3>
      <ul className="rules">
        {RULES.map(([title, text]) => <li key={title}><strong>{title}</strong><span>{text}</span></li>)}
      </ul>

      <p className="fineprint">
        What this is not: the patients are invented and no doctor has approved the ranges or rules. A perfect
        score on a small test is not proof of medical safety. PastPulse points things out. The doctor decides.
      </p>
    </article>
  )
}
