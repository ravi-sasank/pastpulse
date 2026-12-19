# How Hindsight is used

The ward has six patients with different illnesses, medicines and results. For five of
them, all 17 results are in range, so without memory the app can only say "in range".
With Hindsight it asks the doctor to look at four of them:

| Patient | Moving inside the normal range | What memory adds |
|---|---|---|
| Venkat | Creatinine rising after contrast dye | The same dye injured his kidneys in March 2026 |
| Suresh | Haemoglobin falling on diclofenac | He had a bleeding ulcer on it in August 2025 |
| Anitha | Platelets falling on heparin | She had a heparin reaction in May 2024 |
| Imran | Bedtime sugar falling on insulin | The same dose caused a severe low in June 2026 |
| Prakash | Creatinine rising after contrast dye | He has had the dye before without harm, so no alert |

**Venkat and Prakash are a matched pair.** Both had contrast dye on the same day, and
their creatinine is the same: 0.9, 1.0, 1.1. Only Venkat gets a warning, and only his
past can explain why. The sixth patient, Lakshmi, is on her first visit. She has nothing
to remember yet, so she gets ordinary out-of-range alerts.

## The flow

```mermaid
flowchart LR
    R[Hospital records] -->|retain| B[(One Hindsight bank<br/>per patient)]
    D[Doctor's decisions<br/>and corrections] -->|retain| B
    B -->|reflect, asked twice| H[Past harm and<br/>what it was linked to]
    H --> G[Traced to the<br/>original record]
    L[Today's results] --> C{Code compares}
    G --> C
    C -->|same direction,<br/>same cause present| A[Alert with proof]
    C -->|no match| N[Nothing to review]
    A -->|doctor reviews| D
```

The loop at the end is the learning: what a doctor decides goes back into memory.

## What we use

| Hindsight feature | How we use it | Where |
|---|---|---|
| Memory banks | One per patient, so histories never mix | `store.py`, `add_patient` |
| Retain | Records, doctors' decisions and corrections, each with its own document id, so nothing is stored twice | `memory.py`, `sync` |
| Timestamps and time zone | Each memory has its real date, in Indian time | `memory.py`, `sync` |
| Reflect with a response schema | One question returns a list of past events, their dates and their causes | `memory.py`, `build_question` and `SCHEMA` |
| Source facts | Each alert shows the original record behind it | `grounding.py`, `agent.py` |
| Reflect mission | Report only what the records say. Never diagnose | `memory.py`, `MISSION` |
| Directives | Three standing rules on every bank: records only, never diagnose, never treat a missing record as safety | `memory.py`, `DIRECTIVES` and `_set_rules` |
| Reflect with source facts, free question | "Ask memory": one free-text question, shown with the records behind the answer | `memory.py`, `ask` |
| Reflect with a second schema | "Check a new order": past reactions to a medicine or its relatives, as structured output | `memory.py`, `ORDER_SCHEMA` and `check_order` |
| List memories | "Look inside": the facts Hindsight itself stored, which cost no question | `memory.py`, `inspect` |

## How it improves over time

Press **Watch it learn** on any patient. Today's results stay the same, and the memory
is replayed from empty, one record at a time.

![The memory of one patient growing from empty to a useful warning](images/watch-it-learn.png)

1. **It starts blank.** With no records, it can say no more than an ordinary system.
2. **Each record adds to what it knows.** Dengue and a rash do not matter to today's
   results, so it stays quiet.
3. **One record changes the advice.** Once it knows that contrast dye injured Venkat's
   kidneys, the same "normal" creatinine becomes a warning.
4. **The doctor teaches it.** After a doctor clears an alert with a reason, it stops
   repeating it. If the doctor set a limit, the alert returns when that limit is passed.
5. **Mistakes can be corrected.** A wrong past event can be marked as wrong. It then
   stops raising alerts.

The replay is honest about how it works: Hindsight reads the whole history once, and
each event stays hidden until the step of the record it came from. This makes the
replay free and repeatable.

## What we learned by testing the real Hindsight

Our first design showed Hindsight today's results and asked what to review. It found the
past event and then **dismissed it because the numbers were in range**. That is the same
mistake the app exists to prevent.

| Design | Score |
|---|---|
| One broad question | 6 of 7 |
| One question per body system, with today's results | 12 of 21 |
| Hindsight reports the past, code decides | 19 of 21 |
| Normal ranges and time zone added | 20 of 21 |
| A rule of ours removed | **21 of 21** |

These scores come from our first five patients. They shared one identical chart on
purpose, so that only memory could explain a different answer. Hindsight has also read
the new patients once: both answers were right for all five who have a history.

So the work is now split. Hindsight is never shown today's results, and it only reports
the past. Code compares the two. The question is asked twice, because one answer can
miss something. The raw outputs are in [`memory_test/results`](../memory_test/results).

This is a small test on invented patients. It is not proof of medical safety.
