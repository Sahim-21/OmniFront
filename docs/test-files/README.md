# Upload test files (Phase 6 checklist, section 5)

Made-up "Zephyr-9 survey drone" facts that appear in no IEEE paper, so an answer that uses them
clearly comes from the uploaded document.

| File | Expected result |
|---|---|
| `zephyr9_report.pdf` | Accepted; "What is the battery life of the Zephyr-9 drone, and who led the team?" -> 47 minutes, Dr. Anika Varela |
| `zephyr9_notes.md`, `visitor_log.txt` | Accepted; "How long does the HC-2 dock take to charge a battery?" -> 95 minutes |
| `zephyr9_page_image.png` | "Only PDF, .txt and .md files can be added." |
| `scanned_no_text.pdf` | Image only: "No text could be read from this file. Scanned PDFs need OCR, which isn't supported yet." |
| `empty_file.txt` | "That file is empty." |

The over-the-limit file (26 MB) is left out of git; recreate it with:

    backend/.venv/Scripts/python -c "open('too_big_26MB.txt','wb').write(b'x' * 27_263_004)"

Expected: "Files can be at most 25 MB."
