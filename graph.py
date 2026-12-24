"""Essay grading orchestration (LangGraph).

intake ─┬─ content ───────┐
        ├─ communicative ─┤
        ├─ organisation ──┼─ roundtable ─┬─ essay_notes ───────────────────┐
        └─ language ──────┘      ▲       └─ master_teacher ─ visualization ┴─ human_review ─┬─ excel_writer ─ packager
                                 └──────────── reject + teacher feedback ───────────────────┘
"""
from __future__ import annotations

import operator
from datetime import datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

import documents as docs
import llm
import rubric
from rubric import DIMENSIONS, MAX_POINTS, band_table, full_key, grade_for, length_problem, word_count

# Class and exam of an essay for its Excel row. The server sets this: an essay can move to another exam while it waits.
exam_of = lambda run_id: {}  # noqa: E731

EXPERT_EFFORT = "medium"
MASTER_EFFORT = "high"


def merge(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class GradingState(TypedDict, total=False):
    run_id: str
    student_id: str
    topic: str
    essay: str
    original_name: str | None
    language: str  # language of the feedback
    key: dict  # snapshot of the marking key this run started with (rubric.snapshot)
    word_count: int
    assessments: Annotated[dict, merge]
    discussion: Annotated[list, operator.add]
    teacher_feedback: Annotated[list, operator.add]  # one entry per rejection
    round: int  # 1 = first grading table, +1 after each rejection
    notes_path: str
    proposal: dict
    review: dict
    viz_path: str
    decision: dict
    excel_path: str
    package_path: str


def _use_language(state: GradingState) -> None:
    """Every AI call made by this node writes its feedback in the language chosen for the essay."""
    llm.LANGUAGE.set(state.get("language") or llm.DEFAULT_LANGUAGE)


def _key(state: GradingState) -> dict:
    """The marking key of this run: its snapshot, or the legacy key for runs started before snapshots existed."""
    return rubric.key_of(state)


def _essay_language(state: GradingState) -> str:
    lang = _key(state).get("language", "")
    return f" The essay is written in {lang}." if lang else ""


def _points_text(prop: dict) -> str:
    """'12/20' with equal weights, '58% weighted' otherwise."""
    if prop.get("equal_weights", True) or "percent" not in prop:
        return f"{prop['total']}/{MAX_POINTS}"
    return f"{prop['percent']}% weighted ({prop['total']}/{MAX_POINTS} band points)"


def clamp(x: Any) -> int:
    try:
        return max(0, min(5, int(x)))
    except (TypeError, ValueError):
        return 0


# ---------------- nodes ----------------
async def intake(state: GradingState) -> dict:
    await llm.announce("intake", "checking the essay is complete")
    wc = word_count(state.get("essay", ""))
    problems = []
    too_short = length_problem(state.get("topic", ""), wc)
    if too_short:
        problems.append(f"essay needs {too_short}")
    if not str(state.get("student_id", "")).strip():
        problems.append("student ID missing")
    if not str(state.get("topic", "")).strip():
        problems.append("topic missing")
    if problems:
        raise ValueError("Incomplete submission: " + "; ".join(problems))
    # Freeze the marking key for this run: a key saved later only applies to the next essay.
    key = state.get("key") if isinstance(state.get("key"), dict) and state["key"].get("dimensions") else rubric.snapshot()
    return {"word_count": wc, "key": key}


EXPERT_ROLE = {
    "content": "a senior examiner",
    "communicative": "a senior examiner and former magazine editor",
    "organisation": "a senior examiner and academic-writing coach",
    "language": "a senior examiner and applied linguist",
}


def expert_persona(dim: str, key: dict) -> str:
    """Who the examiner is, built from the key's label and description so any key (any language) works."""
    d = {x["id"]: x for x in key["dimensions"]}[dim]
    desc = (d.get("description") or "").strip().rstrip(".")
    spec = d["label"].upper() + (f": {desc}" if desc else "")
    return f"{EXPERT_ROLE[dim]} whose speciality is {spec}"


def expert_node(dim: str):
    async def node(state: GradingState) -> dict:
        _use_language(state)
        key = _key(state)
        lab, w = rubric.labels(key), rubric.weights(key)
        system = (
            f"You are {expert_persona(dim, key)}. You sit at a grading table with three colleagues who each judge another dimension; "
            f"judge ONLY {lab[dim]}. {key.get('learner', '')}{_essay_language(state)}\n\n"
            f"Use exactly this marking key for {lab[dim]} ({w[dim]}% of the grade, banded 0-5):\n{band_table(dim, key)}\n\n"
            "Choose the band whose descriptor fits best; if it sits between two bands, explain which descriptor tipped it.\n"
            "List the specific problems you see in 'errors'. For each one, 'quote' must be copied character-for-character from the essay "
            "(2 to 8 words, the shortest span that shows the problem) so it can be highlighted; 'comment' is at most 15 words, "
            "says what is wrong and gives the fix. Only list problems that belong to your dimension. "
            "Give at most 12 errors, most important first."
        )
        user = f"Essay topic set by the teacher:\n{state['topic']}\n\nStudent essay ({state['word_count']} words):\n<<<\n{state['essay']}\n>>>"
        a = await llm.ask(dim, f"assessing {lab[dim]} for {state['student_id']}", system, user, llm.Assessment,
                          effort=EXPERT_EFFORT, demo=lambda: llm.demo_assessment(dim, state["essay"], state["topic"]))
        out = a.model_dump()
        out["score"] = clamp(out["score"])
        return {"assessments": {dim: out}}
    node.__name__ = dim
    return node


DEBATE_ROUNDS = 2


def _speakers(labels: dict) -> dict:
    return {**labels, "master_teacher": "Master Teacher", "teacher": "Teacher"}


def _line(t: dict, labels: dict) -> str:
    speaker = _speakers(labels)
    who = speaker.get(t["speaker"], t["speaker"])
    if t.get("phase") == "chair":
        qs = " ".join(f"[to {speaker.get(q['to'], q['to'])}] {q['question']}" for q in t.get("questions", []))
        return f"{who} (chair): {t['comment']} {qs}".strip()
    band = f" [band {t['revised_score']}]" if "revised_score" in t else ""
    return f"{who}{band}: {t['comment']}"


async def roundtable(state: GradingState) -> dict:
    """Chaired debate. Round 1 opens with each expert presenting its band; then the Master Teacher chairs
    DEBATE_ROUNDS rounds of questions and replies. After a rejection, the chair opens with the teacher's feedback."""
    _use_language(state)
    key = _key(state)
    lab = rubric.labels(key)
    a = state["assessments"]
    rnd = state.get("round", 1)
    feedback = state.get("teacher_feedback", [])
    turns: list[dict] = []
    scores = _table_scores(state)

    async def add(turn: dict, to: str | None = None) -> None:
        turn = {"round": rnd, **turn}
        turns.append(turn)
        await llm.say(turn["speaker"], turn["comment"], to=to, phase=turn["phase"],
                      score=turn.get("revised_score"))

    if rnd == 1:  # presentations: each professional states its band and why
        for d in DIMENSIONS:
            main_issue = a[d]["errors"][0]["comment"] if a[d]["errors"] else "no major issue"
            await add({"phase": "present", "speaker": d, "revised_score": a[d]["score"], "changed_mind": False,
                       "comment": f"For {lab[d]} I give band {a[d]['score']}. {a[d]['band_justification']} "
                                  f"Strength: {'; '.join(a[d]['strengths'][:2])}. Main issue: {main_issue}"})

    briefing = "\n\n".join(
        f"{lab[d]} expert – opening band {a[d]['score']}: {a[d]['band_justification']}\n"
        f"  issues: {'; '.join(e['quote'] + ' → ' + e['comment'] for e in a[d]['errors'][:6])}" for d in DIMENSIONS)
    teacher_note = ""
    if feedback:
        teacher_note = (f"\n\nThe teacher REJECTED the previous proposal ({feedback[-1]['proposal_points']}/{MAX_POINTS} band points, "
                        f"grade {feedback[-1]['proposal_grade']}) with this feedback:\n\"{feedback[-1]['feedback']}\"")

    for k in range(1, DEBATE_ROUNDS + 1):
        history = "\n".join(_line(t, lab) for t in state.get("discussion", []) + turns)
        ctx = (f"Topic: {state['topic']}\n\nEssay:\n<<<\n{state['essay']}\n>>>\n\nOpening assessments:\n{briefing}\n\n"
               f"Current bands: {', '.join(f'{lab[d]} {scores[d]}' for d in DIMENSIONS)}\n\nDebate so far:\n{history}{teacher_note}")
        # the chair opens the debate round
        chair_sys = (f"You are the Master Teacher, an experienced head of {key.get('language') or 'language'} exams, chairing a grading round table of four "
                     f"examiners. This is debate round {k} of {DEBATE_ROUNDS}. Do not propose a grade yet. In 'remarks' (max 3 sentences) "
                     "name the biggest disagreement or the weakest-evidenced band" + (", and put the teacher's feedback to the table" if feedback and k == 1 else "") +
                     ". In 'questions' ask 1-3 pointed questions, each to one examiner; 'to' must be one of: "
                     f"{', '.join(DIMENSIONS)}.\n\nMarking key:\n" + full_key(key))
        c = await llm.ask("master_teacher", f"chairing debate {k}/{DEBATE_ROUNDS}", chair_sys, ctx, llm.ChairTurn, effort="low",
                          demo=lambda: llm.demo_chair(scores, k, feedback[-1]["feedback"] if feedback else ""))
        qs = [q.model_dump() for q in c.questions if q.to in DIMENSIONS][:3]
        await add({"phase": "chair", "speaker": "master_teacher", "comment": c.remarks, "questions": qs},
                  to=qs[0]["to"] if qs else None)
        # every examiner replies; those asked a question answer it
        for d in sorted(DIMENSIONS, key=lambda x: 0 if any(q["to"] == x for q in qs) else 1):
            asked = [q["question"] for q in qs if q["to"] == d]
            history = "\n".join(_line(t, lab) for t in state.get("discussion", []) + turns)
            sys_ = (f"You are the {lab[d]} examiner at the grading round table: a senior professional who defends judgements with "
                    "evidence. Reply in first person, 2-4 sentences, speaking to colleagues by role (e.g. 'Language colleague'). "
                    "Answer the chair's question if you were asked one; otherwise respond to the colleague whose point matters most "
                    "for your band. Quote the essay briefly when you cite evidence. Change your band only for evidence you missed; "
                    "say plainly if you disagree. 'replying_to' is the key of the person you mainly answer: chair, teacher, or one of "
                    f"{', '.join(x for x in DIMENSIONS if x != d)}.\n\nMarking key:\n" + full_key(key))
            usr = (ctx.rsplit("Debate so far:", 1)[0] + f"Debate so far:\n{history}{teacher_note}\n\n"
                   + (f"The chair asks you: {' '.join(asked)}\n" if asked else "") + f"Your current band is {scores[d]}.")
            t = await llm.ask(d, f"debate {k}: {lab[d]} replies", sys_, usr, llm.TableTurn, effort="low",
                              demo=lambda d=d: llm.demo_turn(scores[d], feedback[-1]["feedback"] if feedback and k == 1 else "",
                                                             lab[d]))
            new = clamp(t.revised_score)
            to = t.replying_to if t.replying_to in DIMENSIONS or t.replying_to in ("chair", "teacher") else "chair"
            await add({"phase": "debate", "debate_round": k, "speaker": d, "replying_to": to, "comment": t.comment,
                       "revised_score": new, "changed_mind": new != scores[d]},
                      to="master_teacher" if to == "chair" else ("human_review" if to == "teacher" else to))
            scores[d] = new
    return {"discussion": turns}


async def essay_notes(state: GradingState) -> dict:
    await llm.announce("essay_notes", "highlighting errors in 'essay notes'")
    p = docs.build_essay_notes(state["run_id"], state["student_id"], state["topic"], state["essay"], state["assessments"],
                               key=_key(state), language=state.get("language"))
    await llm.record_action("essay_notes", "wrote file", p)
    return {"notes_path": str(p)}


def _table_scores(state) -> dict:
    s = {d: state["assessments"][d]["score"] for d in DIMENSIONS}
    for t in state.get("discussion", []):
        if t.get("speaker") in DIMENSIONS and "revised_score" in t:
            s[t["speaker"]] = t["revised_score"]
    return s


async def master_teacher(state: GradingState) -> dict:
    _use_language(state)
    key = _key(state)
    lab = rubric.labels(key)
    a, talk = state["assessments"], state.get("discussion", [])
    table = _table_scores(state)
    weights_note = "" if rubric.equal_weights(key) else (
        " The parts do not weigh the same: " + ", ".join(f"{lab[d]} {w}%" for d, w in rubric.weights(key).items()) + ".")
    system = (
        f"You are the Master Teacher who chairs the grading round table: an experienced head of {key.get('language') or 'language'} exams. "
        "You chaired the debate. Read the four experts' assessments and the debate, then PROPOSE a band (0-5) for each dimension and explain the grade. "
        "Base the proposal on the conversation: where experts agreed, follow them; where they disagreed, decide using the key and say why. "
        "Do not invent evidence that nobody raised. The teacher will approve or change your proposal." + weights_note +
        "\n\nMarking key:\n" + full_key(key))
    transcript = "\n".join(
        [f"{lab[d]} opening – band {a[d]['score']}: {a[d]['band_justification']}" for d in DIMENSIONS] +
        [_line(t, lab) for t in talk])
    feedback = state.get("teacher_feedback", [])
    if feedback:
        transcript += "\n\nTeacher feedback on earlier proposals (most recent last):\n" + "\n".join(
            f"- rejected {f['proposal_points']}/{MAX_POINTS} band points (grade {f.get('proposal_grade')}): {f['feedback']}"
            for f in feedback)
        system += ("\nThe teacher rejected an earlier proposal. Take the feedback into account, but base every band on evidence "
                   "from the essay and the table; in the rationale, say how you handled the feedback.")
    user = f"Topic: {state['topic']}\n\nEssay:\n<<<\n{state['essay']}\n>>>\n\nRound-table transcript:\n{transcript}"
    p = await llm.ask("master_teacher", f"proposing grade for {state['student_id']}", system, user, llm.Proposal,
                      effort=MASTER_EFFORT, demo=lambda: llm.demo_proposal(table))
    prop = p.model_dump()
    for d in DIMENSIONS:
        prop[d] = clamp(prop[d])
    g = grade_for(prop, key)
    prop["total"] = g["points"]
    prop["percent"] = g["percent"]
    prop["grade"] = g["grade"]
    prop["equal_weights"] = g["equal_weights"]
    prop["round"] = state.get("round", 1)
    return {"proposal": prop}


async def visualization(state: GradingState) -> dict:
    _use_language(state)
    key = _key(state)
    prop = state["proposal"]
    scores = {d: prop[d] for d in DIMENSIONS}
    system = ("You are a learning-analytics designer. Explain a grade proposal visually and briefly. "
              "For each of the four dimensions write one sentence (max 25 words) saying why it got that band, citing the key's wording. "
              "headline: one short line with the total. next_steps: 2-3 concrete actions for the student.")
    named = {rubric.labels(key)[d]: s for d, s in scores.items()}
    user = (f"Scores: {named} (total {_points_text(prop)}, grade {prop['grade']} on the 1-6 scale)\n"
            f"Rationale: {prop['rationale']}\n\nKey:\n{full_key(key)}")
    r = await llm.ask("visualization", "drawing the grade chart", system, user, llm.VizReview,
                      effort="low", demo=lambda: llm.demo_viz(scores))
    review = r.model_dump()
    p = docs.build_visual_report(state["run_id"], state["student_id"], state["topic"], scores, prop, review, key=key,
                                 language=state.get("language"))
    await llm.record_action("visualization", "wrote file", p)
    return {"review": review, "viz_path": str(p)}


async def human_review(state: GradingState) -> dict:
    prop = state["proposal"]
    key = _key(state)
    lab = rubric.labels(key)
    answer = interrupt({
        "question": f"Approve the proposed grade for student {state['student_id']}?",
        "student_id": state["student_id"],
        "topic": state["topic"],
        "round": state.get("round", 1),
        # label-keyed entries kept for older pages; new pages read scores/labels/weights by part id
        "proposal": {lab[d]: prop[d] for d in DIMENSIONS} | {"Total /20": prop["total"], "Grade (1-6)": prop["grade"],
                                                                  "Weighted %": prop.get("percent")},
        "scores": {d: prop[d] for d in DIMENSIONS},
        "labels": lab,
        "weights": rubric.weights(key),
        "rounding": key.get("rounding"),
        "key_name": key.get("name", ""),
        "earlier_feedback": [f["feedback"] for f in state.get("teacher_feedback", [])],
        "rationale": prop["rationale"],
        "review": state["review"],
        "visualization": state["viz_path"],
        "essay_notes": state["notes_path"],
        "how_to_reply": 'approve: {"action": "approve"}  ·  change: {"action": "override", "scores": {"content": 4, ...}, "comment": "..."}  ·  reject: {"action": "reject", "feedback": "..."}',
    })
    if isinstance(answer, str):
        answer = {"action": "approve"} if answer.strip().lower() in ("", "ok", "yes", "approve") else {"action": "approve", "comment": answer}
    final = {d: prop[d] for d in DIMENSIONS}
    action = answer.get("action", "approve")
    if action == "override":
        for d, v in (answer.get("scores") or {}).items():
            if d in final:
                final[d] = clamp(v)
    elif action == "reject":
        fb = str(answer.get("feedback") or answer.get("comment") or "").strip()
        if not fb:
            fb = "(no feedback given)"
        return {"decision": {"action": "reject", "feedback": fb, "at": datetime.now().isoformat(timespec="seconds")},
                "teacher_feedback": [{"round": state.get("round", 1), "feedback": fb, "proposal_points": prop["total"],
                                      "proposal_grade": prop["grade"], "at": datetime.now().isoformat(timespec="seconds")}],
                "round": state.get("round", 1) + 1}
    g = grade_for(final, key)
    return {"decision": {"action": action, "final": final, "final_total": g["points"], "final_percent": g["percent"],
                         "final_grade": g["grade"],
                         "comment": answer.get("comment", ""), "at": datetime.now().isoformat(timespec="seconds")}}


def after_review(state: GradingState) -> str:
    return "roundtable" if state["decision"]["action"] == "reject" else "excel_writer"


async def excel_writer(state: GradingState) -> dict:
    await llm.announce("excel_writer", "writing scores to progress.xlsx")
    dec, prop = state["decision"], state["proposal"]
    key = _key(state)
    g = grade_for(dec["final"], key)
    now = datetime.now()
    row = {"Date": now.strftime("%Y-%m-%d"), "Month": now.strftime("%Y-%m"), "Student ID": state["student_id"],
           "Topic": state["topic"], "Words": state["word_count"], "Total /20": dec["final_total"],
           "%": g["percent"], "Grade (1-6)": dec["final_grade"], "Proposed /20": prop["total"],
           "Re-grades": len(state.get("teacher_feedback", [])),
           "Teacher decision": dec["action"], "Teacher comment": dec["comment"], "Run ID": state["run_id"],
           "Marking key": key.get("name", ""),
           "Weights": "equal" if rubric.equal_weights(key) else " / ".join(str(w) for w in rubric.weights(key).values()),
           "Rounding": key.get("rounding", "")}
    row |= docs.part_columns(dec["final"]) | exam_of(state["run_id"])
    p = docs.update_progress_workbook(row)
    await llm.record_action("excel_writer", "appended row", p)
    return {"excel_path": str(p)}


async def packager(state: GradingState) -> dict:
    await llm.announce("packager", "zipping the teacher package")
    lang, dec = state.get("language"), state["decision"]
    docs.write_conversation(state["run_id"], state["student_id"], state["assessments"], state.get("discussion", []),
                            state["proposal"], dec, state.get("teacher_feedback", []), key=_key(state), language=lang)
    # The report was drawn before the decision: draw it again with the approved grade, so it never contradicts it.
    report = docs.build_visual_report(state["run_id"], state["student_id"], state["topic"], dec["final"], state["proposal"],
                                      state.get("review") or {}, key=_key(state), language=lang, decision=dec)
    await llm.record_action("packager", "wrote file", report)
    p = docs.build_package(state["run_id"], state["student_id"], state["essay"], state.get("original_name"))
    await llm.record_action("packager", "wrote file", p)
    return {"package_path": str(p)}


async def _conversation_snapshot(state: GradingState) -> None:
    p = docs.write_conversation(state["run_id"], state["student_id"], state["assessments"], state.get("discussion", []),
                                state["proposal"], None, state.get("teacher_feedback", []), key=_key(state),
                                language=state.get("language"))
    await llm.record_action("master_teacher", "wrote file", p)


async def master_teacher_with_log(state: GradingState) -> dict:
    out = await master_teacher(state)
    await _conversation_snapshot({**state, **out})
    return out


# ---------------- graph ----------------
# Node names double as agent names in the office view.
AGENTS = ["intake", *DIMENSIONS, "roundtable", "essay_notes", "master_teacher", "visualization",
          "human_review", "excel_writer", "packager"]


def build_graph(checkpointer=None):
    g = StateGraph(GradingState)
    g.add_node("intake", intake)
    for d in DIMENSIONS:
        g.add_node(d, expert_node(d))
    g.add_node("roundtable", roundtable)
    g.add_node("essay_notes", essay_notes)
    g.add_node("master_teacher", master_teacher_with_log)
    g.add_node("visualization", visualization)
    g.add_node("human_review", human_review)
    g.add_node("excel_writer", excel_writer)
    g.add_node("packager", packager)

    g.add_edge(START, "intake")
    for d in DIMENSIONS:
        g.add_edge("intake", d)
    g.add_edge(DIMENSIONS, "roundtable")
    g.add_edge("roundtable", "essay_notes")
    g.add_edge("roundtable", "master_teacher")
    g.add_edge("master_teacher", "visualization")
    g.add_edge(["essay_notes", "visualization"], "human_review")
    g.add_conditional_edges("human_review", after_review, ["roundtable", "excel_writer"])
    g.add_edge("excel_writer", "packager")
    g.add_edge("packager", END)
    return g.compile(checkpointer=checkpointer)
