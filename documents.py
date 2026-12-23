"""File-producing tools used by the agents: essay notes (.docx), visual report (.html),
progress workbook (.xlsx) and the teacher's final package (.zip)."""
from __future__ import annotations

import html
import json
import math
import os
import re
import zipfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Pt, RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill

import rubric
from rubric import COLOURS, DIMENSIONS, EXCEL_COLUMNS, MAX_POINTS, WORD_HIGHLIGHT, grade_for

# Where essays, notes, reports and progress.xlsx go. The installed app sets ESSAY_DATA_DIR
# (Documents/Agent Essay Grader); developers running from the repo keep the data/ folder.
DATA = Path(os.environ["ESSAY_DATA_DIR"]).expanduser() if os.environ.get("ESSAY_DATA_DIR") else Path(__file__).parent / "data"


def run_dir(run_id: str) -> Path:
    d = DATA / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------- words of the documents ----------------
# Headings and labels follow the feedback language of the essay. They live with the other translations in
# static/i18n/<language>.json ("doc.*"); a feedback language without a translation uses the language of the app.
I18N_DIR = Path(__file__).parent / "static" / "i18n"
DOC_LANGUAGES = {"english": "en", "deutsch": "de", "german": "de", "français": "fr", "francais": "fr", "french": "fr",
                 "italiano": "it", "italian": "it"}


def doc_language(language: str | None) -> str:
    """'Deutsch' -> 'de'. Unknown or empty: the language of the app, else English."""
    code = DOC_LANGUAGES.get((language or "").strip().lower())
    ui = os.environ.get("UI_LANGUAGE", "").strip().lower()
    return code or (ui if ui in DOC_LANGUAGES.values() else "en")


@lru_cache(maxsize=None)
def _words(code: str) -> dict:
    try:
        return json.loads((I18N_DIR / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def words(language: str | None):
    """A translate function for one document: t("doc.topic", topic=...)."""
    code = doc_language(language)

    def t(name: str, /, **params) -> str:
        text = _words(code).get(name) or _words("en").get(name) or name
        return re.sub(r"\{(\w+)\}", lambda m: str(params.get(m.group(1), m.group(0))), text)
    t.code = code
    return t


def formula_text(key: dict, t) -> str:
    kind = "equal" if rubric.equal_weights(key) else "weighted"
    return t(f"key.formula.{kind}.{key.get('rounding', rubric.DEFAULT_ROUNDING)}")


# Characters Word and Excel files cannot hold (a form feed is common in text copied from a PDF).
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def clean(x):
    """Replace control characters with spaces in a text, or in every text inside a dict or list."""
    if isinstance(x, str):
        return _CONTROL.sub(" ", x)
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clean(v) for v in x]
    return x


# ---------------- essay notes (.docx) ----------------
def _locate(paragraph: str, quote: str, taken: list[tuple[int, int]]):
    q = quote.strip().strip('"“”\'')
    if len(q) < 2:
        return None
    for m in re.finditer(re.escape(q), paragraph, re.I):
        s, e = m.span()
        if all(e <= a or s >= b for a, b in taken):
            return s, e
    return None


def place_errors(essay: str, assessments: dict):
    """Split the essay into paragraphs and attach each expert's error quote to the passage it was found in.
    Returns (paragraphs, placements {para_index: [(start, end, dim, error)]}, unplaced [(dim, error)])."""
    errors = [(d, e) for d in DIMENSIONS for e in assessments.get(d, {}).get("errors", [])]
    unplaced = []
    paras = [p for p in re.split(r"\n\s*\n|\n", essay.strip()) if p.strip()]
    placements: dict[int, list] = {i: [] for i in range(len(paras))}
    for d, e in errors:
        for i, p in enumerate(paras):
            span = _locate(p, e["quote"], [(a, b) for a, b, *_ in placements[i]])
            if span:
                placements[i].append((*span, d, e))
                break
        else:
            unplaced.append((d, e))
    for i in placements:
        placements[i].sort(key=lambda x: x[0])
    return paras, placements, unplaced


def build_essay_notes(run_id: str, student_id: str, topic: str, essay: str, assessments: dict,
                      key: dict | None = None, language: str | None = None) -> Path:
    t = words(language)
    LABELS = clean(rubric.labels(key or rubric.load_key()))
    student_id, topic, essay, assessments = clean([student_id, topic, essay, assessments])
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(t("doc.notesTitle"), level=1)
    doc.add_paragraph(f"{t('doc.student', student=student_id)}    {t('doc.date', date=f'{datetime.now():%d.%m.%Y}')}\n"
                      f"{t('doc.topic', topic=topic)}")

    legend = doc.add_paragraph(t("doc.colours") + "  ")
    for d in DIMENSIONS:
        r = legend.add_run(f" {LABELS[d]} ")
        r.font.highlight_color = getattr(WD_COLOR_INDEX, WORD_HIGHLIGHT[d])
        legend.add_run("  ")

    paras, placements, unplaced = place_errors(essay, assessments)

    doc.add_heading(t("doc.essay"), level=2)
    for i, p in enumerate(paras):
        para = doc.add_paragraph()
        pos = 0
        for s, e_, d, err in placements[i]:
            if s > pos:
                para.add_run(p[pos:s])
            run = para.add_run(p[s:e_])
            run.font.highlight_color = getattr(WD_COLOR_INDEX, WORD_HIGHLIGHT[d])
            doc.add_comment(run, text=f"[{LABELS[d]}] {err['comment']}", author=t("doc.examiner", part=LABELS[d]),
                            initials=LABELS[d][:2].upper())
            pos = e_
        if pos < len(p):
            para.add_run(p[pos:])

    if unplaced:
        doc.add_heading(t("doc.unplaced"), level=2)
        for d, e in unplaced:
            r = doc.add_paragraph(style="List Bullet").add_run(f"{LABELS[d]}: “{e['quote']}” – {e['comment']}")
            r.font.color.rgb = RGBColor.from_string(COLOURS[d][1:])

    # These are the examiners' first bands: the grade can still change in the debate and with the teacher's decision.
    doc.add_heading(t("doc.openingBands"), level=2)
    table = doc.add_table(rows=1, cols=3)
    table.style = "Light Grid Accent 1"
    for c, h in zip(table.rows[0].cells, [t("doc.part"), t("doc.openingBand"), t("doc.why")]):
        c.text = h
    for d in DIMENSIONS:
        a = assessments.get(d, {})
        row = table.add_row().cells
        row[0].text, row[1].text, row[2].text = LABELS[d], str(a.get("score", "")), a.get("band_justification", "")
    path = run_dir(run_id) / "essay notes.docx"
    doc.save(path)
    return path


# ---------------- visual report (.html) ----------------
def build_visual_report(run_id: str, student_id: str, topic: str, scores: dict, proposal: dict, review: dict,
                        date: datetime | None = None, key: dict | None = None, language: str | None = None,
                        decision: dict | None = None) -> Path:
    """The report. Before the decision it shows the proposed grade; with `decision` (approved or changed by the
    teacher) `scores` are the final ones and nothing in the report contradicts the approved grade."""
    t = words(language)
    key = key or rubric.load_key()
    student_id, proposal, review = clean([student_id, proposal, review])
    changed = [d for d in DIMENSIONS if decision and proposal.get(d) is not None and proposal[d] != scores[d]]
    LABELS, W = rubric.labels(key), rubric.weights(key)
    g = grade_for(scores, key)
    total = g["points"]
    if g["equal_weights"]:
        points_line = t("doc.points", points=total, max=MAX_POINTS, percent=g["percent"])
    else:
        points_line = t("doc.pointsWeighted", percent=g["percent"], points=total, max=MAX_POINTS,
                        weights=", ".join(f"{LABELS[d]} {W[d]}%" for d in DIMENSIONS))
    how = f"{points_line} {formula_text(key, t)}." + ("" if decision else " " + t("doc.proposedBy"))
    LE = {d: html.escape(v) for d, v in LABELS.items()}  # labels are typed by the teacher: escape in HTML
    n, cx, cy, R = len(DIMENSIONS), 150, 150, 110

    def pt(i, r):
        a = -math.pi / 2 + i * 2 * math.pi / n
        return cx + r * math.cos(a), cy + r * math.sin(a)

    rings = "".join(
        f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, R * k / 5) for i in range(n)))}" fill="none" stroke="#E2E2DE"/>'
        for k in range(1, 6))
    shape = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, R * scores[d] / 5) for i, d in enumerate(DIMENSIONS)))
    def label(i, d):
        # anchor each label away from the chart so side labels never cross the shape
        x, y = pt(i, R + 14)
        c = math.cos(-math.pi / 2 + i * 2 * math.pi / n)
        anchor = "start" if c > 0.3 else "end" if c < -0.3 else "middle"
        y += 4 if abs(c) > 0.3 else (-2 if y < cy else 12)
        return (f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" font-size="13" fill="{COLOURS[d]}" '
                f'font-weight="700">{html.escape(LABELS[d].split()[0] if LABELS[d].split() else "")} {scores[d]}</text>')
    labels = "".join(label(i, d) for i, d in enumerate(DIMENSIONS))
    side = max(len((LABELS[d].split() or [""])[0]) + 2 for d in DIMENSIONS) * 8.6  # room for the words left and right
    x0, x1 = min(-100, cx - R - 14 - side), max(400, cx + R + 14 + side)
    reviews = [(str(r["dimension"]).strip().lower(), r["why"]) for r in review.get("per_dimension", [])]

    def why(d):
        if d in changed:  # the AI's sentence explains the band the teacher replaced
            return t("doc.changedBand")
        # exact label first; the first letters only when the AI shortened the label
        lab = LABELS[d].strip().lower()
        return next((w for n_, w in reviews if n_ == lab), None) or next((w for n_, w in reviews if n_[:5] == lab[:5]), "")

    bars = "".join(
        f'<div class="row"><b><i style="background:{COLOURS[d]}"></i>{LE[d]}{"" if g["equal_weights"] else f" ({W[d]}%)"}</b><div class="bar"><i style="width:{scores[d] * 20}%;background:{COLOURS[d]}"></i></div>'
        f'<span class="n">{scores[d]}/5</span><p>{html.escape(why(d))}</p></div>'
        for d in DIMENSIONS)
    steps = "".join(f"<li>{html.escape(s)}</li>" for s in review.get("next_steps", []))
    headline = t("doc.reportTitle") if changed else review.get("headline") or t("doc.proposalTitle")
    big = t("doc.approvedChanged" if changed else "doc.approvedGrade" if decision else "doc.proposedGrade")
    why_title = t("doc.whyProposal", grade=_fmt_grade(proposal.get("grade") or 0, g["rounding"])) if changed else t("doc.whyGrade")
    comment = clean(str((decision or {}).get("comment") or "")).strip()
    comment_box = f'<div class="box"><b>{html.escape(t("doc.teacherComment"))}</b><p>{html.escape(comment)}</p></div>' if comment else ""
    page = f"""<!DOCTYPE html><html lang="{t.code}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(t("doc.reportTitle" if decision else "doc.proposalTitle"))} – {html.escape(student_id)}</title><style>
/* No web fonts: the report is also opened offline and by other people. Same look as the app: white page, hairline rules, one ink, the red pen for the grade. */
:root{{--ink:#25241F;--ink2:#4B4A44;--muted:#6F6E69;--line:#E9E9E6;--side:#F7F7F5;--red:#C8102E}}
*{{box-sizing:border-box}}
body{{font:15px/1.5 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);margin:0 auto;padding:40px clamp(18px,5vw,56px) 56px;max-width:920px;background:#fff;-webkit-font-smoothing:antialiased}}
h1{{margin:0 0 6px;font-size:30px;font-weight:700;letter-spacing:-.022em;line-height:1.2}}.sub{{color:var(--muted);font-size:14px}}
.top{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,420px);gap:12px 36px;align-items:center;margin:22px 0 10px;padding:18px 0;border-block:1px solid var(--line)}}
.top .sub{{max-width:40ch;margin-top:12px}}.top svg{{justify-self:center;width:100%;max-width:420px;height:auto}}
.big{{font:500 76px/.95 Newsreader,Georgia,serif;letter-spacing:-.02em;color:var(--red);font-variant-numeric:lining-nums}}.big small{{display:inline-block;font:500 15px/1.4 Inter,system-ui,sans-serif;letter-spacing:0;color:var(--muted);margin-left:10px}}
.row{{display:grid;grid-template-columns:210px 1fr 50px;gap:6px 14px;align-items:center;padding:14px 0;border-bottom:1px solid var(--line)}}
.row b{{font-weight:600;font-size:14px}}.row b i{{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px;vertical-align:1px}}
.row p{{grid-column:1/-1;margin:0;color:var(--ink);font:16.5px/1.6 Newsreader,Georgia,serif}}
.bar{{height:6px;background:var(--line);border-radius:3px;overflow:hidden}}.bar i{{display:block;height:100%}}
.n{{text-align:right;font:500 18px Newsreader,Georgia,serif;font-variant-numeric:tabular-nums}}
.back{{display:inline-block;margin-bottom:16px;font-size:13px;color:var(--muted);text-underline-offset:3px}}
.box{{padding:20px 0 0;margin-top:14px}}.box b{{font-size:13px;font-weight:600;color:var(--muted)}}
.box p,.box li{{font:17px/1.65 Newsreader,Georgia,serif;max-width:68ch;color:var(--ink)}}
@media(max-width:700px){{.top{{grid-template-columns:minmax(0,1fr)}}}}
@media(max-width:600px){{.row{{grid-template-columns:minmax(0,1fr) 50px}}.row .bar{{grid-column:1/-1;order:3}}}}
@media print{{body{{padding:0}}.back{{display:none}}}}</style></head><body>
<a class="back" id="back" href="/" hidden>{html.escape(t("common.navDesk"))}</a>
<script>if(window.self===window.top&&location.protocol.startsWith('http'))document.getElementById('back').hidden=false;</script>
<h1>{html.escape(headline)}</h1>
<div class="sub">{html.escape(t("doc.student", student=student_id))} · {(date or datetime.now()):%d.%m.%Y} · {html.escape(t("doc.markingKey", key=key.get("name", "")))}</div>
<div class="top"><div><div class="big">{_fmt_grade(g["grade"], g["rounding"])}<small>{html.escape(big)}</small></div><div class="sub">{html.escape(how)}</div></div>
<svg viewBox="{x0:.0f} 0 {x1 - x0:.0f} 300" role="img" aria-label="{html.escape(t("doc.radar"))}">{rings}
<polygon points="{shape}" fill="#25241F14" stroke="#25241F" stroke-width="1.8"/>{labels}</svg></div>
{bars}
{comment_box}
<div class="box"><b>{html.escape(why_title)}</b><p>{html.escape(proposal.get("rationale", ""))}</p></div>
<div class="box"><b>{html.escape(t("doc.nextSteps"))}</b><ul>{steps}</ul></div>
</body></html>"""
    path = run_dir(run_id) / "visualization report.html"
    path.write_text(page, encoding="utf-8")
    return path


def _fmt_grade(grade: float, rounding: str = "decimal") -> str:
    """4.5 -> '4.5', 4.25 -> '4.25' (quarter), 5.0 -> '5.0'."""
    return f"{grade:.2f}" if rounding == "quarter" and round(grade * 100) % 10 else f"{grade:.1f}"


# ---------------- master teacher conversation (.md) ----------------
def write_conversation(run_id: str, student_id: str, assessments: dict, discussion: list, proposal: dict,
                       decision: dict | None = None, teacher_feedback: list | None = None, key: dict | None = None,
                       language: str | None = None) -> Path:
    t_ = words(language)
    key = key or rubric.load_key()
    LABELS = rubric.labels(key)
    equal = rubric.equal_weights(key)

    def pts(points, percent=None) -> str:
        return t_("common.points", points=points) if equal or percent is None else t_("common.weighted", percent=percent)

    def spoken(t: dict) -> str:
        """The opening turns are put together by the app in English: say them in the language of the document."""
        a = assessments.get(t["speaker"])
        if t.get("phase") != "present" or t_.code == "en" or not a:
            return t["comment"]
        errors = a.get("errors") or []
        return t_("server.says.present", part=LABELS[t["speaker"]], band=t.get("revised_score", a.get("score")),
                  reason=a.get("band_justification", ""), strength="; ".join((a.get("strengths") or [])[:2]),
                  issue=errors[0]["comment"] if errors else t_("server.says.noIssue"))

    lines = [f"# {t_('doc.conv.title', student=student_id)}", "", f"## {t_('doc.conv.opening')}", ""]
    for d in DIMENSIONS:
        a = assessments.get(d, {})
        lines += [f"**{t_('doc.examiner', part=LABELS[d])}**, {t_('view.debate.band', band=a.get('score'))}: {a.get('band_justification', '')}", ""]
    fb = {f["round"]: f for f in teacher_feedback or []}
    rounds = sorted({t.get("round", 1) for t in discussion}) or [1]
    for r in rounds:
        lines += [f"## {t_('doc.conv.round', round=r)}", ""]
        if r - 1 in fb:
            f = fb[r - 1]
            lines += ["> **" + t_("doc.conv.sentBack", points=f["proposal_points"], max=MAX_POINTS, grade=f["proposal_grade"])
                      + f"**: {f['feedback']}", ""]
        for t in discussion:
            if t.get("round", 1) == r:
                who = {**LABELS, "master_teacher": t_("doc.conv.chair")}.get(t["speaker"], t["speaker"])
                tag = t_(f"view.debate.phase.{t['phase']}") if t.get("phase") else ""
                if t.get("phase") == "debate":
                    tag = f"{tag} {t.get('debate_round', '')}".strip()
                change = ", " + t_("doc.conv.nowBand", band=t["revised_score"]) if t.get("changed_mind") else ""
                qs = "".join("\n  - " + t_("doc.conv.asks", part=LABELS.get(q["to"], q["to"]), question=q["question"])
                             for q in t.get("questions", []))
                lines += [f"**{who}**{f' ({tag})' if tag else ''}{change}: {spoken(t)}{qs}", ""]
    lines += [f"## {t_('doc.conv.proposal')}", "",
              ", ".join(f"{LABELS[d]} {proposal.get(d)}" for d in DIMENSIONS)
              + f" = **{pts(proposal.get('total'), proposal.get('percent'))}, {t_('doc.conv.grade', grade=proposal.get('grade'))}**", "",
              t_("doc.conv.rationale", text=proposal.get("rationale", "")), "",
              t_("doc.conv.consensus", text=proposal.get("consensus_notes", "")), ""]
    if decision:
        if decision.get("action") != "reject":
            lines += [f"## {t_('doc.conv.decision')}", "",
                      f"{t_('desk.approvedMine' if decision['action'] == 'override' else 'desk.approved')}: "
                      f"{pts(decision['final_total'], decision.get('final_percent'))}, "
                      f"{t_('doc.conv.grade', grade=decision.get('final_grade'))}. {decision.get('comment', '')}".rstrip(), ""]
    lines += [f"_{t_('doc.markingKey', key=key.get('name', ''))}. {formula_text(key, t_)}._", ""]
    path = run_dir(run_id) / "master teacher conversation.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------- progress workbook (.xlsx) ----------------
# Part columns use fixed names (EXCEL_COLUMNS), so renaming a part in the key never splits the workbook.
# "%" is the weighted score; with equal weights it equals Total /20 * 5. Grade (1-6) is rounded as the key said.
GRADE_COLS = ["Date", "Month", "Student ID", "Topic", "Words"] + [EXCEL_COLUMNS[d] for d in DIMENSIONS] + \
             ["Total /20", "%", "Grade (1-6)", "Proposed /20", "Re-grades", "Teacher decision", "Teacher comment", "Run ID",
              "Marking key", "Weights", "Rounding", "Class", "Exam", "Exam date"]
COL_WIDTHS = {"Date": 12, "Month": 9, "Student ID": 12, "Topic": 40, "Words": 8, "Total /20": 10, "%": 7, "Grade (1-6)": 11,
              "Proposed /20": 12, "Re-grades": 10, "Teacher decision": 16, "Teacher comment": 40, "Run ID": 14,
              "Marking key": 28, "Weights": 16, "Rounding": 10, "Class": 12, "Exam": 30, "Exam date": 12}
SHEET_MARK = "Student ID (grade 1-6)"  # first cell of every sheet the app draws itself
EARLIER = "Earlier essays"  # sheet for essays without an exam


def part_columns(final: dict) -> dict:
    """{column name: band} for the four parts, for a progress row."""
    return {EXCEL_COLUMNS[d]: final.get(d) for d in DIMENSIONS}


def _as_text(cells) -> None:
    """Keep typed text as text: '=ok' in a comment must not become an Excel formula."""
    for c in cells:
        if isinstance(c.value, str):
            c.data_type = "s"


class ProgressFileLocked(RuntimeError):
    """progress.xlsx cannot be written, most often because it is open in Excel."""


def update_progress_workbook(row: dict) -> Path:
    try:
        return _update_progress_workbook(clean(row))
    except PermissionError as e:
        raise ProgressFileLocked("The app cannot write to progress.xlsx. Close it in Excel, then try again.") from e


def _update_progress_workbook(row: dict) -> Path:
    path = DATA / "progress.xlsx"
    DATA.mkdir(parents=True, exist_ok=True)
    if path.exists():
        wb = load_workbook(path)
        ws = wb["Grades"]
        header = _add_columns(ws)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Grades"
        ws.append(GRADE_COLS)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1B2340")
        ws.freeze_panes = "A2"
        header = list(GRADE_COLS)
    # Old workbooks may hold part columns named after older labels; any column not in the row stays empty.
    ws.append([row.get(c) for c in header])
    _as_text(ws[ws.max_row])
    for i, col in enumerate(header, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = COL_WIDTHS.get(col, 14)
    _draw_class_sheets(wb, header)
    wb.save(path)
    return path


def _add_columns(ws) -> list:
    """Older workbook: add missing columns at the end, existing data never moves."""
    header = [c.value for c in ws[1]]
    for col in GRADE_COLS:
        if col not in header:
            i = len(header) + 1
            ws.cell(1, i, col).font = Font(bold=True, color="FFFFFF")
            ws.cell(1, i).fill = PatternFill("solid", fgColor="1B2340")
            header.append(col)
    return header


def change_progress_rows(exams: dict[str, dict] | None = None, remove: tuple = ()) -> None:
    """After approval: write another class/exam to the rows of some essays ({run id: columns}), or remove rows."""
    path = DATA / "progress.xlsx"
    if not path.exists():
        return
    try:
        wb = load_workbook(path)
        ws = wb["Grades"]
        header = _add_columns(ws)
        ri, touched = header.index("Run ID") + 1, False
        for n in range(ws.max_row, 1, -1):  # from the bottom: removing a row moves only the rows below it
            run_id = ws.cell(n, ri).value
            if run_id in remove:
                ws.delete_rows(n)
                touched = True
            elif run_id in (exams or {}):
                for col, v in clean(exams[run_id]).items():
                    ws.cell(n, header.index(col) + 1).value = v
                _as_text(ws[n])
                touched = True
        if touched:
            _draw_class_sheets(wb, header)
            wb.save(path)
    except PermissionError as e:
        raise ProgressFileLocked("The app cannot write to progress.xlsx. Close it in Excel, then try again.") from e


def _sheet_name(name: str, used: set) -> str:
    """Excel allows 31 characters, no []:*?/\\, no apostrophe at the ends, and no name twice."""
    base = re.sub(r"[\[\]:*?/\\]", "-", name).strip("' ")[:31] or "Class"
    out, n = base, 2
    while out.casefold() in used or out.casefold() == "history":  # "History" is reserved by Excel
        out = f"{base[:27]} {n}"
        n += 1
    used.add(out.casefold())
    return out


def _draw_class_sheets(wb, header: list) -> None:
    """One sheet per class: a row per student, a column per exam in date order, the class average, and a line chart.
    Essays without an exam go to one sheet with a column per month. Sheets the teacher added stay as they are."""
    ci, ei, di, mi, si, gi = (header.index(c) for c in ("Class", "Exam", "Exam date", "Month", "Student ID", "Grade (1-6)"))
    classes: dict = {}
    for r in wb["Grades"].iter_rows(min_row=2, values_only=True):
        if r[si] in (None, "") or r[gi] is None:
            continue
        col = (str(r[di] or ""), str(r[ei] or "")) if r[ci] else (str(r[mi] or ""), "")
        # same student, same exam: the row approved last counts
        classes.setdefault(str(r[ci] or ""), {}).setdefault(col, {})[str(r[si])] = r[gi]
    drawn = {_sheet_name(n or EARLIER, set()) for n in classes}
    for ws in list(wb.worksheets):  # "3b (2)" is a copy the teacher made in Excel: it stays
        if ws.title != "Grades" and ws["A1"].value == SHEET_MARK and (ws.title in drawn or not re.search(r" \(\d+\)$", ws.title)):
            wb.remove(ws)
    used = {ws.title.casefold() for ws in wb.worksheets}
    for name in sorted(classes, key=lambda n: (n == "", n.casefold())):  # earlier essays last
        cols = sorted(classes[name])
        students = sorted({s for c in classes[name].values() for s in c})
        ps = wb.create_sheet(_sheet_name(name or EARLIER, used))
        ps.append([SHEET_MARK] + [f"{t} ({d})" if t else d for d, t in cols])
        for s in students:
            ps.append([s] + [classes[name][c].get(s) for c in cols])
        if name:
            ps.append(["Class average"] + [round(sum(v) / len(v), 2) for v in (list(classes[name][c].values()) for c in cols)])
        for row in ps:
            _as_text(row)
        for c in ps[1]:
            c.font = Font(bold=True)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if name:
            for c in ps[ps.max_row]:
                c.font = Font(bold=True)
        ps.column_dimensions["A"].width = 24
        for i in range(2, len(cols) + 2):
            ps.column_dimensions[ps.cell(1, i).column_letter].width = 18
        ps.freeze_panes = "B2"
        last = len(students) + 1
        ch = LineChart()
        ch.title, ch.y_axis.title, ch.x_axis.title = "Grade (1-6)", "Grade", "Exam" if name else "Month"
        ch.y_axis.scaling.min, ch.y_axis.scaling.max = 1, 6
        ch.add_data(Reference(ps, min_col=1, max_col=len(cols) + 1, min_row=2, max_row=last), from_rows=True, titles_from_data=True)
        ch.set_categories(Reference(ps, min_col=2, max_col=len(cols) + 1, min_row=1))
        ch.width, ch.height = 22, 11
        ps.add_chart(ch, f"A{ps.max_row + 3}")


def read_progress() -> dict:
    """Rows of the Grades sheet, for showing progress in the app before exporting the workbook."""
    path = DATA / "progress.xlsx"
    if not path.exists():
        return {"columns": GRADE_COLS, "rows": []}
    ws = load_workbook(path, read_only=True)["Grades"]
    rows = list(ws.iter_rows(values_only=True))
    return {"columns": list(rows[0]), "rows": [list(r) for r in rows[1:]]}


# ---------------- final package (.zip) ----------------
def build_package(run_id: str, student_id: str, essay: str, original_name: str | None) -> Path:
    rd = run_dir(run_id)
    (rd / "original essay.txt").write_text(essay, encoding="utf-8")
    out_dir = DATA / "packages"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w-]", "_", student_id)
    path = out_dir / f"{safe}_{datetime.now():%Y-%m-%d}_{run_id[:6]}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ["original essay.txt", "essay notes.docx", "master teacher conversation.md", "visualization report.html"]:
            if (rd / name).exists():
                z.write(rd / name, f"{safe}/{name}")
        if original_name and (rd / original_name).exists():
            z.write(rd / original_name, f"{safe}/original upload - {original_name}")
    return path
