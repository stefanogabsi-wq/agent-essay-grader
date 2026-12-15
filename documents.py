"""File-producing tools used by the agents: essay notes (.docx), visual report (.html),
progress workbook (.xlsx) and the teacher's final package (.zip)."""
from __future__ import annotations

import html
import math
import re
import zipfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.shared import Pt, RGBColor
from openpyxl import Workbook, load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill

from rubric import COLOURS, DIMENSIONS, LABELS, MAX_POINTS, WORD_HIGHLIGHT, swiss_grade

DATA = Path(__file__).parent / "data"


def run_dir(run_id: str) -> Path:
    d = DATA / "runs" / run_id
    d.mkdir(parents=True, exist_ok=True)
    return d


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


def build_essay_notes(run_id: str, student_id: str, topic: str, essay: str, assessments: dict) -> Path:
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading("essay notes", level=1)
    doc.add_paragraph(f"Student ID: {student_id}    Date: {datetime.now():%d %B %Y}\nTopic: {topic}")

    legend = doc.add_paragraph("Colour key:  ")
    for d in DIMENSIONS:
        r = legend.add_run(f" {LABELS[d]} ")
        r.font.highlight_color = getattr(WD_COLOR_INDEX, WORD_HIGHLIGHT[d])
        legend.add_run("  ")

    paras, placements, unplaced = place_errors(essay, assessments)

    doc.add_heading("Essay", level=2)
    for i, p in enumerate(paras):
        para = doc.add_paragraph()
        pos = 0
        for s, e_, d, err in placements[i]:
            if s > pos:
                para.add_run(p[pos:s])
            run = para.add_run(p[s:e_])
            run.font.highlight_color = getattr(WD_COLOR_INDEX, WORD_HIGHLIGHT[d])
            doc.add_comment(run, text=f"[{LABELS[d]}] {err['comment']}", author=f"{LABELS[d]} agent",
                            initials=LABELS[d][:2].upper())
            pos = e_
        if pos < len(p):
            para.add_run(p[pos:])

    if unplaced:
        doc.add_heading("Comments not tied to one passage", level=2)
        for d, e in unplaced:
            r = doc.add_paragraph(style="List Bullet").add_run(f"{LABELS[d]}: “{e['quote']}” – {e['comment']}")
            r.font.color.rgb = RGBColor.from_string(COLOURS[d][1:])

    doc.add_heading("Round-table scores", level=2)
    t = doc.add_table(rows=1, cols=3)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Dimension", "Band (0-5)", "Why"]):
        c.text = h
    for d in DIMENSIONS:
        a = assessments.get(d, {})
        row = t.add_row().cells
        row[0].text, row[1].text, row[2].text = LABELS[d], str(a.get("score", "")), a.get("band_justification", "")
    path = run_dir(run_id) / "essay notes.docx"
    doc.save(path)
    return path


# ---------------- visual report (.html) ----------------
def build_visual_report(run_id: str, student_id: str, topic: str, scores: dict, proposal: dict, review: dict,
                        date: datetime | None = None) -> Path:
    total = sum(scores.values())
    n, cx, cy, R = len(DIMENSIONS), 150, 150, 110

    def pt(i, r):
        a = -math.pi / 2 + i * 2 * math.pi / n
        return cx + r * math.cos(a), cy + r * math.sin(a)

    rings = "".join(
        f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, R * k / 5) for i in range(n)))}" fill="none" stroke="#d5dbe8"/>'
        for k in range(1, 6))
    shape = " ".join(f"{x:.1f},{y:.1f}" for x, y in (pt(i, R * scores[d] / 5) for i, d in enumerate(DIMENSIONS)))
    def label(i, d):
        # anchor each label away from the chart so side labels never cross the shape
        x, y = pt(i, R + 14)
        c = math.cos(-math.pi / 2 + i * 2 * math.pi / n)
        anchor = "start" if c > 0.3 else "end" if c < -0.3 else "middle"
        y += 4 if abs(c) > 0.3 else (-2 if y < cy else 12)
        return (f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" font-size="13" fill="{COLOURS[d]}" '
                f'font-weight="700">{LABELS[d].split()[0]} {scores[d]}</text>')
    labels = "".join(label(i, d) for i, d in enumerate(DIMENSIONS))
    why = {r["dimension"].lower()[:5]: r["why"] for r in review.get("per_dimension", [])}
    bars = "".join(
        f'<div class="row"><b style="color:{COLOURS[d]}">{LABELS[d]}</b><div class="bar"><i style="width:{scores[d] * 20}%;background:{COLOURS[d]}"></i></div>'
        f'<span class="n">{scores[d]}/5</span><p>{html.escape(why.get(LABELS[d].lower()[:5], ""))}</p></div>'
        for d in DIMENSIONS)
    steps = "".join(f"<li>{html.escape(s)}</li>" for s in review.get("next_steps", []))
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Grade proposal – {html.escape(student_id)}</title><link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400&family=Schibsted+Grotesk:wght@500;700;800&display=swap" rel="stylesheet"><style>
body{{font:16px/1.5 "Schibsted Grotesk",system-ui,sans-serif;color:#1F2A44;margin:0;padding:28px;max-width:980px;background:#fff}}
h1{{margin:0;font-size:30px;font-weight:800;letter-spacing:-.015em}}.sub{{color:#6B7280}}.top{{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,440px);gap:12px 36px;align-items:center;margin:24px 0}}.top .sub{{max-width:36ch;margin-top:10px}}.top svg{{justify-self:center;width:100%;max-width:440px;height:auto}}
.big{{font-size:80px;font-weight:800;line-height:.9;letter-spacing:-.02em;color:#1F2A44}}.big small{{font-size:22px;font-weight:500;letter-spacing:0;color:#6B7280;margin-left:10px}}.row{{display:grid;grid-template-columns:200px 1fr 50px;gap:6px 12px;align-items:center;margin:14px 0}}
.row p{{grid-column:1/-1;margin:0;color:#3A4560;font-family:Newsreader,Georgia,serif;font-size:17px}}.bar{{height:8px;background:#E3E7ED;border-radius:2px;overflow:hidden}}.bar i{{display:block;height:100%}}
.n{{text-align:right;font-weight:800}}.back{{display:inline-block;margin-bottom:14px;font-weight:700;color:#2340B8;text-underline-offset:4px}}.box{{border-top:1px solid #D9DEE6;padding:16px 0 0;margin-top:20px}}.box p,.box li{{font-family:Newsreader,Georgia,serif;font-size:17px;max-width:68ch}}
@media(max-width:700px){{.top{{grid-template-columns:1fr}}}}
@media(max-width:600px){{.row{{grid-template-columns:1fr 50px}}.row .bar{{grid-column:1/-1;order:3}}}}</style></head><body>
<a class="back" id="back" href="/" hidden>Marking desk</a>
<script>if(window.self===window.top&&location.protocol.startsWith('http'))document.getElementById('back').hidden=false;</script>
<h1>{html.escape(review.get("headline", "Grade proposal"))}</h1>
<div class="sub">Student {html.escape(student_id)}, {(date or datetime.now()):%d %b %Y}</div>
<div class="top"><div><div class="big">{swiss_grade(total):.1f}<small>grade</small></div><div class="sub">{total} of {MAX_POINTS} points ({total * 100 // MAX_POINTS}%). <span style="white-space:nowrap">Grade = (points × 5 / {MAX_POINTS}) + 1</span>, proposed by the Master Teacher.</div></div>
<svg viewBox="-100 0 500 300" role="img" aria-label="Radar of the four scores">{rings}
<polygon points="{shape}" fill="#2340B822" stroke="#2340B8" stroke-width="2"/>{labels}</svg></div>
{bars}
<div class="box"><b>Why this grade</b><p>{html.escape(proposal.get("rationale", ""))}</p></div>
<div class="box"><b>Next steps for the student</b><ul>{steps}</ul></div>
</body></html>"""
    path = run_dir(run_id) / "visualization report.html"
    path.write_text(page, encoding="utf-8")
    return path


# ---------------- master teacher conversation (.md) ----------------
def write_conversation(run_id: str, student_id: str, assessments: dict, discussion: list, proposal: dict,
                       decision: dict | None = None, teacher_feedback: list | None = None) -> Path:
    lines = [f"# Grading table conversation – student {student_id}", "", "## Opening assessments", ""]
    for d in DIMENSIONS:
        a = assessments.get(d, {})
        lines += [f"**{LABELS[d]} agent** – band {a.get('score')}: {a.get('band_justification', '')}", ""]
    fb = {f["round"]: f for f in teacher_feedback or []}
    rounds = sorted({t.get("round", 1) for t in discussion}) or [1]
    for r in rounds:
        lines += [f"## Round-table discussion – round {r}", ""]
        if r - 1 in fb:
            f = fb[r - 1]
            lines += [f"> **Teacher rejected {f['proposal_points']}/{MAX_POINTS} (grade {f['proposal_grade']})**: {f['feedback']}", ""]
        for t in discussion:
            if t.get("round", 1) == r:
                who = {**LABELS, "master_teacher": "Master Teacher (chair)"}.get(t["speaker"], t["speaker"])
                tag = {"present": "presents", "chair": "chairs", "debate": f"debate {t.get('debate_round', '')}"}.get(t.get("phase"), "")
                change = f", now band {t['revised_score']}" if t.get("changed_mind") else ""
                qs = "".join(f"\n  - asks {LABELS.get(q['to'], q['to'])}: {q['question']}" for q in t.get("questions", []))
                lines += [f"**{who}** ({tag}){change}: {t['comment']}{qs}", ""]
    lines += ["## Master Teacher proposal", "",
              ", ".join(f"{LABELS[d]} {proposal.get(d)}" for d in DIMENSIONS)
              + f" = **{proposal.get('total')}/{MAX_POINTS}, grade {proposal.get('grade')}**", "",
              f"Rationale: {proposal.get('rationale', '')}", "", f"Consensus notes: {proposal.get('consensus_notes', '')}", ""]
    if decision:
        if decision.get("action") != "reject":
            lines += ["## Teacher decision", "", f"{decision['action']}: final {decision['final_total']}/{MAX_POINTS}, "
                      f"grade {decision.get('final_grade')}. {decision.get('comment', '')}", ""]
    path = run_dir(run_id) / "master teacher conversation.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------- progress workbook (.xlsx) ----------------
GRADE_COLS = ["Date", "Month", "Student ID", "Topic", "Words"] + [LABELS[d] for d in DIMENSIONS] + \
             ["Total /20", "%", "Grade (1-6)", "Proposed /20", "Re-grades", "Teacher decision", "Teacher comment", "Run ID"]


def update_progress_workbook(row: dict) -> Path:
    path = DATA / "progress.xlsx"
    DATA.mkdir(exist_ok=True)
    if path.exists():
        wb = load_workbook(path)
        ws = wb["Grades"]
        header = [c.value for c in ws[1]]
        for i, col in enumerate(GRADE_COLS, start=1):  # older workbook: add missing columns in place
            if col not in header:
                ws.insert_cols(i)
                ws.cell(1, i, col).font = Font(bold=True, color="FFFFFF")
                ws.cell(1, i).fill = PatternFill("solid", fgColor="1B2340")
                header.insert(i - 1, col)
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Grades"
        ws.append(GRADE_COLS)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1B2340")
        ws.freeze_panes = "A2"
    ws.append([row.get(c) for c in GRADE_COLS])
    for i, w in enumerate([12, 9, 12, 40, 8, 10, 14, 13, 10, 10, 7, 11, 12, 10, 16, 40, 14], start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w

    # rebuild the Progress sheet: one row per student, one column per month
    if "Progress" in wb.sheetnames:
        del wb["Progress"]
    ps = wb.create_sheet("Progress")
    records = list(ws.iter_rows(min_row=2, values_only=True))
    months = sorted({r[1] for r in records if r[1]})
    students = sorted({str(r[2]) for r in records if r[2]})
    gi = GRADE_COLS.index("Grade (1-6)")
    latest = {}
    for r in records:
        latest[(str(r[2]), r[1])] = r[gi]  # last approved grade that month
    ps.append(["Student ID (grade 1-6)"] + months)
    for s in students:
        ps.append([s] + [latest.get((s, m)) for m in months])
    for c in ps[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center")
    if months and students:
        ch = LineChart()
        ch.title, ch.y_axis.title, ch.x_axis.title = "Grade (1-6) by month", "Grade", "Month"
        ch.y_axis.scaling.min, ch.y_axis.scaling.max = 1, 6
        data = Reference(ps, min_col=1, max_col=len(months) + 1, min_row=2, max_row=len(students) + 1)
        ch.add_data(data, from_rows=True, titles_from_data=True)
        ch.set_categories(Reference(ps, min_col=2, max_col=len(months) + 1, min_row=1))
        ch.width, ch.height = 22, 11
        ps.add_chart(ch, f"A{len(students) + 4}")
    wb.save(path)
    return path


# ---------------- final package (.zip) ----------------
def read_progress() -> dict:
    """Rows of the Grades sheet, for showing progress in the app before exporting the workbook."""
    path = DATA / "progress.xlsx"
    if not path.exists():
        return {"columns": GRADE_COLS, "rows": []}
    ws = load_workbook(path, read_only=True)["Grades"]
    rows = list(ws.iter_rows(values_only=True))
    return {"columns": list(rows[0]), "rows": [list(r) for r in rows[1:]]}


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
