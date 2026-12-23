# Teacher test kit

Use this kit to run one test session with a real teacher: they set up and use the app alone while you watch. The goal is to find where a teacher who does not code gets stuck, before the app is shared widely.

Plan about 75 minutes: 5 to welcome, up to 60 for the tasks, 10 for the closing questions.

## Who to recruit

- A language teacher (German, French, Italian or English) who marks essays as part of their work.
- Someone who does not write code and has never used a terminal or command line.
- Someone who has not seen the app before and was not involved in building it.
- Ideally 3 to 5 teachers, one at a time. One session is still useful.

Tell them it takes about an hour, that you are testing the app and not them, and that there are no wrong answers.

## What to prepare

- A laptop the teacher would normally use (their own, or a clean one with the same system). The app must not be installed yet.
- An AI agent on that laptop, such as Claude Code, installed and signed in. The app is installed with it.
- A fresh AI key with a small credit limit (for example 5 francs) and a spending cap set in the provider's account. Delete the key after the session.
- A made-up essay and topic. Use `samples/sample_essay.docx` and `samples/topic.docx`, or write a new one. Never use real student work.
- A short marking key change for task 3, printed on paper (for example: "Change the Content band 5 description to: All parts of the task are fully covered.").
- This page printed, and the results table below, one copy per teacher.
- A timer, and a way to take notes. Ask before you record the screen or audio.

## What to read out

Read this word for word so every teacher hears the same thing:

> Thank you for helping. This is an app that helps teachers mark essays with AI. We are testing the app, not you. If something is hard, that is a problem with the app, and it is exactly what we need to find.
>
> I will give you some tasks on paper. Please work through them on your own, the way you would at home. I will not help you, because I want to see what happens when you are alone. If you are completely stuck, you can say "I give up on this task" and we will move on.
>
> Please think aloud while you work: say what you are looking for, what you expect to happen, and what surprises you. Everything you say helps.
>
> There is a guide at github.com/stefanogabsi-wq/agent-essay-grader. You can use it, and you can use the AI agent on this laptop. Do you have any questions before we start?

## The tasks

Hand these over on paper, one at a time. Do not explain them further.

1. **Install and start the app.** Using the guide and the AI agent on this laptop, install the app and open it in your browser.
2. **Add your AI key.** Here is an AI key. Add it to the app so it can mark essays with AI. Make sure it works.
3. **Set your marking key.** Change one description in the marking key as written on this card, and check that the app uses the new text.
4. **Mark one essay.** Class 3b wrote an exam with this topic today. Create the exam, then mark this essay for student ID `TEST-01`.
5. **Decide on the grade.** Look at the proposed grade, read at least one reason, and approve the grade or change it.
6. **Find the files.** Find the Word notes, the visual report and the Excel progress file for this essay on the computer, and open one of them.

## Rules for you

- Do not help. Do not point, hint or nod. If they ask, say "What would you do if I were not here?"
- If they are silent, prompt gently: "What are you thinking?"
- Only step in if they are stuck for more than 10 minutes on one task, or something could cost money or harm the laptop. Mark that task as "helped".
- Never type the AI key for them, and never ask them to paste it into a chat.
- Write down their exact words when they are confused.

## What to observe and note

For each task:

- **Time:** from handing over the task to when they say they are done.
- **Result:** done alone, done with help, or gave up.
- **Where they got stuck:** the screen or step, and what they tried.
- **Words they did not understand:** any term they asked about, misread or skipped (for example "terminal", "uv", ".env", "API key", "rubric", "band").
- **Surprises:** anything they expected to happen that did not.
- **Errors:** any error message, copied exactly.

## Closing questions

Ask these after the tasks:

1. What was the hardest part?
2. Was there a word or a screen you did not understand?
3. Do you trust the proposed grade? Why or why not?
4. Would you use this for your own marking? What would stop you?
5. Would your school allow it? Who would you ask?
6. On a scale of 1 to 5, how easy was it to set up? And to use once set up?

## Results table

Copy one table per teacher.

Teacher: `T__`  Date: ______  Laptop and system: ______  Language taught: ______

| Task | Time (min) | Alone / helped / gave up | Where stuck | Words not understood | Notes |
|---|---|---|---|---|---|
| 1. Install and start | | | | | |
| 2. Add AI key | | | | | |
| 3. Set marking key | | | | | |
| 4. Mark one essay | | | | | |
| 5. Approve or change | | | | | |
| 6. Find the files | | | | | |

Setup ease (1 to 5): ___  Use ease (1 to 5): ___  Would use it: yes / maybe / no

Top three problems:

1.
2.
3.

## What counts as a pass

The session passes when all of these are true:

- Tasks 4, 5 and 6 are done alone.
- Tasks 1 to 3 are done alone or with at most one hint in total.
- Setup (tasks 1 to 3) takes 30 minutes or less.
- Marking one essay and approving it (tasks 4 and 5) takes 10 minutes or less, not counting the time the AI takes to mark.
- The teacher can explain in their own words where the files are and that they stay on the computer.
- The teacher rates ease of use at 4 or 5.

The app is ready to share when at least three quarters of the teachers pass, and every problem seen by two or more teachers is fixed or has a plan.

## After the session

- Delete the test AI key in the provider's account and check what it cost.
- In the app, open **Settings** and click **Remove the saved key**. Then delete **Documents > Agent Essay Grader** and the folder the app was installed in, if the laptop is not yours.
- Within a day, write each problem down as an issue, with the teacher's exact words and the task number.
