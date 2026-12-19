# PastPulse

An AI agent that remembers every hospital patient, so any doctor on any shift knows
what is different about *this* patient. Memory is powered by
[Hindsight](https://github.com/vectorize-io/hindsight).

> Demo with invented patients only. The ranges and rules have not been approved by a
> doctor. The app never diagnoses or prescribes. The doctor always decides.

## The idea

A result can be normal and still be a warning for one particular patient. The ward has
six invented patients, each with their own illness, medicines, results and history. For
five of them every result is in range. The app still asks the doctor to look at four of
them, because today's results are moving the way they did before something went wrong.

Venkat and Prakash are a matched pair: the same contrast dye on the same day, and the same
creatinine of 0.9, 1.0 and 1.1. Venkat gets a warning, because that dye injured his
kidneys in March. Prakash has had it before without harm, so the app stays quiet. The
only thing that can explain the difference is memory.

| Without memory | With memory |
|---|---|
| ![All 17 results are in range](docs/images/without-memory.png) | ![Creatinine is rising, as it did before the acute kidney injury](docs/images/with-memory.png) |

## What else it does

| Screen | What it is for |
|---|---|
| **Home** | The ward at a glance: how many patients a plain range check flags, and how many memory flags |
| **Why this alert?** | Shows the three steps behind an alert: what Hindsight reported, what our code traced, what our code compared |
| **Check a new order** | Before a medicine is ordered, asks the patient's memory about earlier reactions to it or to a relative of it (for example, ibuprofen and diclofenac). It never says "safe": no record is not clearance |
| **Ask memory** | A free question to one patient's memory, answered with the original records behind it |
| **Compare** | Two patients side by side, to show why the same numbers mean different things |
| **Ward handover** | One printable page for the next shift: who needs a look, and why |
| **Look inside** | Free look at the facts Hindsight itself stored for a patient, and the standing rules set on that memory |
| **How it was tested** | The real test history against Hindsight, in plain words |

Press `/` anywhere to search for a patient or a page.

## Watch it learn

Press **Watch it learn** to replay a patient's memory from empty, one record at a time.
Today's results never change, but the advice gets better as the memory grows. After a
doctor clears an alert, that decision becomes part of the memory too.

![The memory of one patient growing from empty to a useful warning](docs/images/watch-it-learn.png)

More detail: [how Hindsight is used](docs/hindsight.md).

## Add a lab report

Press **Results** and drop in the laboratory's PDF. Plain code reads the values and turns
units such as lakh/cumm into the ones the app uses. It uses no AI and costs nothing.

- Nothing is saved until a person has checked the form.
- A missing or unknown unit is never guessed. That value is left for a person to type.
- If the report names another patient, the app says so and will not save by accident.

Try it with the invented reports in `sample_reports/`. Scans and photos are not read yet.

## Who does what

| Step | Done by |
|---|---|
| Is a result out of range, or moving the wrong way? | Code |
| What harmed this patient before, and what was it linked to? | **Hindsight** |
| Is that cause present again today? | Code |
| Has a doctor already cleared exactly this? | Code, from the doctor's saved decision |

Hindsight never sees today's results when it reports the past. In an early version it
did, and it dismissed real warnings because the numbers were "in range".

## The lights

| Light | Meaning |
|---|---|
| Green | In range |
| Orange | In range, but near a limit (the last quarter of the range), or moving as it did before a past problem |
| Red | Out of range |

Each light also has an icon and a word, so it does not depend on colour alone.

## How Hindsight is used

- **One memory bank per patient**, so histories never mix.
- **Retain:** hospital records and doctors' decisions, in Indian time.
- **Reflect:** one structured question about past harm, asked twice. Either answer can
  raise an alert, but both must be readable before the patient is shown as clear.
- **Standing rules (directives):** every bank carries three permanent rules: answer only
  from the records, never diagnose, and never treat a missing record as safety.
- **Reflect for a new order and for free questions:** each with its source facts, so every
  answer shows the records it came from.
- **Look inside:** lists the facts Hindsight stored for a patient (free, no question asked).
- **Evidence:** alerts link back to the original hospital record.
- **Corrections:** a doctor can mark a remembered event as wrong. It stops raising
  alerts, and the correction is remembered too.

## What happens when something goes wrong

| Problem | What the app does |
|---|---|
| Hindsight is down or out of credits | Says memory is unavailable, never "nothing to review", and keeps earlier alerts |
| The AI gets a date wrong | Fixes it from the original record, or marks it as not confirmed |
| The AI describes something not in the file | Still shows the alert, and says that no record supports it |
| The AI files an event under the wrong body system | Also matches it by the tests it mentions |
| Someone types an impossible number, or one that is already saved | Refuses it, or asks before replacing it |
| The backend stops | Locks the page, explains why, and reconnects by itself |
| Another website tries to use the app | Is refused, so it cannot read data or spend credits |
| A change needs to be traced | Activity shows who changed what, and when |
| The database is damaged | A copy is saved on each day the app is started, and the last 7 are kept |

## Run it

    bash backend.sh          # practice mode, free
    bash backend.sh live     # real Hindsight, about $0.10 per history check
    bash backend.sh test     # free tests (138)

Then open http://127.0.0.1:8010 for the dashboard, or add `/docs` for the raw API. Live mode needs a Hindsight API key. `bash memory_test.sh`
asks for it once and saves it in the hidden file `.env`, which is never uploaded.

A history is read again only when a record, medicine, decision or correction is added. New lab
results are compared for free. The app stops after 60 questions ($3) in total. Set
`MAX_QUESTIONS` to change that.

## Test results with the real Hindsight

| Version | Score | What we learned |
|---|---|---|
| One broad question | 6/7 | Missed a past bleed |
| One question per body system | 12/21 | Found the past event, then dismissed it |
| Hindsight reports, code decides | 19/21 | False alarms, and dates off by a day |
| Ranges and time zone added | 20/21 | A rule of ours discarded a correct answer |
| Current | 21/21 | Same 5 patients, 3 rounds each, plus learning from the doctor |

These scores come from the first five patients, who shared one identical chart on
purpose. Hindsight has also read the histories of the patients in the app now, once, on
16 December 2026. Both of its answers were right for all five with a history, and they are
kept as a free test. This is a small test on invented patients, and not proof of medical
safety.

## Reviewed with Band

Two agents in Band Desktop reviewed the code: one looked for risks and the other checked
each finding. They found five real bugs, which are now fixed and tested. See
[what they found](docs/band-review.md).

## Files

    backend/patient_memory/clinical.py   medical rules, no AI
    backend/patient_memory/memory.py     Hindsight, and the free practice memory
    backend/patient_memory/report.py     reads lab reports (PDF)
    backend/patient_memory/grounding.py  traces what the AI said back to the original records
    backend/patient_memory/agent.py      joins numbers, memory and decisions, and the replay
    backend/patient_memory/store.py      SQLite database
    backend/patient_memory/api.py        web API
    backend/patient_memory/seed.py       sample patients
    backend/tests/                       free tests
    frontend/src/                        dashboard: React 19, TypeScript, Lucide, Motion
    frontend/dist/                       the built dashboard, served by the backend
    sample_reports/                      invented lab reports to try
    memory_test/                         paid test against the real Hindsight, with results
    docs/hindsight.md                    how Hindsight is used
    docs/band-review.md                  how Band was used

## Change the dashboard

Needs Node 22 or newer, with the backend running in another Terminal tab:

    cd frontend
    npm install
    npm run dev      # live preview while you edit
    npm run build    # checks the types and updates frontend/dist

## Not done yet

Reading scanned reports, logins and shared learning between patients. There are no
logins, so run it only on your own computer.
