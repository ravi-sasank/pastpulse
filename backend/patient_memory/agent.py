"""The agent: joins today's numbers, the patient's memory and the doctor's decisions.

Opening a patient or adding results is free. Only check() asks Hindsight, and only
when the patient's history has changed since it was last read.
"""
import asyncio
import time
from collections import defaultdict
from dataclasses import asdict
from datetime import date, timedelta

from . import VERSION, clinical
from .grounding import ground, is_date, key_words, settle, when
from .memory import PRICE_PER_QUESTION, MemoryUnavailable

# Shown for the whole patient. Only "clear" means nothing was found.
REVIEW, CLEAR = "review", "clear"
NOT_CHECKED, UNAVAILABLE = "not_checked", "memory_unavailable"


class LimitReached(Exception):
    """The credit limit set for this app has been used up."""


class NotReadYet(Exception):
    """The patient's memory must be read before its growth can be replayed."""


def signature(alert):
    """Identifies an alert by its numbers and the past event behind it."""
    event = alert["past_event"]
    return f"{alert['kind']} | {alert['message']} | {event['date'] if event else ''}"


def event_key(event):
    """Two answers may word an event differently, but agree on system and date."""
    return clinical.clean(event["body_system"]), event["date"]


def decision_text(doctor, system, results_date, note):
    """How a doctor's decision is written into the patient's memory."""
    return (f"{doctor} reviewed the {system} results of {say_date(results_date)} and "
            f"cleared them: {note}")


def tells_of(record, decision):
    """Is this the record that was written for this decision?"""
    return record["kind"] == "doctor's decision" and record["text"].startswith(
        decision_text(decision["doctor"], decision["system"], record["date"],
                      decision["note"]))


def say_date(text):
    if not is_date(text):
        return text
    day = date.fromisoformat(text)
    return f"{day.day} {day:%B %Y}"


def readings_around(readings, event_date, before):
    """The readings that led up to a past event, to draw beside today's."""
    if not is_date(event_date):  # memory gave a vague date, such as "March 2026"
        return []
    middle = date.fromisoformat(event_date)
    start = (middle - timedelta(days=10)).isoformat()
    end = min((middle + timedelta(days=7)).isoformat(), before)
    return [r for r in readings if start <= r["date"] <= end]


class Agent:
    def __init__(self, store, memory, max_questions):
        self.store = store
        self.memory = memory
        self.max_questions = max_questions
        self._locks = defaultdict(asyncio.Lock)
        self._traces = {}  # patient id -> what the last read did, step by step

    async def check(self, patient_id):
        """Bring the patient's history up to date, then return the full view."""
        async with self._locks[patient_id]:  # two clicks must not pay twice
            patient = self.store.patient(patient_id)
            if not self._is_current(patient, self.store.history(patient_id)):
                self._traces[patient_id] = {"running": True, "started": time.monotonic(),
                                            "seconds": 0, "steps": []}
                try:
                    await self._read_history(patient)
                finally:
                    trace = self._traces[patient_id]
                    trace["running"] = False
                    trace["seconds"] = round(time.monotonic() - trace["started"], 1)
        return self.view(patient_id)

    async def inspect(self, patient_id):
        """Look inside this patient's Hindsight memory. Free, and changes nothing."""
        patient = self.store.patient(patient_id)
        inside = await self.memory.inspect(patient)
        if inside is None:
            return {"mode": self.memory.mode, "available": False, "total": 0,
                    "records": 0, "kinds": {}, "facts": [], "rules": []}
        units = inside["facts"]
        known = {record["id"] for record in self.store.records(patient_id)}
        units.sort(key=lambda unit: (unit["date"] == "", unit["date"], unit["text"]))
        kinds = {}
        for unit in units:
            unit["from_record"] = unit["record_id"] in known
            kinds[unit["kind"]] = kinds.get(unit["kind"], 0) + 1
        return {"mode": self.memory.mode, "available": True, "total": len(units),
                "records": len({u["record_id"] for u in units if u["from_record"]}),
                "kinds": kinds, "facts": units, "rules": inside["rules"]}

    async def ask(self, patient_id, question):
        """Answer one free question from the patient's memory, with the records behind it."""
        async with self._locks[patient_id]:
            patient = self.store.patient(patient_id)
            records = self.store.records(patient_id)
            if not records:
                return {"question": question, "answer": "This patient has no records yet.",
                        "sources": [], "unsupported": 0}
            if not self.store.reserve_questions(self.memory.questions_per_ask,
                                                self.max_questions):
                raise LimitReached
            try:
                new = [record for record in records if not record["synced"]]
                await self.memory.sync(patient, new)
                if self.memory.mode == "live":
                    self.store.mark_synced(record["id"] for record in new)
                reply = await self.memory.ask(patient, question, records)
            except MemoryUnavailable as error:
                self.store.log(patient_id, "App", f"A question could not be answered. {error}")
                raise
            by_id = {record["id"]: record for record in records}
            seen, sources = set(), []
            for memory in reply.memories:
                record = by_id.get(memory["record_id"])
                if record and record["id"] not in seen:
                    seen.add(record["id"])
                    sources.append({"date": record["date"], "kind": record["kind"],
                                    "text": record["text"]})
            sources.sort(key=lambda s: s["date"], reverse=True)
            self.store.log(patient_id, "Staff", f"Asked memory: {question}")
            untraced = sum(1 for m in reply.memories if m["record_id"] not in by_id)
            return {"question": question, "answer": reply.text, "sources": sources,
                    "unsupported": untraced}

    async def check_order(self, patient_id, medicine):
        """Before a medicine is ordered: has this patient reacted to it or to a relative?

        Hindsight only reports reactions it finds in the records. Code traces each one to
        the original record and chooses the wording. "None recorded" is never "safe".
        """
        async with self._locks[patient_id]:
            patient = self.store.patient(patient_id)
            records = self.store.records(patient_id)
            taking = any(clinical.contains(clinical.clean(name), clinical.clean(medicine))
                         or clinical.contains(clinical.clean(medicine), clinical.clean(name))
                         for name in patient["exposures"])
            result = {"medicine": medicine, "already_taking": taking, "reactions": [],
                      "sources": []}
            if not records:
                return {**result, "verdict": "no_records",
                        "summary": "This patient has no records yet, so there is nothing "
                                   "to check the order against."}
            if not self.store.reserve_questions(self.memory.questions_per_order,
                                                self.max_questions):
                raise LimitReached
            try:
                new = [record for record in records if not record["synced"]]
                await self.memory.sync(patient, new)
                if self.memory.mode == "live":
                    self.store.mark_synced(record["id"] for record in new)
                reply = await self.memory.check_order(patient, medicine, records)
            except MemoryUnavailable as error:
                self.store.log(patient_id, "App",
                               f"An order check for {medicine} could not be answered. {error}")
                raise
            found = {}
            names = clinical.family_of(medicine)
            for reaction in reply.events:
                # A reaction is traced only to a record that names the medicine, a
                # relative, or the medicine Hindsight gave. Loose word matches are not enough.
                named = {*names, *(clinical.clean(part) for part in reaction["medicine"].split(","))}
                relevant = [record for record in records if any(
                    name and clinical.contains(clinical.clean(record["text"]), name)
                    for name in named)]
                grounded = ground({**reaction, "body_system": "other", "harmed": True,
                                   "linked_to": []}, relevant)
                key = (grounded["record_id"], grounded["date"])
                old = found.get(key)
                if old is None or (grounded["same_medicine"] and not old["same_medicine"]):
                    found[key] = {k: grounded[k] for k in (
                        "medicine", "what_happened", "date", "effect", "same_medicine",
                        "record_id", "date_confirmed")}
            reactions = sorted(found.values(), key=lambda r: when(r), reverse=True)
            by_id = {record["id"]: record for record in records}
            seen, sources = set(), []
            # Records Hindsight used, kept only if they speak of this medicine or a relative.
            cited = [by_id[m["record_id"]] for m in reply.memories if m["record_id"] in by_id
                     and any(clinical.contains(clinical.clean(m["text"]), n) for n in names)]
            for record in [by_id[r["record_id"]] for r in reactions if r["record_id"]] + cited:
                if record["id"] not in seen:
                    seen.add(record["id"])
                    sources.append({"date": record["date"], "kind": record["kind"],
                                    "text": record["text"]})
            sources.sort(key=lambda source: source["date"], reverse=True)
            self.store.log(patient_id, "Staff", f"Checked a new order: {medicine}")
            if not reactions:
                return {**result, "verdict": "none_recorded", "sources": sources,
                        "summary": f"The records mention no reaction to {medicine} or "
                                   "to similar medicines. This is not clearance."}
            same = [r for r in reactions if r["same_medicine"]]
            summary = (f"This patient reacted to {medicine} before." if same else
                       f"This patient reacted before to a related medicine "
                       f"({', '.join(sorted({r['medicine'] for r in reactions}))}).")
            return {**result, "verdict": "review", "reactions": reactions,
                    "sources": sources, "summary": summary}

    def trace(self, patient_id):
        """The steps of the latest read, so the screen can show them as they happen."""
        trace = self._traces.get(patient_id)
        if not trace:
            return {"running": False, "seconds": 0, "steps": []}
        seconds = (round(time.monotonic() - trace["started"], 1) if trace["running"]
                   else trace["seconds"])
        return {"running": trace["running"], "seconds": seconds,
                "steps": [dict(step) for step in trace["steps"]]}

    def _step(self, patient_id, key, label, state="doing", detail="", source=""):
        """Record one step of the read that is running. A step is shown once."""
        trace = self._traces[patient_id]
        step = next((s for s in trace["steps"] if s["key"] == key), None)
        if step is None:
            step = {"key": key, "label": label}
            trace["steps"].append(step)
        step.update(label=label, state=state, detail=detail,
                    source=source or step.get("source", ""),
                    at=round(time.monotonic() - trace["started"], 1))

    async def _read_history(self, patient):
        pid = patient["id"]
        records = self.store.records(pid)
        if not records:  # a new patient: there is nothing to ask about
            self._step(pid, "none", "Nothing to read yet", "done",
                       "A first visit has no earlier records, so there is nothing to ask about.")
            self.store.save_history(pid, patient["version"],
                                    [{"events": [], "memories": [], "error": ""}])
            return
        count = self.memory.questions_per_read
        if self.store.questions_used() + count > self.max_questions:
            raise LimitReached
        live = self.memory.mode == "live"
        new = [record for record in records if not record["synced"]]
        try:
            source = "retain" if live else "sample"
            self._step(pid, "save", "Saving records to Hindsight" if live
                       else "Using the sample records", source=source)
            await self.memory.sync(patient, new)
            if live:
                self.store.mark_synced(record["id"] for record in new)
            self._step(pid, "save", "Saved records to Hindsight" if live
                       else "Used the sample records", "done",
                       (f"{len(new)} new of {len(records)} records. Each keeps its own id, "
                        "so nothing is stored twice.") if live
                       else "Practice mode. Nothing is sent to Hindsight.", source=source)
            if not self.store.reserve_questions(count, self.max_questions):
                raise LimitReached
            source = "reflect" if live else "sample"
            self._step(pid, "ask", "Asking Hindsight twice: what harmed this patient?"
                       if live else "Reading the sample answers", source=source)
            answers = [asdict(answer) for answer in
                       await self.memory.read_history(patient, records)]
            found = [len(a["events"]) for a in answers if not a["error"]]
            failed = [a["error"] for a in answers if a["error"]]
            if failed and not found:
                self._step(pid, "ask", "Hindsight could not answer", "failed", failed[0],
                           source)
            else:
                def said(n):
                    return f"{n} past {'event' if n == 1 else 'events'}"
                detail = (" ".join(f"Answer {i} found {said(n)}." for i, n in enumerate(found, 1))
                          if len(found) > 1 else f"Found {said(found[0])}.")
                self._step(pid, "ask", "Hindsight answered" if live
                           else "Read the sample answers", "done",
                           detail + (f" One answer failed: {failed[0]}" if failed else ""),
                           source)
        except MemoryUnavailable as error:
            doing = next((s for s in self._traces[pid]["steps"] if s["state"] == "doing"), None)
            self._step(pid, doing["key"] if doing else "ask", "Hindsight could not be used",
                       "failed", str(error))
            answers = [{"events": [], "memories": [], "error": str(error)}]
        if all(answer["error"] for answer in answers):
            # A failed read must not erase warnings that were already found.
            old = self.store.history(pid)
            answers += [a for a in old["answers"] if not a["error"]] if old else []
        self.store.save_history(pid, patient["version"], answers)
        failed = next((a["error"] for a in answers if a["error"]), "")
        self.store.log(pid, "App",
                       f"Could not read all of the memory. {failed}" if failed
                       else "Read this patient's memory")
        if not failed:
            self._step(pid, "check", "Checking every event against the original record",
                       source="code")
            grounded = self._history(patient, records)
            events = {event_key(e): e for a in grounded["answers"] for e in a["events"]}
            traced = sum(1 for e in events.values() if e.get("record_id"))
            dated = sum(1 for e in events.values() if e.get("date_confirmed"))
            self._step(pid, "check", "Checked every event against the original record",
                       "done", "No past events to check." if not events else
                       f"{traced} of {len(events)} traced to a record, {dated} with the "
                       "date confirmed. Code decides what counts, not the model.",
                       "code")

    @staticmethod
    def _is_current(patient, history):
        return bool(history and history["version"] == patient["version"]
                    and not any(answer["error"] for answer in history["answers"]))

    def view(self, patient_id):
        """Everything the screen needs for one patient. Never costs credits."""
        patient = self.store.patient(patient_id)
        results = self._results(patient)
        records = self.store.records(patient_id)
        history = self._history(patient, records)
        decisions = self.store.decisions(patient_id)
        found = self._judge(patient, results, history, records, decisions)
        alerts = found["alerts"]

        errors = [a["error"] for a in history["answers"] if a["error"]] if history else []
        current = bool(history and history["version"] == patient["version"])
        if alerts:
            status = REVIEW
        elif not current:
            status = NOT_CHECKED
        elif errors:
            status = UNAVAILABLE
        else:
            status = CLEAR
        return {
            "patient": {key: patient[key] for key in
                        ("id", "name", "age", "sex", "summary", "exposures")},
            "status": status,
            "history_up_to_date": self._is_current(patient, history),
            "memory_error": errors[0] if errors else "",
            **found,
            "without_memory": self._without_memory(results),
            "results": results,
            "records": [{key: record[key] for key in ("id", "date", "kind", "text")}
                        for record in records],
            "decisions": decisions,
            "activity": self.store.activity(patient_id),
        }

    def learning(self, patient_id):
        """Replay how the advice on today's results grew, record by record. Free.

        Today's results stay the same at every step. Only what the agent may use
        grows: the events that Hindsight reported are hidden until the step of the
        hospital record they were traced to. Events a doctor has marked as wrong stay
        marked throughout.
        """
        patient = self.store.patient(patient_id)
        records = self.store.records(patient_id)
        history = self._history(patient, records)
        if not self._is_current(patient, history):
            raise NotReadYet
        results = self._results(patient)
        decisions = self.store.decisions(patient_id)
        lessons = [r for r in records if r["kind"] != "doctor's correction"]
        steps, before = [], set()
        for count in range(len(lessons) + 1):
            known = lessons[:count]
            # An event that no record supports has no date to appear on, so it waits
            # for the last step.
            ids = {record["id"] for record in known}
            if count == len(lessons):
                ids.add(None)
            answers = [{**answer,
                        "events": [e for e in answer["events"] if e["record_id"] in ids],
                        "memories": [m for m in answer["memories"]
                                     if m["record_id"] in ids]}
                       for answer in history["answers"]]
            found = self._judge(
                patient, results, {**history, "answers": answers}, records,
                [d for d in decisions if any(tells_of(r, d) for r in known)])
            events = {event_key(e): e["what_happened"] for e in found["past_events"]}
            steps.append({
                "record": {key: known[-1][key] for key in ("date", "kind", "text")}
                if known else None,
                "learned": [what for key, what in events.items() if key not in before],
                "status": REVIEW if found["alerts"] else CLEAR,
                **found,
            })
            before = set(events)
        return steps

    def _history(self, patient, records):
        """What memory reported, with every event traced to its original record."""
        if not records:  # a first visit: there is nothing to read, so nothing is missing
            return {"version": patient["version"],
                    "answers": [{"events": [], "memories": [], "error": ""}]}
        history = self.store.history(patient["id"])
        if history:
            history["answers"] = settle([
                {**answer, "events": [ground(event, records)
                                      for event in answer["events"]]}
                for answer in history["answers"]])
        return history

    def _judge(self, patient, results, history, records, decisions):
        """Compare today's results with what is known, and sort the alerts."""
        corrections = {(c["system"], c["event_date"]): c
                       for c in self.store.corrections(patient["id"])}
        alerts, cleared = [], []
        for alert in (self._range_alerts(results)
                      + self._memory_alerts(patient, results, history, records,
                                            corrections)):
            decision = self._covering(alert, decisions, results)
            if decision:
                cleared.append({**alert, "cleared_by": decision})
            else:
                alerts.append(alert)
        return {"alerts": alerts, "cleared": cleared,
                "past_events": self._past_events(history, corrections)}

    def _results(self, patient):
        rows = []
        for name, readings in self.store.results(patient["id"]).items():
            test = clinical.TESTS[name]
            low, high = test.range_for(patient["sex"])
            rows.append({
                "name": name, "system": test.system, "unit": test.unit,
                "low": low, "high": high, "readings": readings,
                "in_range": not clinical.is_out_of_range(
                    name, readings[-1]["value"], patient["sex"]),
                "near_limit": clinical.is_near_limit(
                    name, readings[-1]["value"], patient["sex"]),
                "drift": clinical.drift(name, readings, patient["sex"]),
            })
        order = list(clinical.TESTS)
        return sorted(rows, key=lambda row: order.index(row["name"]))

    @staticmethod
    def _range_alerts(results):
        """Out-of-range results are always shown, with or without memory."""
        alerts = []
        for system in clinical.SYSTEMS:
            rows = [r for r in results if r["system"] == system and not r["in_range"]]
            if rows:
                alerts.append({
                    "kind": "out_of_range", "system": system,
                    "tests": [row["name"] for row in rows],
                    "results_date": max(r["readings"][-1]["date"] for r in rows),
                    "message": "; ".join(
                        f"{r['name']} {r['readings'][-1]['value']:g} {r['unit']} "
                        f"(range {r['low']:g} to {r['high']:g})" for r in rows),
                    "past_event": None, "evidence": [], "trends": [],
                })
        return alerts

    @staticmethod
    def _memory_alerts(patient, results, history, records, corrections):
        """Results that look normal, but match how this patient was harmed before."""
        if not history:
            return []
        originals = {record["id"]: record for record in records}
        alerts = []
        for system in clinical.SYSTEMS:
            rows = [r for r in results if r["system"] == system and r["drift"]]
            if not rows:
                continue
            # Every answer is searched. Any one of them can raise the alert.
            for answer in history["answers"]:
                events = [event for event in clinical.matching_events(
                              system, answer, patient["exposures"])
                          if event_key(event) not in corrections]
                if not events:
                    continue
                event = max(events, key=when)
                tests = [name for name, test in clinical.TESTS.items()
                         if test.system == system]
                about_event = key_words([event["what_happened"], event["effect"]])
                words = about_event | key_words(event["present_again"] + tests)
                evidence, seen = [], set()
                for memory in answer["memories"]:
                    record = originals.get(memory["record_id"])
                    key = memory["record_id"] or memory["text"]
                    if key in seen or not words & key_words([memory["text"]]):
                        continue
                    seen.add(key)
                    evidence.append({"memory": memory["text"], "record": record})
                # The record the event was traced to is always shown, and comes first.
                source = originals.get(event["record_id"])
                if source:
                    evidence = [{"memory": event["what_happened"], "record": source}] + [
                        item for item in evidence if item["record"] is not source]
                evidence = [{**item, "record": item["record"] and {
                    "date": item["record"]["date"], "text": item["record"]["text"]}}
                    for item in evidence]
                alerts.append({
                    "kind": "memory", "system": system,
                    "tests": [row["name"] for row in rows],
                    "results_date": max(r["readings"][-1]["date"] for r in rows),
                    "message": "; ".join(
                        f"{r['name']} "
                        + " → ".join(f"{x['value']:g}" for x in r["drift"])
                        + f" {r['unit']}" for r in rows),
                    "past_event": event, "evidence": evidence,
                    "trends": [{
                        "test": r["name"], "unit": r["unit"],
                        "low": r["low"], "high": r["high"], "now": r["drift"],
                        "past": readings_around(r["readings"], event["date"],
                                                before=r["drift"][0]["date"]),
                    } for r in rows],
                })
                break
        return alerts

    @staticmethod
    def _covering(alert, decisions, results):
        """Find a doctor's decision that still covers this alert.

        A decision covers exactly what the doctor saw. It covers newer results only
        if the doctor set a limit, and only until a result crosses it.
        """
        latest = {row["name"]: row["readings"][-1]["value"] for row in results}
        for decision in decisions:  # newest first
            if decision["system"] != alert["system"]:
                continue
            if decision["limit_test"]:
                value = latest.get(decision["limit_test"])
                crossed = value is None or (
                    value < decision["limit_value"] if decision["limit_side"] == "below"
                    else value > decision["limit_value"])
                covers_newer = (not crossed and alert["kind"] == "memory"
                                and alert["tests"] == [decision["limit_test"]])
            else:
                crossed, covers_newer = False, False
            already_seen = signature(alert) in decision["seen"]
            # Only the newest decision counts. An older one must not hide an alert.
            return decision if not crossed and (already_seen or covers_newer) else None
        return None

    @staticmethod
    def _without_memory(results):
        """What an ordinary system would say about the same numbers."""
        bad = [row["name"] for row in results if not row["in_range"]]
        if not results:
            return "No results yet."
        if bad:
            return f"{len(bad)} of {len(results)} results out of range: {', '.join(bad)}."
        if len(results) == 1:
            return "The only result is in range."
        return f"All {len(results)} results are in range."

    @staticmethod
    def _past_events(history, corrections):
        """Past problems that memory reported, newest first, with any correction.

        Ordinary readings that memory also mentions are left out.
        """
        events = {}
        for answer in history["answers"] if history else []:
            for event in answer["events"]:
                if not event["harmed"]:
                    continue
                key = event_key(event)
                events.setdefault(key, {**event, "correction": corrections.get(key)})
        return sorted(events.values(), key=when, reverse=True)

    def handover(self, patient_id):
        """A short summary for the next doctor. Free, and built only from known facts."""
        view = self.view(patient_id)
        person, lines = view["patient"], []
        for alert in view["alerts"]:
            line = f"Please review {alert['system']}: {alert['message']}."
            if alert["past_event"]:
                event = alert["past_event"]
                line += (f" Before: {event['what_happened']} ({say_date(event['date'])}). Present "
                         f"again now: {', '.join(event['present_again'])}.")
            lines.append(line)
        for item in view["cleared"]:
            decision = item["cleared_by"]
            lines.append(f"{decision['doctor']} cleared {item['system']}: "
                         f"{decision['note']}")
        for event in view["past_events"]:
            if event["correction"]:
                lines.append(f"{event['correction']['doctor']} marked a past event as "
                             f"wrong: {event['what_happened']} ({say_date(event['date'])}). "
                             f"{event['correction']['note']}")
        lines.append({
            REVIEW: "", CLEAR: "Memory checked. Nothing else needs review.",
            NOT_CHECKED: "Memory has not been checked since the last change.",
            UNAVAILABLE: "Memory could not be checked. Please read the full file. "
                         + view["memory_error"],
        }[view["status"]])
        if view["status"] == REVIEW and not view["history_up_to_date"]:
            lines.append("Memory is not up to date, so there may be more to review.")
        return {"id": person["id"], "status": view["status"],
                "title": f"{person['name']}, {person['age']}, {person['sex']}",
                "summary": person["summary"],
                "without_memory": view["without_memory"],
                "points": [line for line in lines if line]}

    def ward_handover(self):
        """The whole ward for the next doctor, those who need review first. Free."""
        order = {REVIEW: 0, UNAVAILABLE: 1, NOT_CHECKED: 2, CLEAR: 3}
        notes = [self.handover(patient["id"]) for patient in self.store.patients()]
        notes.sort(key=lambda note: order[note["status"]])  # stable: ward order within a group
        counts = {status: sum(note["status"] == status for note in notes) for status in order}
        return {"counts": counts, "patients": notes}

    def usage(self):
        used = self.store.questions_used()
        return {"version": VERSION, "mode": self.memory.mode, "questions_used": used,
                "questions_allowed": self.max_questions,
                "estimated_cost_usd": round(used * PRICE_PER_QUESTION, 2),
                "cost_per_history_check_usd": round(
                    self.memory.questions_per_read * PRICE_PER_QUESTION, 2),
                "cost_per_question_usd": round(
                    self.memory.questions_per_ask * PRICE_PER_QUESTION, 2),
                "cost_per_order_check_usd": round(
                    self.memory.questions_per_order * PRICE_PER_QUESTION, 2)}
