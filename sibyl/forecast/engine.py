"""Forecasting logic: prompts, validation, ensembles and the gloom index. No GUI."""
from __future__ import annotations

import statistics
from datetime import date, timedelta
from typing import Callable

from sibyl.forecast import feeds, llm
from sibyl.forecast.db import Ledger

SYSTEM = (
    "You are a careful, calibrated forecaster. You examine downside risks thoroughly, but your probabilities are "
    "neutral: never inflate the chance of bad outcomes to sound prudent, and never deflate it to sound calm. "
    "Use base rates. Headlines are unverified excerpts; treat claims as claims. Answer only with JSON matching the "
    "schema.")

STRUCTURE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "summary", "drivers", "scenarios", "signposts", "premortem"],
    "properties": {
        "title": {"type": "string"}, "summary": {"type": "string"},
        "drivers": {"type": "array", "items": {"type": "string"}},
        "scenarios": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                      "required": ["label", "description", "adverse", "severity", "probability"],
                      "properties": {"label": {"type": "string"}, "description": {"type": "string"},
                                     "adverse": {"type": "boolean"}, "severity": {"type": "integer"},
                                     "probability": {"type": "number"}}}},
        "signposts": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                      "required": ["question", "criteria", "deadline", "adverse", "severity", "probability"],
                      "properties": {"question": {"type": "string"}, "criteria": {"type": "string"},
                                     "deadline": {"type": "string"}, "adverse": {"type": "boolean"},
                                     "severity": {"type": "integer"}, "probability": {"type": "number"}}}},
        "premortem": {"type": "string"},
    }}

PROB_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["scenarios", "signposts"],
    "properties": {"scenarios": {"type": "array", "items": {"type": "number"}},
                   "signposts": {"type": "array", "items": {"type": "number"}}}}

QUESTION_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["probability", "rationale", "adverse", "severity"],
    "properties": {"probability": {"type": "number"}, "rationale": {"type": "string"},
                   "adverse": {"type": "boolean"}, "severity": {"type": "integer"}}}


class ForecastError(Exception):
    pass


def _p(v) -> float:
    v = float(v)
    if v > 1.0:
        v = v / 100.0
    return min(0.99, max(0.01, v))


def evidence_budget() -> int:
    ctx = int(llm.prefs.get("context"))
    return max(3000, int((ctx - 3500) * 3.2))   # about 3.2 characters a token, leaving room for the answer


def validate_structure(s: dict, horizon: int) -> dict:
    sc = s.get("scenarios") or []
    if not 3 <= len(sc) <= 4:
        raise ForecastError(f"Needs 3 or 4 scenarios, got {len(sc)}.")
    if all(x.get("adverse") for x in sc):
        raise ForecastError("Every scenario was adverse; an outlook must include non-adverse possibilities.")
    total = sum(_p(x["probability"]) for x in sc)
    if not 0.85 <= total <= 1.15:
        raise ForecastError(f"Scenario probabilities add up to {total * 100:.0f}%, not 100%.")
    for x in sc:
        x["probability"] = _p(x["probability"]) / total
        x["severity"] = max(1, min(5, int(x.get("severity", 1))))
    today = date.today()
    last = today + timedelta(days=horizon)
    good = []
    for sp in s.get("signposts") or []:
        try:
            d = date.fromisoformat(str(sp["deadline"])[:10])
        except ValueError:
            continue
        if not today < d <= last + timedelta(days=7) or not sp.get("question", "").strip():
            continue
        sp["deadline"] = d.isoformat()
        sp["probability"] = _p(sp["probability"])
        sp["severity"] = max(1, min(5, int(sp.get("severity", 1))))
        good.append(sp)
    if len(good) < 3:
        raise ForecastError(f"Only {len(good)} usable signposts (dated within the horizon). Try a stronger model.")
    s["signposts"] = good[:8]
    return s


def gloom_index(scenarios: list[dict]) -> float:
    """-100 (stabilising) … +100 (adverse): probability-weighted severity, signed by direction."""
    return 100 * sum(x["probability"] * (x["severity"] / 5) * (1 if x["adverse"] else -1) for x in scenarios)


def broad_outlook(ledger: Ledger, scope: str, horizon: int, runs: int,
                  progress: Callable[[str], None] = lambda s: None, parent: int | None = None) -> int:
    budget = evidence_budget()
    ev, used, matching, sources = feeds.evidence(ledger, scope, horizon, budget)
    if used < 3:
        raise ForecastError("Not enough recent headlines for this scope. Press Refresh news first.")
    today = date.today().isoformat()
    progress(f"Building the outlook from {used} headlines ({sources} sources)…")
    prev = ""
    if parent:
        o = ledger.outlook(parent)
        if o:
            prev = f"\nThe previous revision was:\n{o['body'][:2500]}\nKeep scenario labels and signpost questions " \
                   f"where they still apply, and update them with the new evidence.\n"
    user = (f"Today is {today}. Scope: {scope}. Horizon: the next {horizon} days (until "
            f"{(date.today() + timedelta(days=horizon)).isoformat()}).\n{prev}\nRecent headlines:\n{ev}\n\n"
            "Write a broad outlook: a title, a two-sentence summary, 3-6 key drivers, 3 or 4 mutually exclusive "
            "scenarios covering the possibilities (at least one not adverse; severity 1-5; probabilities summing to "
            "100), 4 to 8 signposts that are yes/no questions resolvable from public reporting by a deadline "
            "(YYYY-MM-DD) within the horizon, each with exact resolution criteria, and a pre-mortem: if the most "
            "likely scenario turns out wrong, why?")
    first = llm.chat(SYSTEM, user, STRUCTURE_SCHEMA)
    structure = validate_structure(first["json"], horizon)
    sc_probs = [[x["probability"] for x in structure["scenarios"]]]
    sp_probs = [[x["probability"] for x in structure["signposts"]]]
    for k in range(1, max(1, runs)):
        progress(f"Independent run {k + 1} of {runs}…")
        listing = "\n".join(f"S{i + 1}. {x['label']}: {x['description']}" for i, x in enumerate(structure["scenarios"]))
        listing += "\n\n" + "\n".join(f"Q{i + 1}. {x['question']} (by {x['deadline']}; resolves yes if: "
                                       f"{x['criteria']})" for i, x in enumerate(structure["signposts"]))
        u2 = (f"Today is {today}. Recent headlines:\n{ev}\n\nGive your own independent probabilities for these "
              f"scenarios (in order, summing to 100) and for each yes/no question (0-100).\n\n{listing}")
        try:
            r = llm.chat(SYSTEM, u2, PROB_SCHEMA, temperature=0.7)["json"]
            s = [_p(v) for v in r["scenarios"]][: len(structure["scenarios"])]
            q = [_p(v) for v in r["signposts"]][: len(structure["signposts"])]
            if len(s) == len(structure["scenarios"]) and 0.85 <= sum(s) <= 1.15:
                sc_probs.append([v / sum(s) for v in s])
            if len(q) == len(structure["signposts"]):
                sp_probs.append(q)
        except (llm.ModelError, KeyError, TypeError, ValueError):
            progress(f"Run {k + 1} was incoherent and was left out.")
    # average in code, never by the model
    for i, x in enumerate(structure["scenarios"]):
        x["probability"] = statistics.mean(run[i] for run in sc_probs)
    total = sum(x["probability"] for x in structure["scenarios"])
    for x in structure["scenarios"]:
        x["probability"] /= total
    for i, x in enumerate(structure["signposts"]):
        x["probability"] = statistics.median(run[i] for run in sp_probs)
    g = gloom_index(structure["scenarios"])
    structure["evidence"] = {"used": used, "matching": matching, "sources": sources}
    structure["runs_used"] = len(sc_probs)
    oid = ledger.add_outlook(scope, horizon, structure, first["model"], len(sc_probs), g, parent)
    for sp in structure["signposts"]:
        qid = ledger.add_question(sp["question"], sp["criteria"], sp["deadline"], sp["adverse"], sp["severity"],
                                  oid, kind="signpost")
        ledger.add_forecast(qid, sp["probability"], f"Signpost of outlook #{oid}", first["model"], len(sp_probs))
    return oid


def ask(ledger: Ledger, question: str, criteria: str, deadline: str, runs: int, scope: str = "All",
        progress: Callable[[str], None] = lambda s: None, qid: int | None = None) -> int:
    ev, used, _m, sources = feeds.evidence(ledger, scope, 30, evidence_budget())
    today = date.today().isoformat()
    user = (f"Today is {today}. Question: {question}\nResolves YES if: {criteria or 'the plain reading is true'} "
            f"by {deadline}.\n\nRecent headlines ({used} from {sources} sources):\n{ev or '(none)'}\n\n"
            "Give the probability (0-100) that it resolves YES, a short rationale naming the base rate you started "
            "from, whether YES is the adverse outcome, and its severity (1-5).")
    probs, rationale, adverse, severity, model = [], "", False, 1, ""
    for k in range(max(1, runs)):
        progress(f"Run {k + 1} of {runs}…")
        try:
            r = llm.chat(SYSTEM, user, QUESTION_SCHEMA, temperature=0.4 if k == 0 else 0.7)
        except llm.ModelError:
            if k == 0:
                raise
            continue
        j = r["json"]
        probs.append(_p(j["probability"]))
        if k == 0:
            rationale, adverse, severity, model = j["rationale"], bool(j["adverse"]), int(j["severity"]), r["model"]
    if not probs:
        raise ForecastError("No run produced a usable answer.")
    p = statistics.median(probs)
    if qid is None:
        qid = ledger.add_question(question, criteria, deadline, adverse, max(1, min(5, severity)))
    ledger.add_forecast(qid, p, rationale + (f"\n\nRuns: {', '.join(f'{x * 100:.0f}%' for x in probs)}"
                                             if len(probs) > 1 else ""), model, len(probs))
    return qid
