"""Classes and exams in demo mode: create, submit, move, delete, averages. No network; everything in a temporary folder.

    uv run python -m unittest tests.test_exams -v
"""
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest import mock

from openpyxl import load_workbook

from tests import test_flow
from tests.test_flow import BANDS, ESSAY, documents, rubric, srv

EXAM = {"class_name": "3b", "title": "Letter of complaint", "date": "2027-01-12", "topic": "Write a letter.", "key": "active"}


class ExamTest(test_flow.FlowTest):
    def exam(self, **kw):
        r = self.c.post("/api/exams", json={**EXAM, **kw})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def send(self, exam_id, sid="S-001", band=None):
        r = self.c.post("/api/submit", data={"exam_id": exam_id, "student_id": sid, "essay": ESSAY})
        self.assertEqual(r.status_code, 200, r.text)
        rid = r.json()["run_id"]
        self.wait(rid, "waiting")
        if band is not None:
            self.decide(rid, action="override", scores={d: band for d in BANDS})
            self.wait(rid, "done")
        return rid

    def book(self):
        return load_workbook(self.data / "progress.xlsx")

    def sheet(self, name):
        return [list(r) for r in self.book()[name].iter_rows(values_only=True)]

    def test_exam_is_checked(self):
        for bad, text in (({"class_name": " "}, "class"), ({"topic": ""}, "topic"), ({"date": "12.1.2027"}, "valid date"),
                          ({"title": "x" * 200}, "too long"), ({"key": "exam:nope"}, "not found"), ({"key": "template:../x"}, "ready key")):
            r = self.c.post("/api/exams", json={**EXAM, **bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn(text, r.json()["detail"])
        self.exam()
        self.assertEqual(self.c.post("/api/exams", json={**EXAM, "class_name": "3B"}).status_code, 400)  # the same exam twice
        self.assertEqual(self.exam(class_name="3B", title="Other")["class_name"], "3b")
        self.assertEqual(self.c.post("/api/submit", data={"exam_id": "nope", "student_id": "S", "essay": ESSAY}).status_code, 404)

    def test_exam_gives_topic_and_key(self):
        ids = [k["id"] for k in self.c.get("/api/exams").json()["keys"]]
        self.assertIn("template:de", ids)
        e = self.exam(key="template:de")
        rid = self.send(e["id"])
        self.assertEqual((srv.runs[rid]["topic"], srv.runs[rid]["key"]["name"]), (EXAM["topic"], e["key_name"]))
        self.assertNotEqual(e["key_name"], rubric.load_key()["name"])
        self.assertNotIn("key", self.c.get("/api/exams").json()["exams"][0])  # not the whole text
        other = self.exam(title="Second", key=f"exam:{e['id']}")
        self.assertEqual(other["key_name"], e["key_name"])
        # a new key or topic is for the next essay only
        r = self.c.put(f"/api/exams/{e['id']}", json={**EXAM, "topic": "New topic", "key": "active"})
        self.assertEqual(r.json()["key_name"], rubric.load_key()["name"])
        self.assertEqual((srv.runs[rid]["topic"], srv.runs[rid]["key"]["name"]), (EXAM["topic"], e["key_name"]))

    def test_class_sheet_has_exams_and_average(self):
        a, b = self.exam(), self.exam(title="Pets: yes/no?", date="2027-01-28")  # same month
        self.send(a["id"], "S-001", 3)
        self.send(a["id"], "S-002", 5)
        self.send(b["id"], "S-001", 4)
        self.send(self.exam(class_name="4a")["id"], "S-001", 1)
        self.assertEqual(self.sheet("3b"), [
            [documents.SHEET_MARK, "Letter of complaint (2027-01-12)", "Pets: yes/no? (2027-01-28)"],
            ["S-001", 4, 5], ["S-002", 6, None], ["Class average", 5, 5]])
        self.assertEqual(self.sheet("4a")[1], ["S-001", 2])  # S-001 of another class is another student
        self.send(a["id"], "S-001", 5)  # sent again: the grade approved last counts
        self.assertEqual(self.sheet("3b")[1], ["S-001", 6, 5])
        self.assertEqual(len(self.sheet("Grades")), 6)

    def test_rename_and_move_reach_excel(self):
        a, b = self.exam(), self.exam(class_name="4a")
        rid, waiting = self.send(a["id"], "S-001", 3), self.send(a["id"], "S-002")
        self.assertEqual(self.c.put(f"/api/exams/{a['id']}", json={**EXAM, "title": "=Complaint", "key": ""}).status_code, 200)
        self.assertEqual(self.sheet("3b")[0][1], "=Complaint (2027-01-12)")
        ws = self.book()["Grades"]
        self.assertEqual({h.value: c for h, c in zip(ws[1], ws[2])}["Exam"].data_type, "s")
        for i in (rid, waiting):
            self.assertEqual(self.c.post(f"/api/runs/{i}/move", json={"exam_id": b["id"]}).json()["exam_id"], b["id"])
        self.assertNotIn("3b", self.book().sheetnames)
        self.decide(waiting, action="approve")  # moved while it waited: the row gets the new exam
        self.wait(waiting, "done")
        self.assertEqual([r[0] for r in self.sheet("4a")][1:], ["S-001", "S-002", "Class average"])
        self.assertEqual(self.c.post(f"/api/runs/{rid}/move", json={"exam_id": "nope"}).status_code, 404)
        self.assertEqual(self.c.delete(f"/api/exams/{b['id']}").status_code, 409)
        self.assertEqual(self.c.delete(f"/api/exams/{a['id']}").status_code, 200)

    def test_delete_leaves_nothing(self):
        e = self.exam()
        rid, keep = self.send(e["id"], "S-001", 3), self.send(e["id"], "S-002", 4)
        package = self.data / "packages" / srv.runs[rid]["files"]["package"].split("/")[-1]
        self.assertTrue(package.is_file())
        self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 200)
        self.assertFalse(package.exists() or (self.data / "runs" / rid).exists())
        self.assertNotIn(rid, json.loads((self.data / "runs.json").read_text()))
        self.assertEqual([r[0] for r in self.sheet("3b")][1:], ["S-002", "Class average"])
        db = sqlite3.connect(self.data / "checkpoints.sqlite")
        self.assertEqual([t for (t,) in db.execute("select distinct thread_id from checkpoints union select thread_id from writes")], [keep])
        db.close()
        self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 404)
        self.assertEqual(self.c.get(f"/api/runs/{keep}/detail").status_code, 200)

    def test_excel_open_changes_nothing(self):
        a, b = self.exam(), self.exam(class_name="4a")
        rid = self.send(a["id"], "S-001", 3)
        with mock.patch.object(documents, "load_workbook", side_effect=PermissionError(13, "x")):
            for r in (self.c.delete(f"/api/runs/{rid}"), self.c.post(f"/api/runs/{rid}/move", json={"exam_id": b["id"]}),
                      self.c.put(f"/api/exams/{a['id']}", json={**EXAM, "title": "New", "key": ""})):
                self.assertEqual(r.status_code, 409)
                self.assertIn("Close it in Excel", r.json()["detail"])
        self.assertEqual(srv.runs[rid]["exam_id"], a["id"])
        self.assertTrue((self.data / "runs" / rid / "essay notes.docx").is_file())
        self.assertEqual({e["title"] for e in self.c.get("/api/exams").json()["exams"]}, {"Letter of complaint"})

    def test_marking_blocks_changes(self):
        a = self.exam()
        rid = self.send(a["id"])
        srv.runs[rid]["status"] = "running"
        self.assertEqual(self.c.delete(f"/api/runs/{rid}").status_code, 409)
        self.assertEqual(self.c.post(f"/api/runs/{rid}/move", json={"exam_id": a["id"]}).status_code, 409)
        self.assertEqual(self.c.put(f"/api/exams/{a['id']}", json={**EXAM, "title": "New"}).status_code, 409)

    def test_old_workbook_and_own_sheets_survive(self):
        rid = self.submit("S-9")  # no exam
        self.decide(rid, action="override", scores=BANDS)
        self.wait(rid, "done")
        wb = self.book()
        g = wb["Grades"]
        g.delete_cols(g.max_column - 2, 3)  # as written before exams existed
        wb["Earlier essays"].title = "Progress"
        wb.create_sheet("My notes")["A1"] = "keep me"
        wb.copy_worksheet(wb["Progress"]).title = "3b (2)"  # a copy made in Excel
        wb.save(self.data / "progress.xlsx")
        self.send(self.exam()["id"], "S-001", 4)
        self.assertEqual(self.book().sheetnames, ["Grades", "My notes", "3b (2)", "3b", "Earlier essays"])
        rows = self.sheet("Grades")
        self.assertEqual(rows[0][-3:], ["Class", "Exam", "Exam date"])
        self.assertEqual((rows[1][-3:], rows[2][-3:]), ([None] * 3, ["3b", "Letter of complaint", "2027-01-12"]))
        self.assertEqual(self.sheet("Earlier essays")[1], ["S-9", 3])

    def test_a_new_install_uses_no_foreign_key(self):
        import os
        import runpy
        launcher = SimpleNamespace(**runpy.run_path(str(srv.HERE / "packaging" / "launcher.py")))
        env = {"ANTHROPIC_AUTH_TOKEN": "x", "ANTHROPIC_BASE_URL": "x", "OPENAI_API_KEY": "x", "PATH_TEST": "y"}
        with mock.patch.dict(os.environ, env):
            launcher.forget_other_keys()
            self.assertEqual([k for k in env if k in os.environ], ["PATH_TEST"])

    def test_sheet_names(self):
        used = {"grades"}
        self.assertEqual([documents._sheet_name(n, used) for n in ("Grades", "3a/b [x]", "x" * 40, "x" * 41, "'", "History")],
                         ["Grades 2", "3a-b -x-", "x" * 31, "x" * 27 + " 2", "Class", "History 2"])


# only the helpers are wanted here, not the flow tests a second time
for _n in [n for n in dir(test_flow.FlowTest) if n.startswith("test_")]:
    setattr(ExamTest, _n, None)

if __name__ == "__main__":
    unittest.main()
