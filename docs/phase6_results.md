# Phase 6 checklist results

Run of `docs/phase6_checklist.md` on the test PC (Windows 11, 63 GB RAM, CPU only).
Fresh install at `E:\OmniFront-fresh` (branch `phase6-eval`, commit 095f043). Low tier:
`ministral-3:3b`. Ollama 0.40.14.

| Section | Result | Notes |
|---|---|---|
| 1 Fresh install | Pass | |
| 2 Sign up / log in | Pass | |
| 3 Models screen | Pass | New chat silently stops a running answer (by design) |
| 4 Asking questions | Pass after fixes | Low: 20, 25, 14, 8 s; issues 1-3 fixed and re-tested |
| 5 Own documents | Pass | |
| 6 Voice | Partly done | No microphone on hand; speech-to-text checked without one |
| 7 Internet off | Pass | |
| 8 Backend / Ollama down | Pass | |
| 9 Session ends | Pass | |
| 10 8 GB laptop | Not started | Needs a separate 8 GB laptop |

**Summary (5 Nov 2026):** 8 of 10 sections pass on the test PC. Voice is partly done (needs a
real microphone) and the 8 GB laptop test needs other hardware. Four issues were found and fixed
during testing (below), plus copy buttons added at the owner's request.

## Issues found

1. **No Stop button** (section 4, found by the owner). The app could stop an answer internally
   (New chat, switching chats, log out) but there was no button. **Fixed:** Send turns into a red
   Stop button while an answer is written; a stopped answer keeps its text and says "Stopped
   before it finished." (`ChatInput.jsx`, `App.jsx`, `MessageBubble.jsx`).
2. **Couldn't scroll while an answer was written** (section 4, owner). The feed jumped to the
   bottom on every word. **Fixed:** it follows new words only while you're at the bottom; scrolling
   up stays put, scrolling back down resumes; sending a question jumps to the bottom
   (`ChatWindow.jsx`).
3. **Backend kept generating after the browser left** (found while testing the Stop fix). With
   Starlette 1.10 / Uvicorn 0.54 a streaming response is no longer told that the client
   disconnected, so after Stop, New chat or a closed tab the model wrote the whole answer unseen,
   saved it as "answered", and refused the next question ("Another answer is still being written")
   until it finished. **Fixed:** the chat stream checks `request.is_disconnected()` before calling
   Ollama and after every piece; when the browser is gone it closes the Ollama stream (stopping
   generation), saves the text as "stopped" and frees the lock (`backend/app/chats.py`, 2 new
   tests, backend tests now 92). Live check: answer cut after 18 pieces was saved as stopped
   (64 characters) and a new question 1 s later was answered.
4. **No model could be deleted while any answer was being written** (section 7, owner), even one
   that wasn't in use. **Changed:** the backend remembers which model is writing
   (`state.generating_model`) and only refuses to delete that one: "This model is writing an
   answer. Wait for it to finish, then delete the model." Other models can be deleted
   (`chats.py`, `main.py`, `models.py`; tests updated, backend tests now 93). Live check: deleting
   Low while Low answers is refused and the answer finishes.

## Changes made during testing

- **Copy buttons** (owner request, 5 Nov): questions and answers had no copy option. Added a copy
  button under every question and every finished answer; an answer is copied with its source list
  so its [E#] markers still make sense. `src/components/MessageBubble.jsx`, new
  `src/components/copyText.js` + 4 tests (frontend tests now 17). Tried by the owner: works.

## Details

### 1. Fresh install (5 Nov 2026), Pass
- Cloned into a new folder on E: (D: had only 2.3 GB free). The CLAUDE.md setup commands
  (venv, pip install, npm install) ran without errors in 44 s.
- In the fresh copy: 90 backend tests, 13 frontend tests, lint and build all pass.
- Backend and app start; login page opens at http://localhost:5173.
- Without `rag_index.sqlite`: asking a question shows "The paper index is missing. Reinstall
  OmniFront or rebuild the index." (confirmed by the owner). Index then copied in.

### 2. Sign up / log in, Pass
- With the index in place, the same question answers with sources.
- Log out, duplicate email, 5-character password, invalid email, log back in (chat kept), wrong
  password, lockout after 5 failures: all messages as expected.
- Lockout cleared by restarting the backend (it is kept in memory); right password then works.
- Browser fully closed and reopened: still logged in.

### 3. Models screen, Pass
- RAM shown, High recommended (63 GB PC); sizes Low 3 GB, Medium 4.7 GB, High 9 GB.
- Delete Medium, download, cancel halfway, download fully: all as expected.
- Low deleted and downloaded again through the app (3 GB), then activated.
- Delete while an answer is being written: refused with "Wait for the current answer to finish,
  then delete the model." First attempt looked like a failure: the owner had clicked New chat,
  which deliberately stops the running answer, so the delete was then allowed. Also checked
  directly against the backend: delete and a second question are both refused (409) while an
  answer streams, and the delete is allowed once it finishes.
- Observation (not a bug): New chat stops a running answer without asking. A "Stop the current
  answer?" prompt could be friendlier.

### 4. Asking questions (Low, Ministral 3 3B), Pass
- Times, Send to last word: HeartGuard classifiers 20 s, YOLO papers 25 s, chest X-ray accuracy
  14 s, BLEU trick question 8 s (declined with the standard message, no invented number). In line
  with the eval's ~18 s average on this PC.
- Answers stream word by word and list sources. Empty message, second question from another tab
  (refused), Stop, read aloud (pause/resume/stop): as expected.
- Saved chats: survive a refresh, kept separate, rename and delete stick after refresh.
- Re-tested after fixing issues 1-3 (owner): Stop halfway keeps the text with "Stopped before it
  finished.", an immediate new question works, scrolling up during an answer stays put and
  scrolling down follows again, and the stopped label survives a refresh.

### 5. Own documents, Pass
- Test files in `E:\OmniFront-test-files` (made-up "Zephyr-9 drone" facts found in no IEEE paper).
- PDF upload; answers from it (47 minutes, Dr. Anika Varela) cite the file; IEEE questions still
  work alongside; .md and .txt accepted (HC-2 dock: 95 minutes).
- Duplicate, image, scanned (no text), 26 MB and empty files: each refused with its message.
- Removing the PDF stops it being used; a second account can't see the first account's documents.

### 6. Voice, partly done (microphone test deferred)
- Smart App Control is now off on the test PC (state 0), so the speech library loads.
- No microphone available. Instead, Windows' built-in voice spoke "Which papers use YOLO, and what
  do they detect?" into a WAV file, sent to `/transcribe`: returned word for word in 0.3-0.7 s.
  Three seconds of silence returns empty text, which the app shows as "Didn't catch any speech."
- Mic button with no microphone connected: "No microphone was found. Connect one and try again."
- **Still to do with a real microphone:** permission prompt, dictate and edit before sending,
  silence, microphone blocked.

### 7. Internet off, Pass
- With the internet disconnected: log out/in, IEEE questions, questions about an uploaded
  document all work.
- Downloading Medium offline: "Couldn't reach the model download server. Check your internet
  connection and try again." Medium downloaded again once back online.

### 8. Backend / Ollama stopped, Pass
- Ollama quit: asking shows "Ollama isn't running. Start Ollama and try again."; Manage models
  says so without crashing; after restarting Ollama, asking works without reloading.
- Ollama quit mid-answer: the partial answer stays (saved as failed, 666 characters kept) with
  "The answer was interrupted before it finished." and a "model stopped" message; no freeze.
- Backend stopped: "Can't reach the OmniFront backend. Make sure it is running and try again.",
  no blank screen. After restarting it, the app works and the user is still logged in.

### 9. Session ends mid-use, Pass
- All sessions deleted from the database while the app was open: the next action shows "Your
  session has expired. Please log in again." and returns to the login page. After logging back
  in, chats and documents are all there.

### Still to do
- **6 Voice** with a real microphone: permission prompt, dictate and edit before sending,
  silence, microphone blocked.
- **10 8 GB laptop:** time the four questions on Low with and without a browser open, note peak
  memory, then set the official minimum RAM. Can be done with the Phase 7 installer.
