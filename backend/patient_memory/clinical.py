"""The medical rules, as plain code with no AI.

Same facts in, same answer out. Every range and limit here is a draft for a demo
with invented patients and must be checked by a doctor.
"""
import re
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Test:
    system: str
    unit: str
    low: float
    high: float
    harmful: str          # direction that can mean harm: "up", "down" or "both"
    min_possible: float   # outside these two, the value is a typing or scan error
    max_possible: float
    female_range: tuple | None = None

    def range_for(self, sex):
        return self.female_range if sex == "female" and self.female_range else (
            self.low, self.high)


KIDNEYS, BLOOD, SUGAR = "kidneys and salts", "blood and bleeding", "blood sugar"
INFECTION, HEART, LIVER = "infection", "heart and breathing", "liver and nutrition"

TESTS = {
    "creatinine": Test(KIDNEYS, "mg/dL", 0.7, 1.3, "up", 0.1, 25, (0.6, 1.1)),
    "urea": Test(KIDNEYS, "mg/dL", 15, 40, "up", 2, 500),
    "urine output": Test(KIDNEYS, "mL/day", 850, 2500, "down", 0, 15000),
    "sodium": Test(KIDNEYS, "mmol/L", 135, 145, "both", 90, 200),
    "potassium": Test(KIDNEYS, "mmol/L", 3.5, 5.1, "both", 1, 12),
    "magnesium": Test(KIDNEYS, "mg/dL", 1.7, 2.4, "both", 0.3, 12),
    "haemoglobin": Test(BLOOD, "g/dL", 13.0, 17.0, "down", 1.5, 25, (12.0, 15.0)),
    "platelets": Test(BLOOD, "×10⁹/L", 150, 410, "down", 1, 3000),
    "bedtime glucose": Test(SUGAR, "mg/dL", 100, 180, "both", 10, 1500),
    "white cells": Test(INFECTION, "×10⁹/L", 4.0, 10.0, "up", 0.1, 500),
    "CRP": Test(INFECTION, "mg/L", 0, 5, "up", 0, 700),
    "temperature": Test(INFECTION, "°C", 36.1, 37.5, "up", 25, 45),
    "systolic blood pressure": Test(HEART, "mmHg", 100, 140, "down", 30, 300),
    "pulse": Test(HEART, "per min", 60, 100, "up", 15, 300),
    "oxygen saturation": Test(HEART, "%", 95, 100, "down", 30, 100),
    "ALT": Test(LIVER, "U/L", 0, 45, "up", 0, 20000),
    "albumin": Test(LIVER, "g/dL", 3.5, 5.0, "down", 0.5, 8),
}
SYSTEMS = list(dict.fromkeys(test.system for test in TESTS.values()))

# A result is drifting when, over at least three readings in the last two weeks, it
# has moved in a harmful direction by this share of its normal range. Flat days and
# small steps back are allowed, so one better reading does not hide a long climb. A step
# back is small up to 5% of the range, or up to a quarter of the whole change.
DRIFT_SHARE = 0.15
DRIFT_DAYS = 14
STEP_BACK_SHARE = 0.05
STEP_BACK_OF_RISE = 0.25

# A result turns orange when it is this close to a limit, as a share of its range.
NEAR_LIMIT_SHARE = 0.25


def clean(text):
    return text.strip().strip(".'\"").lower()


def is_out_of_range(name, value, sex):
    low, high = TESTS[name].range_for(sex)
    return not low <= value <= high


def is_near_limit(name, value, sex):
    """In range, but in the last quarter before a limit that can mean harm."""
    test = TESTS[name]
    low, high = test.range_for(sex)
    if not low <= value <= high:
        return False
    edge = NEAR_LIMIT_SHARE * (high - low)
    near_high = test.harmful in ("up", "both") and value >= high - edge - 1e-9
    near_low = test.harmful in ("down", "both") and value <= low + edge + 1e-9
    return near_high or near_low


def is_worsening(points):
    """Does this stretch get clearly worse, and is it still at its worst today?

    points: shares of the normal range, where a higher number is more harmful.
    """
    # The tiny allowance keeps exactly 0.15 from failing by decimal rounding.
    rise = points[-1] - points[0]
    if rise < DRIFT_SHARE - 1e-9:
        return False
    if all(b - a >= -STEP_BACK_SHARE for a, b in zip(points, points[1:])):
        return True  # only flat days and tiny steps back
    worst = points[0]
    for point in points:
        worst = max(worst, point)
        if worst - point > STEP_BACK_OF_RISE * rise + 1e-9:
            return False  # a real recovery in between, so this is not one drift
    return worst - points[-1] <= STEP_BACK_SHARE + 1e-9


def drift(name, readings, sex):
    """Return the readings that show a harmful drift, or an empty list.

    readings: [{"date": "YYYY-MM-DD", "value": number}, ...] from oldest to newest.
    """
    test = TESTS[name]
    low, high = test.range_for(sex)
    if not readings:
        return []
    start = date.fromisoformat(readings[-1]["date"]) - timedelta(days=DRIFT_DAYS)
    recent = [r for r in readings if date.fromisoformat(r["date"]) >= start]
    for sign in {"up": [1], "down": [-1], "both": [1, -1]}[test.harmful]:
        # Positive numbers now always mean "more harmful", as shares of the range.
        points = [sign * r["value"] / (high - low) for r in recent]
        # The longest stretch that ends today counts.
        for first in range(len(points) - 2):
            if is_worsening(points[first:]):
                return recent[first:]
    return []


NO_CAUSE = {"none", "no", "nil", "na", "n/a", "unknown"}


def contains(text, part):
    """Short names such as "ACE" or "dye" must be a whole word, to avoid chance matches."""
    if len(part) > 3:
        return part in text
    return bool(part) and re.search(rf"\b{re.escape(part)}\b", text) is not None


def present_now(linked_to, exposures):
    """Which causes of the past event is the patient exposed to again today?"""
    links = [clean(link) for link in linked_to]
    links = [link for link in links if link and link not in NO_CAUSE]
    return [name for name in exposures
            if any(contains(clean(name), link) or contains(link, clean(name))
                   for link in links)]


def systems_of(event):
    """The body system the AI chose, plus any whose test the event mentions.

    Without this, a bleed filed under "other" would never be compared with a
    falling haemoglobin.
    """
    name = event.get("reported_as", event["what_happened"])
    text = f"{name} {event['effect']}".lower()
    mentioned = {test.system for name, test in TESTS.items()
                 if re.search(rf"\b{re.escape(name.lower())}\b", text)}
    return {clean(event["body_system"])} | mentioned


def matching_events(system, history, exposures):
    """Past harm in this body system whose cause is present again today."""
    found = []
    for event in history["events"]:
        causes = present_now(event["linked_to"], exposures)
        # "harmed" alone is enough. A false alarm costs a moment, but a missed
        # warning can hurt a patient.
        if system in systems_of(event) and event["harmed"] and causes:
            found.append({**event, "present_again": causes})
    return found


# Medicines that cause the same kind of trouble. Practice mode uses this to decide
# whether an earlier reaction counts for a new order. Live mode asks Hindsight.
DRUG_FAMILIES = {
    "NSAIDs": ["diclofenac", "ibuprofen", "naproxen", "ketorolac", "aceclofenac",
               "etoricoxib", "indomethacin", "aspirin"],
    "heparins": ["heparin", "enoxaparin", "dalteparin", "fondaparinux"],
    "penicillins": ["penicillin", "amoxicillin", "ampicillin", "piperacillin",
                    "cloxacillin", "amoxicillin with clavulanate"],
    "insulins": ["insulin", "glargine", "detemir", "lispro", "aspart", "degludec"],
    "contrast agents": ["contrast", "iohexol", "iodixanol", "gadolinium"],
}


def family_of(medicine):
    """Every name that should count as the same medicine: itself and its relatives."""
    name = clean(medicine)
    for members in DRUG_FAMILIES.values():
        if any(contains(name, member) or contains(member, name) for member in members):
            return sorted({name, *members})
    return [name]
