# Phase 6 hands-on checklist

Work through this on the test PC, top to bottom. Tick a box when the app does what the
"Expect" line says. When something doesn't, write what happened in **Notes** at the end of
that section (what you clicked, what you saw, a screenshot if you can) and keep going.

**Before you start**
- Use a fresh test account each time, with an `@omnifront.test` email (e.g. `tester1@omnifront.test`).
- Have ready: one small text-based PDF (a few pages), one `.txt` or `.md` file, one scanned
  (image-only) PDF if you have one, and one file over 25 MB.
- Keep the backend window visible: errors show there too.

**Start the app** (two terminals, in `D:\Sahim\OmniFront`)
```
backend/.venv/Scripts/python backend/run.py     # backend, http://127.0.0.1:8000
npm run dev                                      # app, http://localhost:5173
```

Tester: ____________  Date: ____________  Low-tier model: `ministral-3:3b`

---

## 1. Fresh install

Do this once, in a new folder, to prove the README/CLAUDE.md steps work from nothing.

- [ ] `git clone` the repo into a new folder and check out the branch under test.
- [ ] Follow the setup commands in CLAUDE.md (venv, `pip install`, `npm install`).
      **Expect:** no errors.
- [ ] Copy `rag_index.sqlite` into `backend/data/`.
- [ ] Start backend and app. **Expect:** the login page opens at http://localhost:5173.
- [ ] Start the backend **without** `rag_index.sqlite`, sign in and ask a question.
      **Expect:** "The paper index is missing. Reinstall OmniFront or rebuild the index."
      (then put the file back).

Notes:

---

## 2. Sign up, log in, log out

- [ ] Sign up with a new `@omnifront.test` email and a 6+ character password.
      **Expect:** you land in the app, logged in.
- [ ] Sign up again with the **same email**. **Expect:** "An account with this email already exists."
- [ ] Sign up with a 5-character password. **Expect:** "Password must be at least 6 characters."
- [ ] Sign up with an email like `abc`. **Expect:** "Enter a valid email address."
- [ ] Log out (Log out button). **Expect:** back on the login page.
- [ ] Log in with the right password. **Expect:** you're in, and your earlier chats are there.
- [ ] Log in with a wrong password. **Expect:** "Invalid email or password."
- [ ] Get the password wrong **5 times** in a row. **Expect:** on the next try, "Too many failed
      attempts. Please wait a few minutes and try again." Even the right password is refused for
      up to 15 minutes.
- [ ] Close the browser completely, reopen http://localhost:5173. **Expect:** still logged in.

Notes:

---

## 3. Models screen

Open **Manage models**.

- [ ] **Expect:** it shows this PC's RAM and a recommended tier (this 63 GB PC should get **High**).
- [ ] The three tiers show their download sizes: Low **3 GB**, Medium **4.7 GB**, High **9 GB**.
- [ ] Models already downloaded on this PC show as installed.
- [ ] Activate **Low**. **Expect:** it becomes the active model; chat is enabled.
- [ ] Before any model is active (new account on a PC with none active): **Expect:** "Activate a
      model to start chatting".

**Download and cancel** (needs internet; uses a model you don't need, e.g. delete Medium first)
- [ ] Delete a downloaded tier. **Expect:** it shows as not downloaded; disk space is freed.
- [ ] Start downloading it again. **Expect:** a progress bar that moves.
- [ ] Cancel halfway. **Expect:** the download stops and the tier shows as not downloaded.
- [ ] Download it again fully. **Expect:** reaches 100% and shows as installed.
- [ ] Try to delete the model while an answer is being written.
      **Expect:** "Wait for the current answer to finish, then delete the model."

Notes:

---

## 4. Asking questions (low tier: Ministral 3 3B)

Time each answer with a phone stopwatch, from pressing Send to the last word.

| Question | Seconds | Looks right? |
|---|---|---|
| Which classifiers does HeartGuard combine in its hard voting ensemble? | | |
| Which papers use YOLO, and what do they detect? | | |
| What accuracy did the chest X-ray ensemble achieve in its binary classification task? | | |
| What BLEU score does the movie-review sentiment analysis study report? *(trick question)* | | |

- [ ] **Expect:** the answer appears word by word within a few seconds of sending.
- [ ] **Expect:** answers show sources (paper titles) you can see under the answer.
- [ ] **Expect:** the trick question gets "The indexed, approved papers do not contain enough
      evidence to answer this question." and no invented number.
- [ ] Send an empty message. **Expect:** nothing is sent, or "Type a question first."
- [ ] While an answer is being written, send another question in a second tab.
      **Expect:** "Another answer is still being written. Please wait for it to finish."
- [ ] Press **Stop** while an answer is being written. **Expect:** it stops; what was written stays.
- [ ] Try **Read aloud** on an answer, then Pause / Resume / Stop.

**Saved chats**
- [ ] Refresh the page. **Expect:** the conversation is still there.
- [ ] Start a new conversation, then switch back to the old one. **Expect:** both kept separately.
- [ ] Rename a conversation. **Expect:** the new name sticks after a refresh.
- [ ] Delete a conversation. **Expect:** it disappears and stays gone after a refresh.

Notes:

---

## 5. Your own documents

Open **Add files to context**.

- [ ] Upload the small text PDF. **Expect:** it appears in the document list.
- [ ] Ask a question only that PDF can answer. **Expect:** the answer cites your file.
- [ ] Ask an IEEE question again. **Expect:** IEEE papers still work alongside your file.
- [ ] Upload the `.txt` / `.md` file. **Expect:** accepted.
- [ ] Upload the same PDF again. **Expect:** "This file is already in your documents."
- [ ] Upload a `.docx` or image. **Expect:** "Only PDF, .txt and .md files can be added."
- [ ] Upload the scanned PDF. **Expect:** "No text could be read from this file. Scanned PDFs need
      OCR, which isn't supported yet."
- [ ] Upload the file over 25 MB. **Expect:** "Files can be at most 25 MB."
- [ ] Upload an empty file. **Expect:** "That file is empty."
- [ ] **Remove document**. **Expect:** gone from the list; questions no longer cite it.
- [ ] Log in as a **second** test account. **Expect:** it can't see the first account's documents.

Notes:

---

## 6. Voice dictation (real microphone)

> On the test PC, Windows **Smart App Control** blocks the speech library. If voice fails with an
> "Application Control policy" error in the backend window, that is Windows, not the app: note it
> and either turn Smart App Control off (Windows Security, App & browser control; it can't easily
> be turned back on) or test on another PC.

- [ ] Press **Voice dictation** the first time. **Expect:** the browser asks for microphone
      permission; allow it.
- [ ] Speak a question for 5-10 seconds, then stop. **Expect:** the words appear in the message box
      (not sent automatically) and you can edit them.
- [ ] Record silence. **Expect:** "Didn't catch any speech. Try again a little closer to the
      microphone." or "The recording was empty. Please try again."
- [ ] Deny microphone permission in the browser. **Expect:** "Couldn't start the microphone.
      Please try again."

Notes:

---

## 7. Internet off

Unplug the cable / turn Wi-Fi off. Everything except downloads must still work.

- [ ] Log out and log in. **Expect:** works.
- [ ] Ask an IEEE question. **Expect:** answers normally.
- [ ] Upload a document and ask about it. **Expect:** works.
- [ ] Voice dictation. **Expect:** works (the speech model is already downloaded).
- [ ] Try to download a model. **Expect:** "Couldn't reach the model download server. Check your
      internet connection and try again."
- [ ] Turn the internet back on.

Notes:

---

## 8. Backend or Ollama stopped mid-use

**Ollama stopped**
- [ ] Quit Ollama (tray icon, Quit). Ask a question.
      **Expect:** "Ollama isn't running. Start Ollama and try again." The app doesn't freeze.
- [ ] Open Manage models. **Expect:** it shows Ollama isn't running, without crashing.
- [ ] Start Ollama again and ask. **Expect:** works again without reloading the page.
- [ ] Quit Ollama **while an answer is being written**. **Expect:** the answer stops with a clear
      message; what was written is kept.

**Backend stopped**
- [ ] Stop the backend (Ctrl+C in its window). Click around and ask a question.
      **Expect:** "Can't reach the OmniFront backend. Make sure it is running and try again."
      No blank screen.
- [ ] Start the backend again. **Expect:** the app works again after a moment or a refresh;
      you're still logged in.

Notes:

---

## 9. Session ends mid-use (the "401" case)

Sessions last 30 days, so end one by hand: with the app open and logged in, run this in a
terminal in `D:\Sahim\OmniFront`:
```
backend/.venv/Scripts/python -c "import sqlite3; c=sqlite3.connect('backend/data/omnifront.db'); c.execute('DELETE FROM sessions'); c.commit()"
```
- [ ] Back in the app, ask a question (or open a chat).
      **Expect:** "Your session has expired. Please log in again." and you're taken to the login page.
- [ ] Log in again. **Expect:** your chats and documents are all still there.

Notes:

---

## 10. 8 GB laptop (separate PC)

Settles the minimum RAM to advertise. Install as in section 1, download **Low** only.

- [ ] With only OmniFront open, time the 4 questions from section 4.
- [ ] With a browser open with ~10 tabs, time them again.
- [ ] Watch Task Manager, Memory, while an answer is written. Note the peak "In use".

| | Q1 | Q2 | Q3 | Q4 | Peak memory |
|---|---|---|---|---|---|
| OmniFront only | | | | | |
| With browser open | | | | | |

**Decision guide:** under ~45 s per answer and no freezing means "8 GB minimum" is fine. Slow but
working means "8 GB minimum, 16 GB recommended". Freezing or errors means try the smaller memory
window idea in `docs/decision.md` or make 16 GB the minimum.

Notes:

---

## Sign-off

| Section | Pass / Fail / Skipped | Issue to fix |
|---|---|---|
| 1 Fresh install | | |
| 2 Sign up / log in | | |
| 3 Models screen | | |
| 4 Asking questions | | |
| 5 Own documents | | |
| 6 Voice | | |
| 7 Internet off | | |
| 8 Backend / Ollama down | | |
| 9 Session ends | | |
| 10 8 GB laptop | | |
