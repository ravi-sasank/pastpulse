# I Stopped Showing Hindsight Today's Lab Results

My agent found an old kidney injury in a patient's history. Then it told the doctor not to worry.

This is the reply, word for word, from one of my test runs:

> The patient's current renal markers and electrolyte levels are within normal ranges on day 2, and their clinical status is stable, unlike the previous episode of acute kidney injury.

Every fact in that sentence is true. The conclusion is exactly the mistake I was trying to prevent. The memory did its job. My question was the problem, and fixing it changed how I think about building agents that remember.

## What PastPulse does

A lab result can be normal and still be a warning for one particular person.

Take Venkat, 61, one of the invented patients I test with. He had contrast dye for a heart scan. Two days later his creatinine, a kidney marker, reads 0.9, then 1.0, then 1.1. The normal range goes up to 1.3, so an ordinary system shows green and moves on.

But in March the same dye pushed his creatinine up the same way, and four days later he had an acute kidney injury. That fact is in his file. At two in the morning, nobody is going to read the whole file.

PastPulse reads it for them. It compares today's results with how this patient was harmed before, and it speaks up when the two start to look alike.

![With memory: creatinine is rising, as it did before the acute kidney injury](https://raw.githubusercontent.com/ravi-sasank/patient-memory/main/docs/images/with-memory.png)

The stack is small: FastAPI and SQLite at the back, React and TypeScript at the front, and [Hindsight agent memory](https://github.com/vectorize-io/hindsight) holding each patient's history. Every patient gets a separate memory bank, so two histories can never mix.

Hospital records go in with `retain`. Each one keeps its own document id, so sending it again doesn't store it twice, and its real date:

```python
items = [{"document_id": record["id"], "content": record["text"],
          "context": record["kind"],
          "timestamp": f"{record['date']}T10:00:00+05:30"}
         for record in records]
await self.client.aretain_batch(bank_id=bank, items=items)
```

## The design that looked right and scored 12 out of 21

My first serious version did the obvious thing. It sent Hindsight today's results and asked, for each body system, whether the doctor should review anything, given this patient's past.

I tested it on five patients who shared one identical chart on purpose. If the numbers are the same for everyone, only memory can explain a different answer. I ran each patient three times, and added checks that the agent learns from a doctor's decision. That made 21 checks.

It passed 12.

The failures were strange. The agent wasn't forgetting. It kept finding the old event and then arguing itself out of it, because today's numbers were "within the normal range". One reply said there was no need for review "despite his history of a bleeding stomach ulcer".

I had given a language model two things: a subtle pattern from the past, and a loud, simple fact that everything was in range. The simple fact won.

## Splitting the job in two

So I stopped showing it today's results.

Now Hindsight gets one job: report what harmed this patient before, when it happened, and what it was linked to. The question never mentions that today's numbers look fine, because the model doesn't know them.

```python
reply = await self.client.areflect(
    bank_id=bank, query=question, budget="mid",
    response_schema=SCHEMA, include_facts=True)
```

The `response_schema` matters. Instead of a paragraph, I get a list of events, each with a body system, a date, an effect and the causes it was linked to. The [Hindsight documentation](https://hindsight.vectorize.io/) covers structured output for `reflect`, and it turned my prompt problem into a data problem.

Ordinary code does the rest. It asks two questions. Is something drifting in the harmful direction inside the normal range? And is the old cause present again today?

```python
def present_now(linked_to, exposures):
    """Which causes of the past event is the patient exposed to again today?"""
    links = [clean(link) for link in linked_to]
    links = [link for link in links if link and link not in NO_CAUSE]
    return [name for name in exposures
            if any(contains(clean(name), link) or contains(link, clean(name))
                   for link in links)]
```

There is no model in that function. It gives the same answer every time, and I can write a test for it.

The score went from 12 to 19. Adding the normal ranges and the hospital's time zone took it to 20, because some dates had been moving back by a day. The last failure was a rule of my own that threw away a correct answer. I deleted the rule and got 21 out of 21.

## The pair that proves it

My favourite test is Venkat's neighbour, Prakash. Same dye, same day, same creatinine: 0.9, 1.0, 1.1.

PastPulse warns about Venkat and stays quiet about Prakash, who has had the dye before without harm.

| | Venkat | Prakash |
|---|---|---|
| Creatinine | 0.9, 1.0, 1.1 | 0.9, 1.0, 1.1 |
| Without memory | All results in range | All results in range |
| What memory knows | This dye injured his kidneys in March | He has had this dye safely |
| With memory | Review kidneys | Nothing to review |

No threshold can separate these two men. A stricter limit would flag both, and a looser one would miss both. This is the clearest case I have found for [agent memory](https://vectorize.io/what-is-agent-memory) as the core of a product rather than an extra.

You can also watch it learn. The app replays a patient's history from empty, one record at a time, while today's results stay fixed. Dengue arrives, and nothing changes. A rash arrives, and nothing changes. Then the March record arrives, and the same "normal" creatinine becomes a warning.

![The memory of one patient growing from empty to a useful warning](https://raw.githubusercontent.com/ravi-sasank/patient-memory/main/docs/images/watch-it-learn.png)

Doctors teach it too. When a doctor clears an alert with a reason, that decision is retained in the same bank, and the app stops repeating the alert.

## What I would tell myself at the start

**Separate remembering from judging.** Let memory report the past. Let code compare it with the present. When one prompt did both, the easy fact drowned out the important one.

**Ask twice when a miss is expensive.** Two answers to the same question don't always contain the same events. I ask two times, and either answer can raise an alert. Both must be readable before the app says "nothing to review".

**Silence must never mean failure.** If memory can't be reached, the screen says so. It never shows a reassuring green.

**Show the source.** Every alert opens the original hospital note. If no record supports what the model said, the alert says that too. A doctor shouldn't have to trust my agent. They should be able to check it.

**Make memory the only variable.** Identical charts and different histories gave me a test that couldn't be passed by luck or by a clever threshold.

## What it can't do yet

My 21 checks used invented patients, and no doctor has approved the ranges or rules. A perfect score on a small test I wrote myself isn't proof of medical safety. PastPulse doesn't diagnose or prescribe. It can't read scanned reports, and it has no logins, so it isn't ready for a real ward.

What I trust is the shape of it: memory remembers, code compares, and the doctor decides.

The code is here: [PastPulse on GitHub](https://github.com/ravi-sasank/patient-memory). If you have built an agent that found the right memory and then ignored it, I would like to hear how you fixed it.

Thanks to Code.in for setting the challenge, and to the Vectorize team for Hindsight.
