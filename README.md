<img src="static/logo.svg" width="72" alt="Agent Essay Grader logo: an open book with a red pen">

# Agent Essay Grader

Four AI examiners mark a student essay against your marking key, one per part of the key. In the key that comes with the app, the parts are Content, Communicative Achievement, Organisation and Language. The examiners present their bands at a round table, a Master Teacher chairs a short debate and proposes a grade, and **you approve it, change it, or send it back** with feedback. You can watch the whole thing happen in a small pixel-art office.

The app is free and runs on your own computer. To mark real essays it needs an AI provider, which you choose and pay directly: Anthropic (Claude), OpenAI (GPT), Google (Gemini), Mistral or Microsoft Azure OpenAI. Without a key it runs in **demo mode**, with made-up scores, no AI and no cost.

![The agent office: the Master Teacher chairs while the examiners argue at the round table](docs/images/office.png)

![The marking desk: classes and exams on the left, the proposed grade and one row per part of the key](docs/images/desk.png)

The pictures of the marking desk, notes, report and audit log on this page come from demo mode with the sample essay.

## What you get for each essay

| | |
|---|---|
| **Essay notes** (Word) | The essay with every problem highlighted in the colour of its part of the key, numbered comments and suggested fixes. |
| **Visual report** (HTML) | The proposed grade, a chart of the four bands, and one reason per band quoted from the key. After your decision it shows the approved grade. |
| **Round-table debate** | An animated replay of how the examiners argued, plus the full transcript. |
| **Audit log** | Which agent did what, and automatic checks: every quote really is in the essay, every score change is explained, and nothing was added to your Excel file or packed before your approval. |
| **Progress** (Excel) | One row per approved essay, and one sheet per class: a column per exam, the class average, and a chart with a line for each student. |

![Essay notes with colour-coded corrections](docs/images/notes.png)

## Install it

You do not need to know how to code. Follow the guide for your computer:

- [Install on a Mac](docs/install-mac.md)
- [Install on Windows](docs/install-windows.md)

Each guide shows two ways. Both start with a double-click:

- **The ready-made app** (easiest): download it from the [releases page](https://github.com/stefanogabsi-wq/agent-essay-grader/releases/latest), unzip it and open it.
- **The start file**: click the green **Code** button on this page, then **Download ZIP**, unzip it and double-click **Start Essay Grader**. Use this if the releases page has no download for you yet, or if the ready-made app does not open.

The first time, your computer warns you that it does not know the app, because the app is not signed by Apple or Microsoft. The guides show what to click.

Your essays, notes, reports and grades are saved in the folder **Agent Essay Grader** inside your **Documents** folder.

### If you get stuck: ask your AI agent

If you use an AI agent that can work on your computer, such as [Claude Code](https://claude.com/claude-code), Cursor or Codex, open it in an empty folder and paste this:

```text
Set up and start the Agent Essay Grader for me from https://github.com/stefanogabsi-wq/agent-essay-grader
1. Clone the repository into this folder.
2. Install uv if it is missing (https://docs.astral.sh/uv/getting-started/installation/).
3. In the repository folder, run "uv run --no-dev python packaging/launcher.py" in the background and keep it running.
   It opens the app in my browser. If the browser does not open, give me the address it prints.
4. Do not ask me to paste my AI key into this chat, and do not open the file it is saved in. Tell me to open
   Settings in the app, choose my AI provider, paste my key there and press "Test the key".
   If I have no key yet, tell me I can try demo mode.
Explain each step in one plain sentence; I am a teacher, not a programmer.
```

## Choose your AI provider and add your key

A key is a long code from your provider's website. It lets the app use your account there. The first time you start the app, it opens **Settings**, where you do all of this:

1. **Choose your provider.** Ask your school first: it may already use one, or have rules about where student work may be sent. [Privacy and school use](docs/privacy.md) compares the five.
2. **Choose the model.** **Best quality** uses the provider's stronger, more expensive model; **Lower cost** uses a cheaper one. For both, the page shows an estimated cost per essay and per class of 25.
3. **Get a key.** The **Get a key** link opens your provider's website. Create a key there and set up payment. Do not use a free plan for student work: it may use what you send to improve its AI.
4. **Paste the key** and press **Test the key**. The test makes one tiny call, which costs a fraction of a cent.
5. **Save settings.** The next essay uses them.

With Microsoft Azure OpenAI, your school's IT team gives you the key and three other values to fill in. Your school's contract sets the model and the price, so the app shows no estimate.

**About the cost.** The amounts in Settings are estimates in US dollars, based on the prices the providers published on the date shown there. Marking one essay takes about 16 calls to the AI. Long essays, and essays you send back to the table, cost more. Your provider's bill is what counts, so set a spending limit on its website if it offers one.

**Keep your key to yourself.** Never paste it into a chat or an email. The app saves it on your computer and never shows it again.

## Using it

1. **New exam** (the app is usually at http://localhost:8000): enter the class, a title, the date and the topic once, and choose the marking key. The exam appears under its class on the left.
2. **Add an essay**: open the exam, upload the essay as a Word file (`.docx`; type up handwritten essays first), type a student ID, and choose the language of the feedback (it can differ from the language of the essay). Every essay of an exam gets the same topic and the same key.
3. **The agent office** is at the top of the marking desk: watch the examiners work at their desks, then debate at the round table. When they agree, a yellow **!** appears: click it to open the essay. **Open full screen** shows the office on its own page.
4. On the essay's sheet: the proposed grade is circled in red, with one row per part of the key. Open **Look closer before you decide** to read the report, notes, debate, audit log or original essay, then **Approve**, **Change scores**, or **Send back with feedback** (the table debates again with your comments).
5. After approval, the grade is added to `progress.xlsx` and the essay, the notes, the report and the debate are packed into one zip in `packages`. Both are in **Documents**, in **Agent Essay Grader**.

Open an exam to see its **grade list** with the class average. **Progress** shows each class from exam to exam. At the bottom of an essay you can **move** it to another exam or **delete** it. Deleting also removes its files and its grade from the Excel file, and cannot be undone. If a student has two essays in one exam, the grade you approve last counts.

If the topic says how long the essay must be (for example "Write 140 - 190 words"), the app does not accept essays below the minimum. Write the length as a range, for example "180 - 250 words". Other wordings may not be recognised.

![The visual report](docs/images/report.png)

![The audit log with automatic checks](docs/images/audit.png)

## Use your own marking key

Open **Marking key** in the app. You can start from a ready key for German, French, Italian or English, then change it to match your school. The ready keys are starting points, not official keys.

- **The four parts:** the name of each part, what its examiner looks at, and what each band from 0 to 5 means. There are always four parts, because there is one examiner for each.
- **The writers:** one sentence about who your students are, which the examiners read before every essay.
- **Weights:** how much each part counts in the grade.
- **Rounding:** to the nearest half, to the nearest quarter, or to one decimal.

Press **Save the key**, then choose it when you create an exam. Each exam keeps its own copy, so later changes never touch it; to give an exam another key, use **Edit exam**. Essays you have already sent keep the key they were marked with. **Go back to the default key** removes your changes from this page.

The default key is based on the Cambridge English B2 First writing assessment scales.

### How the grade is worked out

Each part scores 0 to 5, so the total is out of 20. The app turns it into a Swiss grade from 1 to 6:

- If all parts count the same: `grade = (points × 5 / 20) + 1`, so 12 of 20 points is a 4.
- If you set your own weights: `grade = 1 + 5 × weighted score`, where the weighted score goes from 0% to 100%.

The result is then rounded the way you chose. The default is the nearest half, so 17 of 20 points (5.25) becomes 5.5.

## Choose your language

There are two separate settings:

- **The app itself:** English, German, French or Italian. Choose it in the menu at the side of the page, or in **Settings**.
- **The feedback on an essay:** choose it each time you send an essay. You can also type a language that is not in the list. The headings in the Word notes, the report and the debate file follow it for English, German, French and Italian; for other languages they use the language of the app. The column names in the Excel file are always in English.

The words of your marking key are not translated: the examiners read them exactly as you wrote them.

## Privacy

- Use **student IDs, never names**, and remove names from the essay before you upload it.
- To mark an essay, the app sends the essay text, the topic, your marking key and any feedback you write to the table to the AI provider you chose. In demo mode it sends no essay to anyone.
- The pages of the app load their fonts from Google, so Google sees your internet address when you open a page, but no essay text.
- All the files stay on your computer. If your Documents folder is synced with iCloud or OneDrive, they are copied there too.

Before you mark real student work, read [Privacy and school use](docs/privacy.md). It explains where each provider processes the text, how long they keep it, and what to ask your school.

## Help

- **Something does not work?** Look at the end of the install guide for [Mac](docs/install-mac.md#if-something-goes-wrong) or [Windows](docs/install-windows.md#if-something-goes-wrong). If the AI does not answer, press **Test the key** in **Settings**: it says what is wrong.
- **Still stuck?** Open an [issue](https://github.com/stefanogabsi-wq/agent-essay-grader/issues). Issues are public. Never send your key, a student's name or a real essay.

## For developers

Run it from the source with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv run office_server.py     # starts the app and opens http://localhost:8000
uv run check_key.py         # optional: tests the key in .env with one tiny call, without printing it
```

Started this way, the app keeps its files in `data/` and its settings in `.env`, both inside the repository folder and both ignored by Git. (The ready-made app and the start file use your Documents folder and a private settings folder instead.) The settings page writes `.env` for you; [`.env.example`](.env.example) lists every setting. Set `ESSAY_DEMO=1` to force demo mode.

The app is a [LangGraph](https://github.com/langchain-ai/langgraph) workflow with a FastAPI server:

```text
intake -> 4 examiners (in parallel) -> round table (presentations + 2 debate rounds chaired by the Master Teacher)
       -> essay notes + Master Teacher's proposal -> visual report -> YOUR DECISION
          approve / change scores -> progress.xlsx -> package
          send back with feedback -> round table again
```

Every run is saved in `checkpoints.sqlite`, so an essay waiting for your decision survives a restart.

| Files | What they do |
|---|---|
| `graph.py` | The agents and the order they work in |
| `llm.py`, `providers.py` | Calls to the AI, the five providers, cost estimates, demo mode |
| `api_settings.py`, `settings_store.py` | The settings and where they are saved |
| `rubric.py`, `api_key.py`, `rubric.json`, `keys/` | The marking key, the ready keys and the grade. To use another grade scale, change `grade_for` in `rubric.py` |
| `documents.py` | The Word, HTML, Excel and zip files |
| `office_server.py` | The web server |
| `index.html`, `office.html`, `view.html`, `settings.html`, `key.html`, `static/i18n/` | The pages and their translations |
| `packaging/` | The launcher and the ready-made apps ([notes for maintainers](packaging/README.md)) |

## Licence

[MIT](LICENSE). Free to use, change and share.
