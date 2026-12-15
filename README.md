# Agent Essay Grader

Four AI examiners mark a student essay against your marking key, one per dimension: Content, Communicative Achievement, Organisation and Language. They present their bands at a round table, a Master Teacher chairs a short debate and proposes a grade, and **you approve it, change it, or send it back** with feedback. You can watch the whole thing happen in a small pixel-art office.

It runs on your own computer, with your own Anthropic API key. Your students' work is stored only on your computer.

![The agent office: the Master Teacher chairs while the examiners argue at the round table](docs/images/office.png)

![The marking desk: the proposed grade circled in red, one row per part of the key](docs/images/desk.png)

## What you get for each essay

| | |
|---|---|
| **Essay notes** (Word) | The essay with every problem highlighted in the colour of its dimension, numbered comments and suggested fixes. |
| **Visual report** (HTML) | The grade, a chart of the four bands, and one reason per band quoted from the key. |
| **Round-table debate** | An animated replay of how the examiners argued, plus the full transcript. |
| **Audit log** | Which agent did what, and automatic checks: every quote really is in the essay, every score change is explained, no files were written before your approval. |
| **Progress** (Excel) | One row per approved essay, with a chart per student. |

![Essay notes with colour-coded corrections](docs/images/notes.png)

## Set it up

You need a computer (Mac or Windows) and, for real grading, an Anthropic API key. You can try the app without a key first: it then runs in **demo mode** (made-up scores, no AI, no cost).

### Option A: ask an AI coding agent (easiest)

Open [Claude Code](https://claude.com/claude-code), for example the Code tab of the Claude desktop app, in an empty folder, and paste this prompt:

```text
Set up and start the Agent Essay Grader for me from https://github.com/stefanogabsi-wq/agent-essay-grader
1. Clone the repository into this folder.
2. Install uv if it is missing (https://docs.astral.sh/uv/getting-started/installation/).
3. Copy .env.example to .env. Do not ask me to paste my API key into this chat: tell me to open .env
   myself, paste my Anthropic API key after ANTHROPIC_API_KEY=, and save. If I have no key yet, leave it empty (demo mode).
4. When I say the key is saved, run "uv run check_key.py" and tell me what it says (it never prints the key).
5. Start the app with "uv run office_server.py" and open http://localhost:8000 in my browser.
Explain each step in one plain sentence; I am a teacher, not a programmer.
```

The same prompt works in other coding agents (Cursor, Codex, and so on).

### Option B: three commands

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) (one line, on Mac or Windows).
2. Download this repository (green **Code** button, **Download ZIP**, then unzip it), and open a terminal in that folder.
3. Run:

```bash
cp .env.example .env        # on Windows: copy .env.example .env
uv run check_key.py         # optional: checks your key once you have pasted it into .env
uv run office_server.py     # starts the app and opens http://localhost:8000
```

The first start downloads what the app needs, which takes a minute. Stop the app with `Ctrl+C`.

### Your Anthropic API key

1. Create a key at [console.anthropic.com](https://console.anthropic.com) under **API keys**, and add a little credit under **Billing**.
2. Open the `.env` file in a text editor, paste the key after `ANTHROPIC_API_KEY=`, save, and restart the app.
3. Never share the key and never paste it into a chat. `.env` stays on your computer: the app never serves it, and it is excluded from Git.

Grading one essay makes about 16 calls to Claude (more if you send it back). Check the current prices on [anthropic.com/pricing](https://www.anthropic.com/pricing). To spend less, set `ESSAY_MODEL` in `.env` to a smaller model.

## Using it

1. **Marking desk** (http://localhost:8000): upload the topic and the essay as Word files (`.docx`; type up handwritten essays first), give a student ID, and choose the language of the feedback.
2. **The agent office** is at the top of the marking desk: watch the examiners work at their desks, then debate at the round table. When they agree, a yellow **!** appears: click it to open the essay. (http://localhost:8000/office shows the office full screen.)
3. On the essay's sheet: the proposed grade is circled in red, with one row per part of the key. Open **Look closer before you decide** to read the report, notes, debate, audit log or original essay, then **Approve**, **Change scores**, or **Send back with feedback** (the table debates again with your comments).
4. After approval, the essay is added to `data/progress.xlsx` and all files are packed into `data/packages/`.

If the topic says how long the essay must be (for example "Write 140 - 190 words"), essays below the minimum are refused before marking.

![The visual report](docs/images/report.png)

![The audit log with automatic checks](docs/images/audit.png)

## Use your own marking key

The key is in [`rubric.json`](rubric.json): a label and six band descriptors (0 to 5) for each of the four dimensions, plus one sentence about who the students are (`learner`). Edit the text to match your own key and restart the app. Keep the four `id` values (`content`, `communicative`, `organisation`, `language`), because there is one examiner for each. To keep several keys, save copies and point `RUBRIC_FILE` in `.env` at the one to use.

The default key is based on the Cambridge English B2 First writing assessment scales.

### Grade scale

Each dimension scores 0 to 5, so the total is out of 20. The grade uses the Swiss 1 to 6 scale: `grade = (points × 5 / 20) + 1`, rounded to 0.1 (so 12/20 is 4.0). To use another scale, change the function `swiss_grade` in [`rubric.py`](rubric.py).

## Privacy

- Use **student IDs, never names**, both in the app and inside the essay files.
- The topic and the essay text are sent to Anthropic's API for grading. See [Anthropic's privacy policy](https://www.anthropic.com/legal/privacy) for how API data is handled.
- Everything else (essays, notes, reports, progress, the audit log) stays in the `data/` folder on your computer and is never uploaded to GitHub.

## How it works

The app is a [LangGraph](https://github.com/langchain-ai/langgraph) workflow with a FastAPI server:

```text
intake -> 4 examiners (in parallel) -> round table (presentations + 2 debate rounds chaired by the Master Teacher)
       -> essay notes + Master Teacher's proposal -> visual report -> YOUR DECISION
          approve / change scores -> progress.xlsx -> package
          send back with feedback -> round table again
```

Every run is saved in `data/checkpoints.sqlite`, so a waiting essay survives a restart. The files are: `graph.py` (the agents), `llm.py` (calls to Claude, demo mode), `rubric.py` and `rubric.json` (the key and the grade), `documents.py` (Word, HTML, Excel and zip outputs), `office_server.py` (the web server), and `index.html`, `office.html` and `view.html` (the pages).

## Problems?

Run `uv run check_key.py` to test your key. Open an [issue](https://github.com/stefanogabsi-wq/agent-essay-grader/issues) for anything else; it is tested on macOS and should work on Windows.

## Licence

[MIT](LICENSE). Free to use and adapt for your own class.
