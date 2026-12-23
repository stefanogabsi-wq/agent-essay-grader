# Install Agent Essay Grader on Windows

> **Not offered at the moment.** The double-click app is not available for download, because computers warn about it when it is opened. Use the [install steps in the README](../README.md#install-it) instead.

This guide is for teachers. You do not need to know how to code.
It takes about 10 minutes the first time. It works on Windows 10 and Windows 11.

The app is free. It runs on your own computer. Your students' essays stay on your PC.
You only pay your AI provider (for example Anthropic) for the marking you do.
Without an AI key, the app runs in demo mode: it shows how everything works with made-up scores.

There are two ways to install. Pick one.

- **Way A: the ready-made app.** Easiest. Start here.
- **Way B: the start file.** Use it if Way A does not work on your PC.

---

## Way A: the ready-made app

### 1. Download the app

1. Open the download page: https://github.com/stefanogabsi-wq/agent-essay-grader/releases/latest
2. Under **Assets**, click **Agent-Essay-Grader-Windows.zip**.
   If you do not see this file on the page, use Way B.
3. If your browser warns that the file is not commonly downloaded, click **Keep** (in Edge: **...** > **Keep**, then **Keep anyway**).

<!-- picture: the release page with the Windows zip circled -->

### 2. Unzip it

1. Open your **Downloads** folder.
2. Right-click **Agent-Essay-Grader-Windows.zip** and choose **Extract All...**
3. Choose where to put it, for example **Documents**, and click **Extract**.
   Do not open the app from inside the zip: it will not work there.

<!-- picture: the right-click menu with Extract All circled -->

### 3. Open it the first time

The app is not signed, because signing costs money every year and this app is free.
So the first time, Windows asks you to confirm. You only do this once.

1. Open the folder **Agent Essay Grader**.
2. Double-click **Agent Essay Grader** (the file with the type **Application**).
3. A blue window says **Windows protected your PC**.
4. Click **More info**.
5. Click **Run anyway**.

<!-- picture: the blue SmartScreen window with More info circled -->
<!-- picture: the same window with Run anyway circled -->

If your school manages your PC, Windows may not show **Run anyway**. Ask your IT team to allow the app, or try Way B.

### 4. Mark your first essay

1. A black window opens. Keep it open while you mark: it is the app.
2. Your browser opens by itself. This takes a few seconds. The first time, it shows the **Settings** page.
3. If Windows asks whether to allow the app on networks, click **Cancel**.
   The app talks only to your own computer and your AI provider, and its pages load their fonts from Google. It does not need this permission.
4. Add your AI key on the **Settings** page, or click **Try the demo first**.
5. Click **New exam**: enter the class, a title and the topic (type it or upload a Word file). Then click **Add an essay** and **Upload essay** (a Word file, `.docx`).
6. Type the student ID and click **Send to the examiners**.

<!-- picture: the black app window next to the marking desk in the browser -->

Tip: add the page to your favourites. The address is usually **http://localhost:8000**.
Tip: right-click **Agent Essay Grader** and choose **Show more options > Send to > Desktop (create shortcut)** to start it from your desktop.

### 5. Stop the app

Close the black window. Your work is already saved, so nothing is lost.

Next time, double-click **Agent Essay Grader** again. Your browser opens on the marking desk.

---

## Way B: the start file

Use this if Way A does not work, or if you want the newest version.
It needs an internet connection the first time.

### 1. Download the source folder

1. Open https://github.com/stefanogabsi-wq/agent-essay-grader
2. Click the green **Code** button, then **Download ZIP**.
3. In **Downloads**, right-click the zip and choose **Extract All...**, then **Extract**.
4. Open the folder **agent-essay-grader-main**.

<!-- picture: the green Code button with Download ZIP circled -->

### 2. Double-click the start file

1. Double-click **Start Essay Grader** (the file with the type **Windows Batch File**).
2. If the blue window **Windows protected your PC** appears, click **More info**, then **Run anyway**.

<!-- picture: the start file in File Explorer -->

### 3. Wait for the first start

1. A black window opens. Do not worry about the text in it.
2. The first time, it installs a free helper called **uv** and downloads what the app needs.
   This takes a few minutes.
3. Your browser opens by itself.
4. Keep the black window open while you mark.

<!-- picture: the black window with "Agent Essay Grader" at the top -->

### 4. Stop the app

Close the black window. Your work is already saved.

Next time, double-click **Start Essay Grader** again. It starts in a few seconds.

---

## Where your work is saved

- **Essays, reports, notes and progress.xlsx:** in your **Documents** folder, in **Agent Essay Grader**.
  Both ways use the same folder, so you can switch from one to the other.
- **Your AI key and settings:** in a private folder for your Windows user.
  To open it, press **Windows key + R**, type `%APPDATA%\Agent Essay Grader` and press Enter.

To make a backup, copy the folder **Documents > Agent Essay Grader** to a USB stick or your school drive.

If your Documents folder is synced with OneDrive, your students' essays are copied to OneDrive too.
Check that this is allowed at your school.

## If something goes wrong

- **Nothing happens when you double-click.** Wait 20 seconds: the first start can be slow. Then look at the black window for a message.
- **"The app cannot write to progress.xlsx."** Close the file in Excel, then click **Try again** on the essay's page.
- **Your antivirus blocks or deletes the app.** This can happen with apps that are not signed.
  Ask your IT team to allow it, or use Way B, the start file.
- **The browser shows "This site can't be reached".** Wait 10 seconds and reload the page.
- **The app says it is in demo mode.** No AI key is set. Open the **Settings** page in the app and paste your key.
- **The start file says it cannot install uv.** Check your internet connection. On a school PC, the IT team may need to allow it.
- **Still stuck?** Read the last lines in the black window: they say what went wrong.
  If you ask someone for help, copy those lines, but check them first: they can contain student IDs.
