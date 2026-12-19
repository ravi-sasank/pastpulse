"""The patient's memory.

HindsightMemory uses the real Hindsight and costs credits. PracticeMemory is free
and is for building the screens: it knows only the sample patients' records.

Both offer the same two functions:
    sync(patient, records)          store records that Hindsight has not seen yet
    read_history(patient, records)  return a list of Answers about past harm
"""
import asyncio
from dataclasses import dataclass, field

from aiohttp import ClientConnectorError

from .clinical import SYSTEMS, TESTS, clean, contains, family_of

PRICE_PER_QUESTION = 0.05  # US dollars for one Hindsight "reflect", December 2026
TIME_ZONE = "Asia/Kolkata"

MISSION = (
    "You report what one hospital patient's own records say, exactly and "
    "completely. Use only stored memories. Never diagnose, prescribe, invent "
    "history or judge whether the patient is fine today."
)

# Standing rules Hindsight keeps for every patient bank. They are set once and apply to
# every answer it gives, so the safety wording does not depend on a single question.
DIRECTIVES = [
    ("only-the-records",
     "Answer only from this patient's stored records. If the records do not say it, "
     "say the records do not say it. Never fill a gap from general medical knowledge."),
    ("no-diagnosis",
     "Never diagnose, prescribe, recommend a treatment or say a patient is safe. "
     "Report what happened and when. The doctor decides what to do."),
    ("never-clearance",
     "Never treat the absence of a record as proof of safety. Say 'no reaction is "
     "recorded', never 'no reaction'."),
]

# Hindsight writes a text answer first and then fills these fields from it, so the
# question asks for every field to be stated in the text.
SCHEMA = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "description": "Every past event listed in the answer. Empty if none.",
            "items": {
                "type": "object",
                "properties": {
                    "body_system": {"type": "string",
                                    "description": "The name after System."},
                    "what_happened": {"type": "string"},
                    "date": {"type": "string"},
                    "effect": {"type": "string",
                               "description": "The text after Effect, or 'none'."},
                    "harmed": {"type": "boolean",
                               "description": "true only if the answer says Harmed: yes"},
                    "linked_to": {"type": "array", "items": {"type": "string"},
                                  "description": "The names after Linked to. "
                                                 "Empty if none."},
                },
                "required": ["body_system", "what_happened", "date", "effect",
                             "harmed", "linked_to"],
            },
        },
    },
    "required": ["events"],
}


# For "Check a new order": past reactions to one medicine or to its relatives.
ORDER_SCHEMA = {
    "type": "object",
    "properties": {
        "reactions": {
            "type": "array",
            "description": "Every past reaction listed in the answer. Empty if none.",
            "items": {
                "type": "object",
                "properties": {
                    "medicine": {"type": "string",
                                 "description": "The medicine named after Medicine."},
                    "what_happened": {"type": "string"},
                    "date": {"type": "string"},
                    "effect": {"type": "string"},
                    "same_medicine": {"type": "boolean",
                                      "description": "true only if the answer says "
                                                     "Same medicine: yes"},
                },
                "required": ["medicine", "what_happened", "date", "effect",
                             "same_medicine"],
            },
        },
    },
    "required": ["reactions"],
}


class MemoryUnavailable(Exception):
    """Hindsight could not be used. The app must say so, never "all clear"."""


@dataclass
class Answer:
    """One reply about a patient's past. error is set when it cannot be trusted."""
    events: list = field(default_factory=list)
    memories: list = field(default_factory=list)  # {"text", "record_id"}
    error: str = ""
    text: str = ""  # a written answer, for free questions


def build_question(patient):
    # Today's results are never included, so "all in range" cannot bias the reply.
    lines = []
    for system in SYSTEMS:
        tests = []
        for name, test in TESTS.items():
            if test.system == system:
                low, high = test.range_for(patient["sex"])
                tests.append(f"{name} (range {low} to {high} {test.unit})")
        lines.append(f"- {system}: {', '.join(tests)}")
    return (
        "Search this patient's records for every past illness, injury, bleed, "
        "dangerous reading and complication. Go through all of these body systems, "
        "even if the patient recovered:\n" + "\n".join(lines) + "\n\n"
        "Write one line for each event in exactly this form:\n"
        "System: name | Event: what happened | Date: YYYY-MM-DD | Effect: text | "
        "Harmed: yes or no | Linked to: names\n\n"
        "System: one name from the list above, or 'other'.\n"
        "Effect: the symptoms, the complication a doctor recorded, or the treatment "
        "it needed, in the records' own words. Write 'none' if the records give "
        "only readings.\n"
        "Harmed is 'yes' only if there is an effect. It is 'no' for readings inside "
        "the ranges above and for a change that settled without treatment. A "
        "planned procedure is not an event, but a complication of one is.\n"
        "Linked to: choose every name that the records connect with the event, as "
        "its cause or as something the patient was taking or had just been given "
        f"when it happened. Choose only from: {', '.join(patient['exposures'])}. "
        "Write 'none' if the records connect it with something else.\n\n"
        "If there are no past events, write 'No past events'."
    )


def build_order_question(medicine):
    # Only the medicine is named. Nothing about today's results is included.
    return (
        f"A doctor is about to order {medicine} for this patient. Search the records "
        f"for every time this patient had a reaction, allergy, bleed, injury or "
        f"dangerous reading linked to {medicine}, or to a different medicine of the "
        "same kind or family.\n\n"
        "Write one line for each in exactly this form:\n"
        "Medicine: the medicine the records name | Event: what happened | "
        "Date: YYYY-MM-DD | Effect: the symptoms, the complication or the treatment, "
        f"in the records' own words | Same medicine: yes if the records name {medicine} "
        "itself, no if only a related medicine\n\n"
        "Use only what the records say. If there is no such reaction, write "
        "'No reaction recorded'."
    )


def is_order_readable(output):
    return (isinstance(output, dict) and isinstance(output.get("reactions"), list)
            and all(isinstance(r, dict)
                    and all(isinstance(r.get(key), str) for key in
                            ("medicine", "what_happened", "date", "effect"))
                    and r["what_happened"].strip()
                    and isinstance(r.get("same_medicine"), bool)
                    for r in output["reactions"]))


def is_readable(output):
    """Check the shape of a reply before trusting it."""
    allowed = {*SYSTEMS, "other"}
    return (isinstance(output, dict) and isinstance(output.get("events"), list)
            and all(isinstance(event, dict)
                    and all(isinstance(event.get(key), str) for key in
                            ("body_system", "what_happened", "date", "effect"))
                    and clean(event["body_system"]) in allowed
                    and event["what_happened"].strip()
                    and isinstance(event.get("harmed"), bool)
                    and isinstance(event.get("linked_to"), list)
                    and all(isinstance(link, str) for link in event["linked_to"])
                    for event in output["events"]))


async def try_twice(call, wait=2):
    """Repeat a call once if Hindsight was briefly busy or out of reach.

    A timeout is not repeated, because the question may already have been paid for.
    """
    try:
        return await call()
    except Exception as error:
        busy = getattr(error, "status", None) in (429, 500, 502, 503, 504)
        if not busy and not isinstance(error, ClientConnectorError):
            raise
    await asyncio.sleep(wait)
    return await call()


class HindsightMemory:
    mode = "live"
    # Asked twice, because one answer can miss something. Either can raise an alert.
    questions_per_read = 2
    questions_per_ask = 1
    questions_per_order = 1

    def __init__(self, base_url, api_key):
        from hindsight_client import Hindsight
        self.client = Hindsight(base_url=base_url, api_key=api_key, timeout=120)
        self._ruled = set()  # banks whose standing rules are already in place

    async def close(self):
        await self.client.aclose()

    async def sync(self, patient, records):
        bank = patient["bank_id"]
        try:
            await try_twice(lambda: self.client.acreate_bank(
                bank_id=bank, name=bank, reflect_mission=MISSION))
            # Without this, Indian dates can move back a day.
            await try_twice(lambda: self.client.aupdate_bank_config(
                bank_id=bank, default_timezone=TIME_ZONE))
            await self._set_rules(bank)
            if records:
                # Each record keeps its own id, so repeating this stores nothing twice.
                items = [{"document_id": record["id"], "content": record["text"],
                          "context": record["kind"],
                          "timestamp": f"{record['date']}T10:00:00+05:30"}
                         for record in records]
                await try_twice(lambda: self.client.aretain_batch(bank_id=bank,
                                                                  items=items))
        except Exception as error:
            raise MemoryUnavailable(explain(error)) from error

    async def _set_rules(self, bank):
        """Put the standing rules on the bank once. A failure here never blocks a read."""
        if bank in self._ruled:
            return
        try:
            have = await self.client.alist_directives(bank_id=bank)
            names = {getattr(item, "name", "") for item in (getattr(have, "items", None) or [])}
            for name, content in DIRECTIVES:
                if name not in names:
                    await self.client.acreate_directive(bank_id=bank, name=name,
                                                        content=content, priority=10)
            self._ruled.add(bank)
        except Exception:
            pass

    async def inspect(self, patient):
        """What Hindsight itself stored for this patient. Free: no question is asked."""
        try:
            reply = await try_twice(lambda: self.client.alist_memories(
                bank_id=patient["bank_id"], limit=200))
        except Exception as error:
            raise MemoryUnavailable(explain(error)) from error
        try:  # the standing rules that are really on the bank, not the ones we meant to set
            have = await self.client.alist_directives(bank_id=patient["bank_id"])
            rules = [item.content for item in (getattr(have, "items", None) or [])
                     if getattr(item, "is_active", True)]
        except Exception:
            rules = []
        units = [{"id": unit.id, "text": unit.text or "", "kind": unit.fact_type or "fact",
                 "record_id": unit.document_id or "", "date": (unit.var_date or "")[:10],
                 "entities": [e.strip() for e in (unit.entities or "").split(",") if e.strip()],
                 "seen": unit.proof_count or 1}
                for unit in reply.items if (unit.state or "valid") == "valid"]
        return {"facts": units, "rules": rules}

    async def read_history(self, patient, records):
        question = build_question(patient)
        return await asyncio.gather(*(self._ask(patient["bank_id"], question)
                                      for _ in range(self.questions_per_read)))

    async def ask(self, patient, question, records):
        """Answer one free question from this patient's records. Costs one question."""
        try:
            reply = await try_twice(lambda: self.client.areflect(
                bank_id=patient["bank_id"], query=question + ASK_RULES, budget="mid",
                include_facts=True))
        except Exception as error:
            raise MemoryUnavailable(explain(error)) from error
        facts = (reply.based_on.memories or []) if reply.based_on else []
        return Answer(text=reply.text.strip(), memories=[
            {"text": fact.text, "record_id": fact.document_id} for fact in facts])

    async def check_order(self, patient, medicine, records):
        """Past reactions to this medicine or its relatives. Costs one question."""
        try:
            reply = await try_twice(lambda: self.client.areflect(
                bank_id=patient["bank_id"], query=build_order_question(medicine),
                budget="mid", response_schema=ORDER_SCHEMA, include_facts=True))
        except Exception as error:
            raise MemoryUnavailable(explain(error)) from error
        if not is_order_readable(reply.structured_output):
            raise MemoryUnavailable(reply.structured_output_error
                                    or "Hindsight's reply could not be read.")
        facts = (reply.based_on.memories or []) if reply.based_on else []
        return Answer(
            events=reply.structured_output["reactions"],
            memories=[{"text": fact.text, "record_id": fact.document_id}
                      for fact in facts])

    async def _ask(self, bank, question):
        try:
            reply = await try_twice(lambda: self.client.areflect(
                bank_id=bank, query=question, budget="mid",
                response_schema=SCHEMA, include_facts=True))
        except Exception as error:
            return Answer(error=explain(error))
        if not is_readable(reply.structured_output):
            return Answer(error=reply.structured_output_error
                          or "Hindsight's reply could not be read.")
        facts = (reply.based_on.memories or []) if reply.based_on else []
        return Answer(
            events=reply.structured_output["events"],
            memories=[{"text": fact.text, "record_id": fact.document_id}
                      for fact in facts])


ASK_RULES = (
    "\n\nAnswer only from this patient's stored records, in two to four plain sentences "
    "for a busy doctor. Write dates like 14 March 2026, never 2026-03-14. If the records do not say, answer exactly: "
    "The records do not say."
)


def explain(error):
    return {
        401: "Hindsight did not accept the API key.",
        402: "The Hindsight account has run out of credits.",
        403: "Hindsight did not accept the API key.",
        429: "Hindsight is busy. Try again in a minute.",
    }.get(getattr(error, "status", None),
          f"Hindsight could not be reached ({type(error).__name__}).")


class PracticeMemory:
    mode = "practice"
    questions_per_read = 0
    questions_per_ask = 0
    questions_per_order = 0

    async def inspect(self, patient):
        return None  # practice mode has no Hindsight inside

    async def close(self):
        pass

    async def sync(self, patient, records):
        pass

    async def ask(self, patient, question, records):
        """No model here: list the records that share words with the question."""
        from .grounding import key_words
        wanted = key_words([question])
        ranked = sorted(((len(wanted & key_words([r["text"]])), r) for r in records),
                        key=lambda pair: -pair[0])
        found = [r for score, r in ranked if score][:3]
        text = ("Practice mode has no model. These records share words with the question."
                if found else "The records do not say.")
        return Answer(text=text, memories=[{"text": r["text"], "record_id": r["id"]}
                                           for r in found])

    async def check_order(self, patient, medicine, records):
        """No model here: use the hand-written events and a short list of relatives."""
        names = family_of(medicine)
        same = clean(medicine)
        found = []
        for record in records:
            for event in record.get("practice_events", []):
                text = clean(" ".join([event["what_happened"], event["effect"],
                                       *event["linked_to"]]))
                if not any(contains(text, name) for name in names):
                    continue
                # Name the medicines the record links, as the record writes them.
                named = [link for link in event["linked_to"]
                         if any(contains(clean(link), name) for name in names)]
                found.append({"medicine": ", ".join(named) or medicine,
                              "what_happened": event["what_happened"],
                              "date": event["date"], "effect": event["effect"],
                              "same_medicine": contains(text, same)})
        return Answer(events=found)

    async def read_history(self, patient, records):
        """Use the events written by hand beside each sample record."""
        return [Answer(
            events=[event for record in records for event in record["practice_events"]],
            memories=[{"text": record["text"], "record_id": record["id"]}
                      for record in records])]
