"""Free tests. None of these contacts Hindsight."""
import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from patient_memory import clinical
from patient_memory.api import create_app
from patient_memory.grounding import dates_in, ground, settle
from patient_memory.memory import (Answer, HindsightMemory, MemoryUnavailable, PracticeMemory,
                           build_question, is_readable, try_twice)
from patient_memory.seed import PATIENTS, event
from patient_memory.store import Store

EVERYONE = [patient["id"] for patient in PATIENTS]
EXPOSURES = {patient["id"]: patient["exposures"] for patient in PATIENTS}
EXPECTED = {"venkat": ("kidneys and salts", "2026-03-14"),
            "suresh": ("blood and bleeding", "2025-08-18"),
            "anitha": ("blood and bleeding", "2024-05-18"),
            "imran": ("blood sugar", "2026-06-07")}


class FakeLive(PracticeMemory):
    """Acts like the paid memory, counts questions and can be made to fail."""
    mode, questions_per_read = "live", 2

    def __init__(self):
        self.asked, self.synced, self.fail, self.replies = 0, [], False, None

    async def sync(self, patient, records):
        if self.fail:
            raise MemoryUnavailable("Hindsight could not be reached.")
        self.synced += [record["id"] for record in records]

    async def read_history(self, patient, records):
        self.asked += 2
        good = (await super().read_history(patient, records))[0]
        return self.replies(good) if self.replies else [good, good]


def days(*values, start=1):
    """One reading a day in December 2026."""
    return [{"date": f"2026-12-{start + i:02}", "value": value}
            for i, value in enumerate(values)]


def make(tmp_path, memory=None, limit=100):
    store = Store(tmp_path / "test.db")
    return TestClient(create_app(store, memory or PracticeMemory(), limit))


@pytest.fixture
def app(tmp_path):
    return make(tmp_path)


def check(app, patient_id):
    reply = app.post(f"/api/patients/{patient_id}/check")
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_each_patient_gets_the_right_answer(app):
    for patient_id in EVERYONE:
        view = check(app, patient_id)
        found = [(a["system"], a["past_event"]["date"]) for a in view["alerts"]
                 if a["kind"] == "memory"]
        assert found == ([EXPECTED[patient_id]] if patient_id in EXPECTED else [])
        if patient_id == "lakshmi":  # a first visit, with ordinary alerts only
            assert {a["kind"] for a in view["alerts"]} == {"out_of_range"}
            continue
        assert view["without_memory"] == "All 17 results are in range."
        assert view["status"] == ("review" if patient_id in EXPECTED else "clear")
        assert all(alert["evidence"] for alert in view["alerts"])


def test_same_creatinine_and_dye_but_only_venkat_is_warned(app):
    """The matched pair: the past is the only thing that can explain the difference."""
    venkat, prakash = check(app, "venkat"), check(app, "prakash")
    this_stay = [[x["value"] for r in view["results"] if r["name"] == "creatinine"
                  for x in r["readings"] if x["date"] >= "2026-12-01"]
                 for view in (venkat, prakash)]
    assert this_stay[0] == this_stay[1] == [0.9, 1.0, 1.1]
    assert all("contrast dye" in view["patient"]["exposures"] for view in (venkat, prakash))
    assert (venkat["status"], prakash["status"]) == ("review", "clear")


def test_no_two_patients_have_the_same_chart():
    charts = [tuple(map(tuple, patient["today"].values())) for patient in PATIENTS]
    for i, one in enumerate(charts):
        for other in charts[i + 1:]:
            assert sum(a == b for a, b in zip(one, other, strict=True)) <= 1


class RealAnswers(PracticeMemory):
    """Replays what Hindsight said about the six patients on 16 December 2026."""

    def __init__(self):
        path = Path(__file__).with_name("real_answers_six.jsonl")
        self.said = {line["patient"]: line["answers"] for line in
                     map(json.loads, path.read_text("utf-8").splitlines())}

    async def read_history(self, patient, records):
        return [Answer(events=answer["events"],
                       memories=[{"text": records[i]["text"], "record_id": records[i]["id"]}
                                 for i in answer["records"]])
                for answer in self.said[patient["id"]]]


def test_real_hindsight_answers_are_right_for_the_six_patients(tmp_path):
    app = make(tmp_path, RealAnswers())
    names = {"venkat": "acute kidney injury", "suresh": "bleeding stomach ulcer",
             "anitha": "heparin-induced thrombocytopenia", "imran": "severe hypoglycemia"}
    for patient_id in EVERYONE:
        view = check(app, patient_id)
        found = [(a["system"], a["past_event"]["date"], a["past_event"]["what_happened"])
                 for a in view["alerts"] if a["kind"] == "memory"]
        assert found == ([(*EXPECTED[patient_id], names[patient_id])]
                         if patient_id in EXPECTED else [])
        events = [(e["date"], e["body_system"]) for e in view["past_events"]]
        assert len(events) == len(set(events))
    # Two entries about one illness become one, with the name of the illness.
    past = {e["date"]: e["what_happened"] for e in check(app, "venkat")["past_events"]}
    assert len(past) == 3 and past["2021-09-04"] == "dengue fever"


def test_event_named_only_by_its_reading_is_still_matched(tmp_path):
    memory = FakeLive()
    memory.replies = lambda good: [Answer(events=[
        event("other", "haemoglobin level 8.9 g/dL", "2025-08-18", "none", ["aspirin"]),
        event("other", "bleeding stomach ulcer", "2025-08-18", "none", ["aspirin"])])] * 2
    alert = check(make(tmp_path, memory), "suresh")["alerts"][0]
    assert alert["system"] == "blood and bleeding"
    assert alert["past_event"]["what_happened"] == "bleeding stomach ulcer"


# The first five patients, on which Hindsight was tested. They shared one chart on
# purpose, so that only memory could explain a different answer.
FIRST_CHART = {
    "creatinine": [0.9, 1.0, 1.1], "urea": [26, 30, 34],
    "urine output": [1900, 1650, 1400], "sodium": [139, 138, 138],
    "potassium": [4.1, 4.2, 4.4], "magnesium": [2.0, 2.0, 1.9],
    "haemoglobin": [14.6, 14.1, 13.6], "platelets": [248, 241, 236],
    "bedtime glucose": [168, 142, 118], "white cells": [7.8, 8.4, 8.1],
    "CRP": [3, 4, 4], "temperature": [36.8, 36.9, 36.9],
    "systolic blood pressure": [128, 124, 122], "pulse": [72, 76, 80],
    "oxygen saturation": [98, 97, 97], "ALT": [28, 30, 29], "albumin": [4.1, 4.0, 4.0]}
FIRST_EXPOSURES = ["contrast dye", "coronary stent", "aspirin", "clopidogrel",
                   "atorvastatin", "insulin glargine 18 units"]
FIRST_EXPECTED = {"venkat": ("kidneys and salts", "2026-03-14"),
                  "suresh": ("blood and bleeding", "2026-03-15"),
                  "imran": ("blood sugar", "2026-03-13")}


def test_real_hindsight_answers_still_score_21_of_21():
    """Replays the answers Hindsight gave on 16 December 2026."""
    path = Path(__file__).with_name("real_answers.jsonl")
    lines = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    assert len(lines) == 21
    learning = 0
    for line in lines:
        assert is_readable(line["history"])
        name = line["bank"].split("-")[2]
        if name == "learning":  # 3 before the doctor's note, then 3 after it
            learning += 1
            if learning > 3:
                assert "blood and bleeding" in line["history"]["cleared_systems"]
                continue
            name = "suresh"
        found = [(system, event["date"]) for system in clinical.SYSTEMS
                 if any(clinical.TESTS[test].system == system
                        and clinical.drift(test, days(*values), "male")
                        for test, values in FIRST_CHART.items())
                 for event in clinical.matching_events(system, line["history"],
                                                       FIRST_EXPOSURES)[:1]]
        assert found == ([FIRST_EXPECTED[name]] if name in FIRST_EXPECTED else []), line["text"]


def test_not_checked_is_never_shown_as_clear(app):
    cards = {card["id"]: card["status"] for card in app.get("/api/patients").json()}
    assert cards.pop("lakshmi") == "review"  # out of range needs no memory
    assert set(cards.values()) == {"not_checked"}


def test_history_is_paid_for_once(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    check(app, "venkat")
    check(app, "venkat")
    app.get("/api/patients")
    app.get("/api/patients/venkat/handover")
    reply = app.post("/api/patients/venkat/results", json={
        "date": "2026-12-16", "values": {"creatinine": 1.2}})
    assert reply.json()["alerts"][0]["message"].startswith("creatinine 0.9 → 1 → 1.1 → 1.2")
    check(app, "venkat")
    assert memory.asked == 2
    assert app.get("/api/status").json()["estimated_cost_usd"] == 0.1

    app.post("/api/patients/venkat/records", json={"date": "2026-12-16", "text": "New."})
    assert app.get("/api/patients/venkat").json()["history_up_to_date"] is False
    check(app, "venkat")
    assert memory.asked == 4
    assert len(memory.synced) == len(set(memory.synced)) == 7  # nothing stored twice


def test_credit_limit_stops_questions(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory, limit=2)
    check(app, "venkat")
    reply = app.post("/api/patients/suresh/check")
    assert reply.status_code == 429 and "MAX_QUESTIONS" in reply.json()["detail"]
    assert memory.asked == 2


def test_memory_failure_is_reported_and_keeps_old_alerts(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    check(app, "venkat")
    memory.fail = True
    assert check(app, "prakash")["status"] == "memory_unavailable"
    assert "could not be checked" in str(app.get("/api/patients/prakash/handover").json())

    app.post("/api/patients/venkat/records", json={"date": "2026-12-16", "text": "New."})
    view = check(app, "venkat")
    assert view["status"] == "review" and view["memory_error"]

    memory.fail = False  # it recovers by itself at the next check
    assert check(app, "prakash")["status"] == "clear"


def test_one_good_answer_is_enough_to_warn_but_not_to_clear(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    memory.replies = lambda good: [Answer(), good]
    assert check(app, "suresh")["status"] == "review"
    memory.replies = lambda good: [good, Answer(error="unreadable")]
    assert check(app, "prakash")["status"] == "memory_unavailable"


def clear_suresh(app, limit=None):
    return app.post("/api/patients/suresh/decisions", json={
        "system": "blood and bleeding", "doctor": "Dr Rao",
        "note": "Ulcer healed on endoscopy. Fall explained by IV fluids.",
        "limit": limit})


def add_haemoglobin(app, day, value):
    return app.post("/api/patients/suresh/results", json={
        "date": f"2026-12-{day}", "values": {"haemoglobin": value},
        "replace": True}).json()


def test_doctor_clears_only_what_was_seen(app):
    check(app, "suresh")
    assert clear_suresh(app).status_code == 201
    view = check(app, "suresh")
    assert view["status"] == "clear"
    assert view["cleared"][0]["cleared_by"]["doctor"] == "Dr Rao"
    assert any("Dr Rao" in record["text"] for record in view["records"])
    assert add_haemoglobin(app, 16, 13.2)["status"] == "review"


def test_doctor_limit_holds_until_crossed(app):
    check(app, "suresh")
    clear_suresh(app, {"test": "haemoglobin", "side": "below", "value": 13.1})
    check(app, "suresh")
    assert add_haemoglobin(app, 16, 13.2)["alerts"] == []
    assert len(add_haemoglobin(app, 16, 13.05)["alerts"]) == 1


def test_corrected_number_on_the_same_day_is_not_hidden(app):
    check(app, "suresh")
    clear_suresh(app)
    kinds = [a["kind"] for a in add_haemoglobin(app, 15, 9.1)["alerts"]]
    assert "out_of_range" in kinds


def test_out_of_range_needs_no_memory(app):
    view = app.post("/api/patients/lakshmi/results", json={
        "date": "2026-12-16", "values": {"potassium": 6.4}}).json()
    assert {"system": "kidneys and salts", "tests": ["potassium"]}.items() <= view["alerts"][0].items()


@pytest.mark.parametrize("values", [{"potassium": 44}, {"sugar": 100}, {}])
def test_bad_results_are_refused(app, values):
    reply = app.post("/api/patients/lakshmi/results",
                     json={"date": "2026-12-15", "values": values})
    assert reply.status_code == 422


def test_other_bad_requests(app):
    assert app.get("/api/patients/nobody").status_code == 404
    assert clear_suresh(app).status_code == 409  # no alert is open yet
    assert app.post("/api/patients/lakshmi/results", json={
        "date": "2099-01-01", "values": {"potassium": 4}}).status_code == 422
    check(app, "suresh")
    assert clear_suresh(app, {"test": "potassium", "side": "below",
                              "value": 3}).status_code == 422


def test_new_patient_has_her_own_memory_and_ranges(app):
    view = app.post("/api/patients", json={
        "name": "Meena", "age": 60, "sex": "female", "summary": "Chest pain.",
        "exposures": ["aspirin"]}).json()
    patient_id = view["patient"]["id"]
    view = app.post(f"/api/patients/{patient_id}/results", json={
        "date": "2026-12-15", "values": {"haemoglobin": 12.4}}).json()
    assert view["without_memory"] == "The only result is in range."
    assert view["status"] == "clear" and view["history_up_to_date"]  # nothing to read yet
    view = app.post(f"/api/patients/{patient_id}/records", json={
        "date": "2026-12-15", "text": "Fainted in 2020."}).json()
    assert view["status"] == "not_checked"


@pytest.mark.parametrize("name, values, found", [
    ("haemoglobin", [14.6, 14.1, 13.6], 3),
    ("creatinine", [0.9, 1.0, 1.0, 1.1], 4),         # a flat day in the middle
    ("creatinine", [0.9, 1.0, 0.98, 1.1], 4),        # a tiny step back
    ("creatinine", [1.2, 0.9, 1.0, 1.1], 3),         # only the rise after the fall
    ("creatinine", [0.9, 1.0, 1.1, 1.05, 1.3], 5),   # one better day in a long climb
    ("creatinine", [0.9, 1.2, 0.95, 1.2], 0),        # up and down, not a drift
    ("creatinine", [0.9, 1.1, 1.3, 1.25], 0),        # already coming down
    ("haemoglobin", [13.6, 14.1, 14.6], 0),          # rising, which is not harmful
    ("creatinine", [0.9, 1.0, 1.1, 0.9], 0),         # already recovered
    ("haemoglobin", [14.6, 13.6], 0),                # too few readings
    ("sodium", [139, 138, 138], 0),                  # too small
    ("creatinine", [], 0),
])
def test_drift_rule(name, values, found):
    assert len(clinical.drift(name, days(*values), "male")) == found


@pytest.mark.parametrize("name, value, near", [
    ("haemoglobin", 13.6, True), ("haemoglobin", 16.9, False),  # only low means harm
    ("creatinine", 1.1, False), ("creatinine", 1.2, True),
    ("bedtime glucose", 118, True), ("bedtime glucose", 170, True),
    ("haemoglobin", 12.4, False),  # out of range is red, not orange
    ("oxygen saturation", 100, False),
])
def test_near_limit_rule(name, value, near):
    assert clinical.is_near_limit(name, value, "male") is near


def test_old_readings_do_not_make_a_drift():
    old = [{"date": "2026-03-01", "value": 0.8}, {"date": "2026-07-01", "value": 0.9}]
    assert clinical.drift("creatinine", old + days(1.1), "male") == []


def test_alert_shows_how_it_went_last_time(app):
    expected = {"venkat": ("creatinine", 2.3), "suresh": ("haemoglobin", 8.9),
                "anitha": ("platelets", 48), "imran": ("bedtime glucose", 48)}
    for patient_id, (test, worst) in expected.items():
        trend = next(t for t in check(app, patient_id)["alerts"][0]["trends"]
                     if t["test"] == test)
        assert len(trend["now"]) == 3
        assert len(trend["past"]) == 4 and trend["past"][-1]["value"] == worst


def test_first_proof_describes_the_event_itself(app):
    for patient_id, detail in {"venkat": "2.3 mg/dL", "suresh": "black stools",
                               "anitha": "fell to 48", "imran": "48 mg/dL"}.items():
        evidence = check(app, patient_id)["alerts"][0]["evidence"]
        assert detail in evidence[0]["record"]["text"]


def test_doctor_can_correct_the_history_and_undo_it(app):
    check(app, "suresh")
    body = {"body_system": "blood and bleeding", "date": "2025-08-18",
            "doctor": "Dr Rao", "note": "This belongs to another patient."}
    assert app.post("/api/patients/suresh/corrections",
                    json={**body, "date": "2020-01-01"}).status_code == 404
    view = app.post("/api/patients/suresh/corrections", json=body).json()
    assert view["alerts"] == []
    assert app.post("/api/patients/suresh/corrections", json=body).status_code == 409
    view = check(app, "suresh")  # still corrected after memory is read again
    assert view["status"] == "clear"
    assert "marked a past event as wrong" in str(
        app.get("/api/patients/suresh/handover").json())
    event = next(e for e in view["past_events"] if e["correction"])
    assert any("another patient" in record["text"] for record in view["records"])

    link = f"/api/patients/suresh/corrections/{event['correction']['id']}"
    assert app.delete(link).json()["alerts"][0]["system"] == "blood and bleeding"
    assert app.delete(link).status_code == 404


def test_question_hides_todays_results():
    question = build_question({"sex": "male", "exposures": EXPOSURES["venkat"]})
    assert "contrast dye" in question and "14.9" not in question


def test_live_memory_uses_hindsight_correctly(tmp_path, monkeypatch):
    calls = []

    class Client:
        def __init__(self, **_):
            pass

        def __getattr__(self, name):
            async def call(**values):
                calls.append((name, values))
                if name == "areflect":
                    return SimpleNamespace(
                        structured_output={"events": [{
                            "body_system": "Kidneys and salts",
                            "what_happened": "acute kidney injury",
                            "date": "2026-03-14", "effect": "none", "harmed": True,
                            "linked_to": ["contrast dye"]}]},
                        structured_output_error=None,
                        based_on=SimpleNamespace(memories=[SimpleNamespace(
                            text="Kidney injury after contrast dye",
                            document_id=record_id())]))
            return call

    def record_id():
        items = next(v for n, v in calls if n == "aretain_batch")["items"]
        return next(i["document_id"] for i in items if "2.3 mg/dL" in i["content"])

    monkeypatch.setattr("hindsight_client.Hindsight", Client)
    app = make(tmp_path, HindsightMemory("http://test", "key"))
    view = check(app, "venkat")
    assert [name for name, _ in calls] == [
        "acreate_bank", "aupdate_bank_config", "alist_directives", "acreate_directive",
        "acreate_directive", "acreate_directive", "aretain_batch", "areflect", "areflect"]
    assert calls[1][1]["default_timezone"] == "Asia/Kolkata"
    # The standing safety rules go onto the bank, once, with a priority.
    assert {v["name"] for n, v in calls if n == "acreate_directive"} == {
        "only-the-records", "no-diagnosis", "never-clearance"}
    evidence = view["alerts"][0]["evidence"]
    assert len(evidence) == 1 and "2.3 mg/dL" in evidence[0]["record"]["text"]
    # The screen can say which step was Hindsight and which was our own code.
    steps = app.get("/api/patients/venkat/trace").json()["steps"]
    assert [(s["key"], s["source"]) for s in steps] == [
        ("save", "retain"), ("ask", "reflect"), ("check", "code")]
    assert steps[1]["detail"] == "Answer 1 found 1 past event. Answer 2 found 1 past event."
    assert steps[0]["detail"].startswith("6 new of 6 records")


@pytest.mark.parametrize("output", [
    None, {}, {"events": None}, {"events": [{"harmed": "yes"}]},
    {"events": [{"body_system": "brain", "what_happened": "x", "date": "", "effect": "",
                 "harmed": True, "linked_to": []}]}])
def test_unreadable_answers_are_rejected(output):
    assert not is_readable(output)


# ------------------------------------------------- tracing memories to the records
STONE = {"id": "r1", "date": "2020-12-02", "kind": "hospital record",
         "text": "Imran had a kidney stone that passed without surgery."}
ULCER = {"id": "r2", "date": "2026-03-31", "kind": "hospital record",
         "text": "On 15 March 2026 he passed black stools. Endoscopy showed a bleeding "
                 "stomach ulcer. He was seen again from 20 to 22 March 2026."}


def test_wrong_date_is_fixed_from_the_record():
    """Hindsight really gave 12 December for this event on 16 December 2026."""
    found = ground(event("kidneys and salts", "kidney stone", "2020-12-12",
                         "passed without surgery"), [ULCER, STONE])
    assert (found["date"], found["record_id"], found["date_confirmed"]) == (
        "2020-12-02", "r1", True)


def test_date_is_marked_but_not_guessed_when_the_record_has_several():
    assert dates_in(ULCER) == {"2026-03-31", "2026-03-15", "2026-03-20", "2026-03-22"}
    ulcer = event("blood and bleeding", "bleeding stomach ulcer", "2026-03-15", "black stools")
    assert ground(ulcer, [STONE, ULCER])["date_confirmed"] is True
    found = ground({**ulcer, "date": "2026-03-05"}, [STONE, ULCER])
    assert (found["date"], found["date_confirmed"]) == ("2026-03-05", False)


def test_invented_event_is_marked_as_untraceable():
    found = ground(event("heart and breathing", "stroke", "2024-01-01", "paralysis"),
                   [STONE, ULCER])
    assert found["record_id"] is None and found["date_confirmed"] is False


def test_untraceable_event_still_warns_but_says_so(tmp_path):
    memory = FakeLive()
    made_up = event("blood and bleeding", "ruptured spleen", "2026-01-01",
                    "splenectomy", ["aspirin"])
    memory.replies = lambda good: [Answer(events=[made_up]), Answer()]
    alert = check(make(tmp_path, memory), "suresh")["alerts"][0]
    assert alert["past_event"]["record_id"] is None and alert["evidence"] == []


def test_event_filed_under_the_wrong_system_is_still_found(tmp_path):
    memory = FakeLive()
    ulcer = event("other", "bleeding stomach ulcer", "2026-03-15",
                  "haemoglobin 8.9 g/dL", ["aspirin"])
    memory.replies = lambda good: [Answer(events=[ulcer]), Answer(events=[ulcer])]
    alerts = check(make(tmp_path, memory), "suresh")["alerts"]
    assert [a["system"] for a in alerts] == ["blood and bleeding"]


def test_only_real_problems_are_listed_and_only_once(tmp_path):
    memory = FakeLive()
    reading = event("blood sugar", "bedtime glucose 120", "2026-03-12", "none", harmed=False)
    first = event("other", "typhoid", "2021-06-19", "antibiotics")
    memory.replies = lambda good: [Answer(events=[reading, first]), Answer(events=[
        reading, {**first, "what_happened": "Typhoid"}])]
    events = check(make(tmp_path, memory), "prakash")["past_events"]
    assert [e["what_happened"] for e in events] == ["typhoid"]


# ------------------------------------------------------------- safe data entry
def test_saved_number_is_not_replaced_by_accident(app):
    link = "/api/patients/suresh/results"
    body = {"date": "2026-12-15", "values": {"haemoglobin": 12.0}, "entered_by": "Nurse Devi"}
    reply = app.post(link, json=body)
    assert reply.status_code == 409 and "haemoglobin 13.6" in reply.json()["detail"]
    view = app.post(link, json={**body, "replace": True}).json()
    assert view["activity"][0]["who"] == "Nurse Devi"
    assert "12 (was 13.6)" in view["activity"][0]["what"]


def test_same_number_again_is_fine(app):
    assert app.post("/api/patients/suresh/results", json={
        "date": "2026-12-15", "values": {"haemoglobin": 13.6}}).status_code == 201


def test_every_change_is_logged(app):
    check(app, "suresh")
    clear_suresh(app)
    app.post("/api/patients/suresh/records", json={"date": "2026-12-15", "text": "Seen."})
    link = "/api/patients/suresh/exposures"
    view = app.put(link, json={"exposures": [*EXPOSURES["suresh"][:-1], "heparin"]}).json()
    log = [item["what"] for item in view["activity"]]
    assert len(log) == 4 and "Added: heparin." in log[0] and "amlodipine" in log[0]


def test_saving_the_same_treatment_does_not_cost_a_new_read(app):
    check(app, "suresh")
    view = app.put("/api/patients/suresh/exposures", json={"exposures": EXPOSURES["suresh"]}).json()
    assert view["history_up_to_date"] is True


def test_not_a_number_is_refused_cleanly(app):
    reply = app.post("/api/patients/lakshmi/results", headers={"Content-Type": "application/json"},
                     content='{"date": "2026-12-15", "values": {"potassium": NaN}}')
    assert reply.status_code == 422 and reply.json()["detail"]


# ------------------------------------------------------------------- protection
def test_other_websites_cannot_change_data_or_spend_credits(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    link = "/api/patients/suresh/check"
    assert app.post(link, headers={"Origin": "https://example.com"}).status_code == 403
    assert app.get("/api/patients", headers={"Host": "example.com"}).status_code == 400
    assert memory.asked == 0
    assert app.post(link, headers={"Origin": "http://testserver"}).status_code == 200


def test_browser_always_checks_for_a_new_version(app):
    assert app.get("/api/patients").headers["cache-control"] == "no-store"
    assert app.get("/").headers["cache-control"] == "no-cache"
    assert app.get("/api/status").json()["version"] == 11


def test_backup_is_complete_and_old_ones_are_removed(tmp_path):
    app = make(tmp_path)
    folder = tmp_path / "backups"
    assert len(Store(next(folder.glob("*.db"))).patients()) == 6
    for day in range(10, 20):
        (folder / f"test-2026-01-{day}.db").touch()
    Store(tmp_path / "test.db").backup()
    kept = sorted(folder.glob("test-*.db"))
    assert len(kept) == 7  # the last seven, whatever today's date is
    assert any(path.name == f"test-{date.today().isoformat()}.db" for path in kept)
    assert app.get("/api/patients").status_code == 200


def test_short_outage_is_retried_once_but_a_bad_key_is_not():
    class Problem(Exception):
        def __init__(self, status):
            self.status = status

    def run(*statuses):
        calls = iter(statuses)

        async def call():
            status = next(calls)
            if status:
                raise Problem(status)
            return "ok"
        return asyncio.run(try_twice(call, wait=0))

    assert run(503, None) == "ok"
    for statuses in ((401, None), (503, 503)):
        with pytest.raises(Problem):
            run(*statuses)


def learning(app, patient_id):
    reply = app.get(f"/api/patients/{patient_id}/learning")
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_learning_starts_blank_and_ends_at_the_real_answer(app):
    for patient_id in EVERYONE:
        view = check(app, patient_id)
        steps = learning(app, patient_id)
        assert len(steps) == len(view["records"]) + 1
        assert steps[0]["record"] is None
        assert steps[0]["past_events"] == steps[0]["learned"] == []
        assert all(a["kind"] == "out_of_range" for a in steps[0]["alerts"])
        for key in ("status", "alerts", "cleared", "past_events"):
            assert steps[-1][key] == view[key]
        # The warning appears only with the record that taught it.
        if patient_id in EXPECTED:
            assert [bool(s["alerts"]) for s in steps] == [False] * (len(steps) - 1) + [True]


def test_learning_never_shows_an_event_before_its_record(app):
    check(app, "imran")
    for step in learning(app, "imran")[1:]:
        assert all(e["date"] <= step["record"]["date"] for e in step["past_events"])


def test_learning_includes_what_the_doctor_taught(app):
    check(app, "suresh")
    assert clear_suresh(app).status_code == 201
    reply = app.get("/api/patients/suresh/learning")
    assert reply.status_code == 409 and "Read" in reply.json()["detail"]
    check(app, "suresh")
    *_, before, last = learning(app, "suresh")
    assert before["status"] == "review" and not before["cleared"]
    assert last["record"]["kind"] == "doctor's decision"
    assert last["status"] == "clear" and last["cleared"]


def test_learning_is_free(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    check(app, "venkat")
    asked = memory.asked
    learning(app, "venkat")
    assert memory.asked == asked


def test_untraceable_event_waits_for_the_last_step(tmp_path):
    memory = FakeLive()
    made_up = event("kidneys and salts", "xylophone zebra", "2020-01-01",
                    "quokka", ["contrast dye"])
    memory.replies = lambda good: [Answer(events=[made_up])] * 2
    app = make(tmp_path, memory)
    check(app, "venkat")
    steps = learning(app, "venkat")
    assert [bool(s["past_events"]) for s in steps] == [False] * (len(steps) - 1) + [True]


# ----------------------------------------------- found by two review agents in Band
def test_short_causes_are_matched_as_whole_words():
    assert clinical.present_now(["ACE"], ["ACE inhibitor"]) == ["ACE inhibitor"]
    assert clinical.present_now(["dye"], ["contrast dye"]) == ["contrast dye"]
    assert clinical.present_now(["ACE"], ["paracetamol", "acetazolamide"]) == []
    assert clinical.present_now(["none", "n/a", ""], ["aspirin", "none"]) == []


def test_doctors_decision_is_never_the_source_of_an_event():
    decision = {"id": "d1", "date": "2026-12-15", "kind": "doctor's decision",
                "text": "Dr Rao cleared them: bleeding stomach ulcer healed, no black "
                        "stools, endoscopy normal, no transfusion needed."}
    ulcer = event("blood and bleeding", "bleeding stomach ulcer", "March 2026",
                  "black stools, endoscopy, transfusion")
    found = ground(ulcer, [ULCER, decision])
    assert (found["record_id"], found["date"]) == ("r2", "March 2026")
    assert ground(ulcer, [decision])["record_id"] is None


def test_vague_date_does_not_hide_the_newest_event(tmp_path):
    memory = FakeLive()
    old = event("blood and bleeding", "xylophone bleed", "March 2024", "quokka", ["aspirin"])
    memory.replies = lambda good: [Answer(events=[*good.events, old])] * 2
    view = check(make(tmp_path, memory), "suresh")
    assert view["alerts"][0]["past_event"]["date"] == "2025-08-18"
    assert view["past_events"][-1]["date"] == "March 2024"


def test_two_problems_on_one_day_keep_their_own_names():
    def found(system, what):
        return {**event(system, what, "2025-01-01", "none"), "record_id": "r"}
    events = settle([{"events": [found("kidneys and salts", "creatinine 2.3 mg/dL"),
                                 found("blood and bleeding", "bleeding ulcer"),
                                 found("other", "black stools")]}])[0]["events"]
    assert [(e["body_system"], e["what_happened"]) for e in events] == [
        ("kidneys and salts", "creatinine 2.3 mg/dL"),
        ("blood and bleeding", "bleeding ulcer"), ("other", "black stools")]


def test_the_latest_read_is_shown_step_by_step(app):
    empty = app.get("/api/patients/venkat/trace").json()
    assert empty == {"running": False, "seconds": 0, "steps": []}
    check(app, "venkat")
    trace = app.get("/api/patients/venkat/trace").json()
    assert [step["key"] for step in trace["steps"]] == ["save", "ask", "check"]
    assert {step["state"] for step in trace["steps"]} == {"done"}
    # Practice mode says so. Live mode names the Hindsight calls (see test_live_read below).
    assert [step["source"] for step in trace["steps"]] == ["sample", "sample", "code"]
    assert trace["running"] is False
    assert "traced to a record" in trace["steps"][-1]["detail"]
    # Opening a patient again must not start a new read.
    check(app, "venkat")
    assert app.get("/api/patients/venkat/trace").json()["steps"] == trace["steps"]


def test_a_first_visit_says_there_is_nothing_to_read(app):
    check(app, "lakshmi")
    steps = app.get("/api/patients/lakshmi/trace").json()["steps"]
    assert [step["key"] for step in steps] == ["none"]


def test_a_failed_read_shows_which_step_failed(tmp_path):
    class Down(PracticeMemory):
        async def sync(self, patient, records):
            raise MemoryUnavailable("Hindsight could not be reached.")
    app = make(tmp_path, memory=Down())
    check(app, "venkat")
    steps = {s["key"]: s for s in app.get("/api/patients/venkat/trace").json()["steps"]}
    assert steps["save"]["state"] == "failed"
    assert "could not be reached" in steps["save"]["detail"]
    assert set(steps) == {"save"}  # nothing after the failure pretends to have run


# ------------------------------------------------------------ ask the memory
def test_a_question_is_answered_with_the_records_behind_it(app):
    reply = app.post("/api/patients/venkat/ask", json={"question": "Any kidney injury after contrast dye?"})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["sources"] and any("contrast" in s["text"] for s in body["sources"])
    assert [s["date"] for s in body["sources"]] == sorted(
        (s["date"] for s in body["sources"]), reverse=True)
    assert app.get("/api/status").json()["questions_used"] == 0  # practice mode is free


def test_a_question_nobody_can_answer_says_so(app):
    body = app.post("/api/patients/venkat/ask", json={"question": "Zzzxqw plugh?"}).json()
    assert body["answer"] == "The records do not say." and body["sources"] == []


def test_a_bad_question_is_refused(app):
    assert app.post("/api/patients/venkat/ask", json={"question": "?"}).status_code == 422
    assert app.post("/api/patients/nobody/ask", json={"question": "Anything?"}).status_code == 404


def test_live_question_costs_one_and_only_real_records_are_shown(tmp_path, monkeypatch):
    class Client:
        def __init__(self, **_):
            pass

        def __getattr__(self, name):
            async def call(**values):
                if name == "areflect":
                    assert "do not say" in values["query"] and values["include_facts"]
                    return SimpleNamespace(text=" Acute kidney injury on 14 March 2026. ",
                                           based_on=SimpleNamespace(memories=[
                                               SimpleNamespace(text="x", document_id="made-up")]))
            return call

    monkeypatch.setattr("hindsight_client.Hindsight", Client)
    app = make(tmp_path, HindsightMemory("http://test", "key"))
    body = app.post("/api/patients/venkat/ask", json={"question": "Kidney problems?"}).json()
    assert body["answer"] == "Acute kidney injury on 14 March 2026."
    assert body["sources"] == [] and body["unsupported"] == 1  # nothing invented is shown as a record
    assert app.get("/api/status").json()["questions_used"] == 1


def test_a_question_stops_at_the_credit_limit(tmp_path, monkeypatch):
    class Client:
        def __init__(self, **_):
            pass

        def __getattr__(self, name):
            async def call(**values):
                return SimpleNamespace(text="x", based_on=None)
            return call

    monkeypatch.setattr("hindsight_client.Hindsight", Client)
    app = make(tmp_path, HindsightMemory("http://test", "key"), limit=1)
    assert app.post("/api/patients/venkat/ask", json={"question": "First?"}).status_code == 200
    assert app.post("/api/patients/venkat/ask", json={"question": "Second?"}).status_code == 429


# ------------------------------------------------------------ check a new order
def order(app, patient_id, medicine):
    return app.post(f"/api/patients/{patient_id}/order", json={"medicine": medicine})


def test_a_related_medicine_is_flagged_with_its_record(app):
    body = order(app, "suresh", "Ibuprofen").json()
    assert body["verdict"] == "review" and body["already_taking"] is False
    [reaction] = body["reactions"]
    assert reaction["date"] == "2025-08-18" and reaction["same_medicine"] is False
    assert reaction["record_id"] and "related medicine" in body["summary"]
    assert any("bleeding stomach ulcer" in source["text"] for source in body["sources"])


def test_the_same_medicine_is_flagged_and_noticed_as_already_taken(app):
    body = order(app, "suresh", "diclofenac").json()
    assert body["verdict"] == "review" and body["already_taking"] is True
    assert body["reactions"][0]["same_medicine"] is True
    assert body["summary"] == "This patient reacted to diclofenac before."


def test_no_reaction_is_never_called_safe(app):
    body = order(app, "venkat", "metformin").json()
    assert body["verdict"] == "none_recorded" and body["reactions"] == []
    assert "not clearance" in body["summary"] and "safe" not in body["summary"].lower()


def test_the_matched_pair_differs_on_contrast_dye(app):
    assert order(app, "venkat", "contrast dye").json()["verdict"] == "review"
    assert order(app, "prakash", "contrast dye").json()["verdict"] == "none_recorded"


def test_a_first_visit_has_nothing_to_check_against(app):
    assert order(app, "lakshmi", "penicillin").json()["verdict"] == "no_records"


def test_a_bad_order_is_refused(app):
    for bad in ("", "x", "<script>alert(1)</script>", "1234", "a" * 61):
        assert order(app, "venkat", bad).status_code == 422, bad
    assert order(app, "nobody", "aspirin").status_code == 404


def live_order_client(monkeypatch, reply):
    class Client:
        def __init__(self, **_):
            pass

        def __getattr__(self, name):
            async def call(**values):
                if name == "areflect":
                    assert "about to order" in values["query"] and values["include_facts"]
                    assert "response_schema" in values
                    return reply
            return call
    monkeypatch.setattr("hindsight_client.Hindsight", Client)


def test_live_order_check_costs_one_and_untraceable_reactions_are_marked(tmp_path, monkeypatch):
    live_order_client(monkeypatch, SimpleNamespace(
        structured_output={"reactions": [{"medicine": "heparin", "what_happened": "heparin reaction",
                                          "date": "2024-05-18", "effect": "platelets fell",
                                          "same_medicine": False}]},
        structured_output_error=None,
        based_on=SimpleNamespace(memories=[SimpleNamespace(text="heparin", document_id="made-up")])))
    app = make(tmp_path, HindsightMemory("http://test", "key"))
    body = order(app, "venkat", "enoxaparin").json()
    assert body["verdict"] == "review" and body["reactions"][0]["record_id"] is None
    assert body["sources"] == []  # nothing invented is shown as a record
    assert app.get("/api/status").json()["questions_used"] == 1


def test_an_unreadable_live_reply_is_an_error_not_an_all_clear(tmp_path, monkeypatch):
    live_order_client(monkeypatch, SimpleNamespace(
        structured_output=None, structured_output_error="bad", based_on=None))
    app = make(tmp_path, HindsightMemory("http://test", "key"))
    reply = order(app, "suresh", "ibuprofen")
    assert reply.status_code == 502 and "verdict" not in reply.json()


def test_an_order_check_stops_at_the_credit_limit(tmp_path, monkeypatch):
    live_order_client(monkeypatch, SimpleNamespace(
        structured_output={"reactions": []}, structured_output_error=None, based_on=None))
    app = make(tmp_path, HindsightMemory("http://test", "key"), limit=1)
    assert order(app, "suresh", "ibuprofen").status_code == 200
    assert order(app, "suresh", "naproxen").status_code == 429


def test_the_order_check_price_is_reported(tmp_path, monkeypatch):
    live_order_client(monkeypatch, SimpleNamespace(
        structured_output={"reactions": []}, structured_output_error=None, based_on=None))
    live = make(tmp_path, HindsightMemory("http://test", "key"))
    assert live.get("/api/status").json()["cost_per_order_check_usd"] == 0.05


# ------------------------------------------------------------ ward handover
def test_the_ward_handover_puts_patients_to_review_first(app):
    for patient_id in ("imran", "prakash"):
        check(app, patient_id)
    ward = app.get("/api/handover").json()
    assert sorted(p["id"] for p in ward["patients"]) == sorted(EVERYONE)
    order = [p["status"] for p in ward["patients"]]
    rank = {"review": 0, "memory_unavailable": 1, "not_checked": 2, "clear": 3}
    assert order == sorted(order, key=rank.get)
    assert ward["counts"] == {s: order.count(s) for s in rank}
    assert all(p["points"] and p["title"] for p in ward["patients"])


def test_the_ward_handover_never_calls_an_unread_patient_clear(app):
    ward = app.get("/api/handover").json()
    prakash = next(p for p in ward["patients"] if p["id"] == "prakash")
    assert prakash["status"] == "not_checked"
    assert any("not been checked" in point for point in prakash["points"])
    assert not any("Nothing else needs review" in point for point in prakash["points"])


def test_the_ward_handover_is_free_and_does_not_read_memory(tmp_path):
    memory = FakeLive()
    app = make(tmp_path, memory)
    app.get("/api/handover")
    assert memory.asked == 0 and app.get("/api/status").json()["questions_used"] == 0


class Inside(FakeLive):
    """A live memory that can show what it stored, as Hindsight's listing does."""
    async def inspect(self, patient):
        return {"rules": ["Answer only from this patient's stored records."], "facts": [
            {"id": "u1", "text": "Venkat had acute kidney injury after contrast dye.", "kind": "experience",
             "record_id": "r-known", "date": "2026-03-14", "entities": ["Venkat", "contrast dye"], "seen": 2},
            {"id": "u2", "text": "A fact from a record we do not hold.", "kind": "world",
             "record_id": "gone", "date": "", "entities": [], "seen": 1}]}


def test_inspect_in_practice_mode_says_nothing_is_stored(app):
    result = app.get("/api/patients/venkat/inspect").json()
    assert result["available"] is False and result["facts"] == []


def test_inspect_lists_what_memory_stored_and_marks_unknown_records(tmp_path):
    client = make(tmp_path, Inside())
    result = client.get("/api/patients/venkat/inspect").json()
    assert result["available"] is True and result["total"] == 2
    assert result["kinds"] == {"experience": 1, "world": 1}
    assert result["rules"] == ["Answer only from this patient's stored records."]
    assert [f["from_record"] for f in result["facts"]] == [False, False]  # no record has that id


def test_inspect_is_free_and_failure_is_not_silent(tmp_path):
    memory = Inside()
    client = make(tmp_path, memory)
    client.get("/api/patients/venkat/inspect")
    assert memory.asked == 0 and client.get("/api/status").json()["questions_used"] == 0

    class Down(Inside):
        async def inspect(self, patient):
            raise MemoryUnavailable("Hindsight could not be reached.")
    (tmp_path / "b").mkdir()
    assert make(tmp_path / "b", Down()).get("/api/patients/venkat/inspect").status_code == 502
