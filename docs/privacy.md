# Privacy and school use

A two-minute read for teachers and school heads. It explains what the Agent Essay Grader sends to an AI provider, what stays on your computer, and what to check with your school before you mark real student work.

This page is information, not legal advice. Your school and your canton decide what is allowed.

## The short version

- The app runs on your own computer. The app never uploads the files it makes.
- To mark an essay, it sends the essay text and the task to the AI provider you chose, using your own account.
- Use a student ID such as `3B-07` instead of a name, and remove names from the essay before you upload it.
- Ask your school before you use real student work.

## What is sent to the AI provider

Each time you mark an essay, the app sends:

- the essay text
- the topic or task you set
- your marking key: the descriptions of the bands and the sentence about who the writers are (do not name your school or class in it)
- your written comments, if you send a grade back with feedback

The student ID is used on your computer to name files and rows. It is not part of the text sent to the AI. Even so, use IDs and never names, so that nothing identifies a student if a name slips into the essay.

The app sends the AI provider nothing else: no files from your computer, no grades from earlier essays, no information about you beyond what your AI account already holds.

In demo mode (no key), no essay, topic or grade is sent anywhere.

The pages of the app load their fonts from Google, so Google sees your internet address when you open a page, but no essay text. This also happens in demo mode. The reports and Word files do not load anything from the internet.

## What stays on your computer

Everything the app produces is saved in your Documents folder, in **Agent Essay Grader**:

- the uploaded essays and the original files
- the Word notes, the visual reports and the debate transcripts
- the grades and the Excel progress file
- the saved runs that let a waiting essay survive a restart

If your Documents folder is synced with iCloud or OneDrive, these files are copied there too. Check that your school allows this.

The app itself does not upload these files, back them up or share them. You are responsible for them like any other file with student work: keep your computer locked, and delete files you no longer need.

## Where the text goes, by provider

You choose one provider and pay it directly. The table shows the default for paid API use. Providers change their terms, so check the linked page before you start, and again from time to time.

| Provider | Where it is processed | Used to train their AI? | How long they keep it |
|---|---|---|---|
| Anthropic (Claude) | United States | No, not by default for API use ([source](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training)) | Deleted within 30 days, longer only if flagged for misuse or required by law ([source](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)) |
| OpenAI | United States by default. Data residency in Europe is offered to some business customers; check the current policy | No, not by default for API use ([source](https://openai.com/business-data/)) | Abuse monitoring logs kept up to 30 days by default ([source](https://developers.openai.com/api/docs/guides/your-data)) |
| Google (Gemini API) | Google may store it briefly in any country where it has facilities ([source](https://aistudio.google.com/docs/terms)) | Paid use: no. Free use: yes, and people may read it. Google's terms say users in Switzerland must use the paid service | Logged "for a limited period" to detect misuse; check the current policy |
| Mistral AI | European Union (France-based company, servers in Europe) ([source](https://help.mistral.ai/en/articles/156206-when-using-mistral-ai-s-api-where-is-my-data-stored)) | Check the current policy. You can switch it off under Privacy in the [admin panel](https://admin.mistral.ai) ([source](https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training)) | Check the current policy. Zero retention is available on request ([source](https://docs.mistral.ai/admin/monitor-comply/zero-data-retention)) |
| Azure OpenAI (Microsoft) | The region your school chooses, for example Switzerland North or Switzerland West, if you pick a standard (not "Global" or "Data zone") deployment ([source](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy)) | No ([source](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/openai/data-privacy)) | Flagged text may be stored for review in the same region; check the current policy ([source](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/concepts/abuse-monitoring)) |

What this means in practice:

- If your school needs data to stay in Switzerland, Azure OpenAI in a Swiss region is the closest fit, and your school's IT usually sets it up.
- If your school needs data to stay in Europe, Mistral is the simplest option.
- Never use a free plan (such as Google's free tier) for student work: free plans may use what you send to improve their AI.

## Swiss law and school rules

Since 1 September 2023 the revised Federal Act on Data Protection (FADP, in German nDSG or revDSG, in French nLPD) applies in Switzerland. The Federal Data Protection Commissioner says it applies directly to AI tools ([source](https://www.edoeb.admin.ch/en/ai-and-data-protection)).

Public schools are mostly covered by cantonal data protection law and by the rules of your canton's education department. Many cantons and schools have their own guidance on AI tools and on sending student data abroad.

So before you mark real student work:

1. Ask your school head or your school's data protection contact whether this kind of tool is allowed.
2. Replace names with student IDs, and keep the list that links IDs to names somewhere else, not in the app.
3. Remove names, class names, school names and other personal details from the essay text before you upload it.
4. Try the app first with made-up essays or in demo mode.
5. Tell your students, in the way your school expects, that an AI helps you mark and that you make the final decision.

The app proposes a grade. You read it, change it if needed, and approve it. The grade is yours.

## Questions to ask your school

- May I use an AI service to help mark student writing? Is there a list of approved tools or providers?
- Is it allowed to send anonymised student text to a provider in the United States, or must it stay in Switzerland or Europe?
- Does the school already have an agreement with a provider, for example Microsoft (Azure OpenAI)?
- Do students or parents need to be informed, or to agree?
- How long may I keep marked essays and grade files on my computer, and how should I delete them?
- Who do I contact if something goes wrong, for example if a name was sent by mistake?

## Questions or problems

Open an [issue](https://github.com/stefanogabsi-wq/agent-essay-grader/issues). Issues are public: never include a student's name, an essay or your key.
