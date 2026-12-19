"""The web API. Start it with backend.sh and open http://127.0.0.1:8010"""
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field, FiniteFloat, StringConstraints, model_validator

from . import NAME
from .agent import Agent, LimitReached, NotReadYet, decision_text, say_date, signature
from .clinical import SYSTEMS, TESTS
from .memory import HindsightMemory, MemoryUnavailable, PracticeMemory
from .report import MAX_BYTES, UnreadableReport, pdf_text, read_report
from .seed import load_sample_patients
from .store import Store

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                        max_length=4000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                        max_length=100)]
Exposures = Annotated[list[Name], Field(min_length=1, max_length=40)]


# "npm run dev" serves the dashboard from here while it is being changed.
DEV_PAGES = ["http://localhost:5173", "http://127.0.0.1:5173"]


def not_in_future(day: date) -> date:
    # One day of slack, because the server may be in another time zone.
    if day > date.today() + timedelta(days=1):
        raise ValueError("The date is in the future. Check the day, month and year.")
    return day


PastDate = Annotated[date, AfterValidator(not_in_future)]


class Entry(BaseModel):
    """Everything typed in by staff says who entered it."""
    entered_by: Name = "Staff"


class NewPatient(Entry):
    name: Name
    age: int = Field(ge=0, le=120)
    sex: Literal["male", "female"]
    summary: Text
    exposures: Exposures = Field(
        description="Current medicines and recent procedures, such as 'contrast dye'.")


class Order(BaseModel):
    medicine: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2,
                                               max_length=60,
                                               pattern=r"^[A-Za-z][A-Za-z0-9 .,()/+-]*$")]


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3,
                                               max_length=300)]


class NewExposures(Entry):
    exposures: Exposures


class NewRecord(Entry):
    date: PastDate
    text: Text


class NewResults(Entry):
    date: PastDate
    values: dict[str, FiniteFloat] = Field(min_length=1)
    replace: bool = Field(False, description="Needed to change a saved number.")

    @model_validator(mode="after")
    def values_are_possible(self):
        for name, value in self.values.items():
            if name not in TESTS:
                raise ValueError(f"Unknown test '{name}'. Use: {', '.join(TESTS)}")
            test = TESTS[name]
            if not test.min_possible <= value <= test.max_possible:
                raise ValueError(f"{name} {value:g} {test.unit} is not possible. "
                                 "Check the number and the decimal point.")
        return self


class Limit(BaseModel):
    """Alert again if this test goes past this value."""
    test: str
    side: Literal["below", "above"]
    value: FiniteFloat


class NewDecision(BaseModel):
    system: Literal[tuple(SYSTEMS)]
    doctor: Name
    note: Text
    limit: Limit | None = None

    @model_validator(mode="after")
    def limit_fits_system(self):
        if self.limit and (self.limit.test not in TESTS
                           or TESTS[self.limit.test].system != self.system):
            raise ValueError(f"The limit must use a test from '{self.system}'.")
        return self


class NewCorrection(BaseModel):
    """Points to one item of past_events."""
    body_system: Name
    date: Annotated[str, StringConstraints(max_length=100)]
    doctor: Name
    note: Text


def create_app(store=None, memory=None, max_questions=None):
    folder = Path(__file__).resolve().parent.parent
    if memory is None:
        if os.environ.get("MEMORY_MODE", "practice") == "live":
            key = os.environ.get("HINDSIGHT_API_KEY")
            if not key:
                raise RuntimeError("Live mode needs HINDSIGHT_API_KEY.")
            memory = HindsightMemory(
                os.environ.get("HINDSIGHT_BASE_URL", "https://api.hindsight.ai"), key)
        else:
            memory = PracticeMemory()
    # Practice and live keep separate databases, so their answers never mix.
    store = store or Store(folder / f"{memory.mode}.db")
    load_sample_patients(store)
    store.backup()
    if max_questions is None:
        max_questions = int(os.environ.get("MAX_QUESTIONS", "60"))
    agent = Agent(store, memory, max_questions)

    @asynccontextmanager
    async def lifespan(_):
        yield
        await memory.close()

    app = FastAPI(title=NAME, lifespan=lifespan,
                  description="Remembers every patient. Invented data only. "
                              "The doctor always decides.")
    app.add_middleware(CORSMiddleware, allow_methods=["*"], allow_headers=["*"],
                       allow_origins=DEV_PAGES)

    # Only this computer may use the app, and only its own pages may change data.
    # Otherwise another website open in the same browser could spend credits.
    app.add_middleware(TrustedHostMiddleware,
                       allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        own = {f"http://{request.headers.get('host')}", *DEV_PAGES}
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin not in {None, *own}:
            return JSONResponse(status_code=403, content={
                "detail": "Changes can only be made from the app itself."})
        reply = await call_next(request)
        reply.headers["X-Content-Type-Options"] = "nosniff"
        reply.headers["X-Frame-Options"] = "DENY"
        reply.headers["Referrer-Policy"] = "no-referrer"
        # Patient data is never kept by the browser. Page files may be kept, but the
        # browser must ask each time whether they have changed.
        reply.headers["Cache-Control"] = (
            "no-store" if request.url.path.startswith("/api") else "no-cache")
        return reply

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, error: RequestValidationError):
        # The wrong value is left out, because some (like NaN) cannot be sent back.
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": list(problem["loc"]), "msg": problem["msg"]}
            for problem in error.errors()]})

    @app.exception_handler(sqlite3.Error)
    async def database_problem(request: Request, error: sqlite3.Error):
        logging.getLogger("uvicorn.error").exception("Database problem", exc_info=error)
        return JSONResponse(status_code=503, content={
            "detail": "The database could not save or load this. Nothing was changed. "
                      "Check that the disk is not full, then try again."})

    @app.exception_handler(LimitReached)
    async def limit_reached(request: Request, error: LimitReached):
        return JSONResponse(status_code=429, content={
            "detail": f"The limit of {max_questions} Hindsight questions is used up. "
                      "Raise MAX_QUESTIONS to allow more."})

    @app.exception_handler(MemoryUnavailable)
    async def memory_unavailable(request: Request, error: MemoryUnavailable):
        return JSONResponse(status_code=502, content={"detail": str(error)})

    @app.exception_handler(NotReadYet)
    async def not_read_yet(request: Request, error: NotReadYet):
        return JSONResponse(status_code=409, content={
            "detail": "Read this patient's memory first. Then its growth can be replayed."})

    def known(patient_id: str) -> str:
        if not store.patient(patient_id):
            raise HTTPException(404, "No patient with this id.")
        return patient_id

    Known = Annotated[str, Depends(known)]

    @app.get("/api/status")
    def status():
        """Mode, questions asked and estimated cost."""
        return agent.usage()

    @app.get("/api/handover")
    def ward_handover():
        """A handover for every patient, those who need review first. Free."""
        return agent.ward_handover()

    @app.get("/api/tests")
    def tests():
        """The tests the app understands, with their ranges for men."""
        return [{"name": name, "system": t.system, "unit": t.unit, "low": t.low,
                 "high": t.high} for name, t in TESTS.items()]

    @app.get("/api/patients")
    def patients():
        """One card per patient. Free."""
        cards = []
        for patient in store.patients():
            view = agent.view(patient["id"])
            cards.append({**view["patient"], "status": view["status"],
                          "alerts": [alert["system"] for alert in view["alerts"]],
                          "without_memory": view["without_memory"]})
        return cards

    @app.post("/api/patients", status_code=201)
    def add_patient(body: NewPatient):
        patient_id = store.add_patient(**body.model_dump(exclude={"entered_by"}))
        store.log(patient_id, body.entered_by, "Added this patient")
        return agent.view(patient_id)

    @app.get("/api/patients/{patient_id}")
    def patient(patient_id: Known):
        """Everything about one patient. Free."""
        return agent.view(patient_id)

    @app.post("/api/patients/{patient_id}/check")
    async def check(patient_id: Known):
        """Read the patient's memory. Asks Hindsight only if something has changed."""
        return await agent.check(patient_id)

    @app.post("/api/patients/{patient_id}/ask")
    async def ask(patient_id: Known, body: Question):
        """Ask one free question of this patient's memory. Costs one question."""
        return await agent.ask(patient_id, body.question)

    @app.post("/api/patients/{patient_id}/order")
    async def order(patient_id: Known, body: Order):
        """Before a medicine is ordered, look for earlier reactions. Costs one question."""
        return await agent.check_order(patient_id, body.medicine)

    @app.get("/api/patients/{patient_id}/inspect")
    async def inspect(patient_id: Known):
        """What Hindsight itself has stored for this patient. Free."""
        try:
            return await agent.inspect(patient_id)
        except MemoryUnavailable as error:
            raise HTTPException(502, f"Memory unavailable. {error}") from error

    @app.get("/api/patients/{patient_id}/trace")
    def trace(patient_id: Known):
        """The steps of the latest memory read. Free."""
        return agent.trace(patient_id)

    @app.post("/api/patients/{patient_id}/results", status_code=201)
    def add_results(patient_id: Known, body: NewResults):
        """Add lab results for one day. They are compared with memory for free."""
        day = body.date.isoformat()
        saved = {name: reading["value"]
                 for name, readings in store.results(patient_id).items()
                 for reading in readings if reading["date"] == day}
        changed = [name for name, value in body.values.items()
                   if name in saved and saved[name] != value]
        if changed and not body.replace:
            already = ", ".join(f"{name} {saved[name]:g}" for name in changed)
            raise HTTPException(409, f"Already saved for {say_date(day)}: {already}. "
                                     "Choose to replace if the saved number is wrong.")
        store.add_results(patient_id, day, body.values)
        store.log(patient_id, body.entered_by, f"Results for {say_date(day)}: " + ", ".join(
            f"{name} {value:g}"
            + (f" (was {saved[name]:g})" if name in changed else "")
            for name, value in body.values.items()))
        return agent.view(patient_id)

    @app.post("/api/patients/{patient_id}/report")
    async def report(patient_id: Known, request: Request):
        """Read a lab report (PDF). Nothing is saved until a person confirms it. Free."""
        content = bytearray()
        async for part in request.stream():
            content += part
            if len(content) > MAX_BYTES:
                break  # pdf_text refuses it with a clear message
        try:
            text = await run_in_threadpool(pdf_text, bytes(content))
            return read_report(text, store.patient(patient_id)["name"])
        except UnreadableReport as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/patients/{patient_id}/records", status_code=201)
    def add_record(patient_id: Known, body: NewRecord):
        """Add a hospital note. It is remembered at the next check."""
        store.add_record(patient_id, body.date.isoformat(), "hospital record", body.text)
        store.log(patient_id, body.entered_by,
                  f"Added a note dated {say_date(body.date.isoformat())}")
        return agent.view(patient_id)

    @app.put("/api/patients/{patient_id}/exposures")
    def set_exposures(patient_id: Known, body: NewExposures):
        """Replace the list of current medicines and recent procedures."""
        before = store.patient(patient_id)["exposures"]
        if body.exposures == before:
            return agent.view(patient_id)  # unchanged, so memory stays up to date
        store.set_exposures(patient_id, body.exposures)
        added = [item for item in body.exposures if item not in before]
        removed = [item for item in before if item not in body.exposures]
        store.log(patient_id, body.entered_by, "Changed current treatment. "
                  f"Added: {', '.join(added) or 'nothing'}. "
                  f"Removed: {', '.join(removed) or 'nothing'}.")
        return agent.view(patient_id)

    @app.post("/api/patients/{patient_id}/decisions", status_code=201)
    def decide(patient_id: Known, body: NewDecision):
        """A doctor clears an alert. The note also goes into the patient's memory."""
        matching = [alert for alert in agent.view(patient_id)["alerts"]
                    if alert["system"] == body.system]
        if not matching:
            raise HTTPException(409, f"There is no open alert for {body.system}.")
        results_date = max(alert["results_date"] for alert in matching)
        limit = body.limit.model_dump() if body.limit else None
        store.add_decision(patient_id, body.system, [signature(a) for a in matching],
                           body.doctor, body.note, limit)
        text = decision_text(body.doctor, body.system, results_date, body.note)
        if limit:
            text += (f" Review again if {limit['test']} goes {limit['side']} "
                     f"{limit['value']:g} {TESTS[limit['test']].unit}.")
        store.add_record(patient_id, results_date, "doctor's decision", text)
        store.log(patient_id, body.doctor, f"Cleared the {body.system} alert: {body.note}")
        return agent.view(patient_id)

    @app.post("/api/patients/{patient_id}/corrections", status_code=201)
    def correct(patient_id: Known, body: NewCorrection):
        """A doctor says a past event is wrong. It can no longer raise an alert."""
        event = next((e for e in agent.view(patient_id)["past_events"]
                      if (e["body_system"], e["date"]) == (body.body_system, body.date)),
                     None)
        if not event:
            raise HTTPException(404, "This past event is not in the patient's history.")
        if event["correction"]:
            raise HTTPException(409, "This past event is already marked as wrong.")
        store.add_correction(patient_id, body.body_system, body.date, body.doctor,
                             body.note)
        store.add_record(
            patient_id, date.today().isoformat(), "doctor's correction",
            f"{body.doctor} corrected this patient's history. The entry "
            f"'{event['what_happened']}' dated {body.date} is wrong: {body.note}")
        store.log(patient_id, body.doctor, f"Marked '{event['what_happened']}' "
                  f"({say_date(body.date)}) as wrong: {body.note}")
        return agent.view(patient_id)

    @app.delete("/api/patients/{patient_id}/corrections/{correction_id}")
    def undo_correction(patient_id: Known, correction_id: str):
        """Take back a correction. The past event can raise alerts again."""
        found = next((c for c in store.corrections(patient_id)
                      if c["id"] == correction_id), None)
        if not found:
            raise HTTPException(404, "No correction with this id.")
        store.remove_correction(patient_id, correction_id)
        store.add_record(
            patient_id, date.today().isoformat(), "doctor's correction",
            f"The correction by {found['doctor']} about the {found['system']} event "
            f"dated {found['event_date']} was withdrawn. The original entry stands.")
        store.log(patient_id, "Staff", f"Undid {found['doctor']}'s correction of "
                  f"{say_date(found['event_date'])}")
        return agent.view(patient_id)

    @app.get("/api/patients/{patient_id}/learning")
    def learning(patient_id: Known):
        """What the agent could say about today's results after each record. Free."""
        return agent.learning(patient_id)

    @app.get("/api/patients/{patient_id}/handover")
    def handover(patient_id: Known):
        """What the next doctor needs to know. Free."""
        return agent.handover(patient_id)

    # The finished dashboard. It comes last, so it cannot hide the API.
    dashboard = folder.parent / "frontend" / "dist"
    if dashboard.is_dir():
        app.mount("/", StaticFiles(directory=dashboard, html=True))
    return app
