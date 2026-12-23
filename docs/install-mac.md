# Install Agent Essay Grader on a Mac

> **Not offered at the moment.** The double-click app is not available for download, because computers warn about it when it is opened. Use the [install steps in the README](../README.md#install-it) instead.

This guide is for teachers. You do not need to know how to code.
It takes about 10 minutes the first time.

The app is free. It runs on your own computer. Your students' essays stay on your Mac.
You only pay your AI provider (for example Anthropic) for the marking you do.
Without an AI key, the app runs in demo mode: it shows how everything works with made-up scores.

There are two ways to install. Pick one.

- **Way A: the ready-made app.** Easiest. Start here.
- **Way B: the start file.** Use it if Way A does not work on your Mac.

---

## Way A: the ready-made app

### 1. Download the app

1. Open the download page: https://github.com/stefanogabsi-wq/agent-essay-grader/releases/latest
2. Under **Assets**, click **Agent-Essay-Grader-macOS.zip**.
   Is your Mac from 2020 or earlier? Click the Apple menu, then **About This Mac**. If it says **Intel**, take **Agent-Essay-Grader-macOS-Intel.zip** instead.
   If you do not see this file on the page, use Way B.
3. Wait until the download is finished.

<!-- picture: the release page with the macOS zip circled -->

### 2. Unzip it and move it to Applications

1. Open your **Downloads** folder.
2. Double-click the zip file. A new item appears: **Agent Essay Grader**.
3. Drag **Agent Essay Grader** into your **Applications** folder.

<!-- picture: dragging the app icon onto Applications in the Finder sidebar -->

### 3. Open it the first time

The app is not signed by Apple, because signing costs money every year and this app is free.
So the first time, your Mac asks you to confirm. You only do this once.

1. Open your **Applications** folder.
2. Double-click **Agent Essay Grader**.
3. Your Mac says it cannot check the app. Click **Done** (or **OK**). Do not click **Move to Bin**.

<!-- picture: the warning "Apple could not verify Agent Essay Grader is free of malware" -->

4. Open the **Apple menu** (top left) and choose **System Settings**.
5. Click **Privacy & Security** in the list on the left.
6. Scroll down to **Security**. You see a line about **Agent Essay Grader**.
7. Click **Open Anyway**.
8. Type your Mac password (or use Touch ID) if asked.
9. Click **Open Anyway** once more.

<!-- picture: Privacy & Security with the Open Anyway button circled -->

On older Macs (macOS 14 Sonoma or earlier) there is a shorter way:
right-click (or Control-click) the app, choose **Open**, then click **Open** again.

<!-- picture: the right-click menu with Open highlighted -->

### 4. Mark your first essay

1. Your browser opens by itself. This takes a few seconds. The first time, it shows the **Settings** page.
2. Add your AI key there, or click **Try the demo first**.
3. Click **New exam**: enter the class, a title and the topic (type it or upload a Word file). Then click **Add an essay** and **Upload essay** (a Word file, `.docx`).
4. Type the student ID and click **Send to the examiners**.

If your Mac asks whether **Agent Essay Grader** may access files in your Documents folder, click **Allow**. The app saves your work there.

<!-- picture: the marking desk in the browser -->

Tip: add the page to your bookmarks. The address is usually **http://localhost:8000**.

### 5. Next time

1. Double-click **Agent Essay Grader** in Applications (or in the Dock).
2. Your browser opens on the marking desk.

If the browser does not open (for example because the app was already running), open your bookmark,
or type **http://localhost:8000** in the browser.

### 6. Stop the app

1. In the app, open **Settings** and scroll to **Help and stopping**.
2. Click **Quit the app**, then close the browser tab.

If the page does not answer, press **Option + Command + Esc**, choose **Agent Essay Grader**, and click **Force Quit**.
Your work is already saved, so nothing is lost.

---

## Way B: the start file

Use this if Way A does not work, or if you want the newest version.
It needs an internet connection the first time.

### 1. Download the source folder

1. Open https://github.com/stefanogabsi-wq/agent-essay-grader
2. Click the green **Code** button, then **Download ZIP**.
3. In **Downloads**, double-click the zip. A folder **agent-essay-grader-main** appears.
4. Move this folder to **Documents** (or anywhere you like).

<!-- picture: the green Code button with Download ZIP circled -->

### 2. Double-click the start file

1. Open the folder.
2. Double-click **Start Essay Grader.command**.
3. Your Mac asks you to confirm, because the file comes from the internet.
   Do the same as in Way A, step 3: **Done**, then **System Settings > Privacy & Security > Open Anyway**.
   On older Macs: right-click the file, choose **Open**, then **Open**.

<!-- picture: the start file in the Finder -->

### 3. Wait for the first start

1. A Terminal window opens. Do not worry about the text in it.
2. The first time, it installs a free helper called **uv** and downloads what the app needs.
   This takes a few minutes.
3. If your Mac asks whether **Terminal** may access files in your Documents folder, click **Allow**. The app saves your work there.
4. Your browser opens by itself.
5. Keep the Terminal window open while you mark.

<!-- picture: the Terminal window with "Agent Essay Grader" at the top -->

### 4. Stop the app

Close the Terminal window (or press **Control + C** in it). Your work is already saved.

Next time, double-click **Start Essay Grader.command** again. It starts in a few seconds.

---

## Where your work is saved

- **Essays, reports, notes and progress.xlsx:** in your **Documents** folder, in **Agent Essay Grader**.
  Both ways use the same folder, so you can switch from one to the other.
- **Your AI key and settings:** in a private folder that only your user can read:
  *your home folder* > **Library** > **Application Support** > **Agent Essay Grader**.

To make a backup, copy the folder **Documents > Agent Essay Grader** to a USB stick or your school drive.

If your Documents folder is synced with iCloud Drive, your students' essays are copied to iCloud too.
Check that this is allowed at your school.

## If something goes wrong

- **Nothing happens when you open the app, or it says it cannot write to a folder.** Open **System Settings > Privacy & Security > Files and Folders**
  and turn on **Documents Folder** for **Agent Essay Grader** (or **Terminal**, if you use the start file). Then open the app again.
- **"The app cannot write to progress.xlsx."** Close the file in Excel, then click **Try again** on the essay's page.
- **"Agent Essay Grader is damaged and can't be opened."**
  This can happen with downloaded apps that are not signed. Open the app **Terminal**, type this line, and press Return:
  `xattr -dr com.apple.quarantine "/Applications/Agent Essay Grader.app"`
  Then double-click the app again.
- **The start file opens in a text editor instead of running.**
  Open the app **Terminal**, type `bash ` (with a space), drag **Start Essay Grader.command** into the window, and press Return.
- **The browser shows "This site can't be reached".** Wait 10 seconds and reload the page. The first start can be slow.
- **The app says it is in demo mode.** No AI key is set. Open the **Settings** page in the app and paste your key.
- **The app does not open on an older Mac.** If **About This Mac** says **Intel**, download **Agent-Essay-Grader-macOS-Intel.zip**. If that does not open either, use Way B, the start file.
- **Still stuck?** Look at the file **app.log** in *Library > Application Support > Agent Essay Grader*.
  It lists what the app did. If you ask someone for help, check it first: it can contain student IDs.
