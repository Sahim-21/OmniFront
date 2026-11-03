# OmniFront decisions

A short record of product decisions: what was decided, why, and what it changes.
Newest first. Evidence lives in `docs/model_evaluation_2026-11-03.pdf` and in the eval results
(`D:\Sahim\ieee_project\eval\results\` on the test PC).

---

## D-003 · Low tier stays at standard 4-bit; no extra compression

**Date:** 3 Nov 2026 · **Decided by:** owner · **Status:** decided

**Question.** Can the low-tier model be shrunk to the old Qwen 2.5 3B's memory (2.4 GB) without
hurting it?

**What was tried** (same 20-question eval, same PC):

| Build | Memory | Score | Time / answer |
|---|---|---|---|
| Phi-4-mini 4-bit (as shipped) | 3.74 GB | 17/20 | 15 s |
| Phi-4-mini 3-bit (Q3_K_M) | 3.36 GB | 9/20 | 13 s |
| Phi-4-mini 3-bit + compressed memory (KV cache q8) | 2.86 GB | 8 of 17 (stopped) | ~33 s |
| Ministral 3 3B 3-bit, text-only, + compressed memory | 2.44 GB | 10 of 10 (stopped) | ~39 s |

**Decision.** Ship Phi-4-mini as Ollama provides it (4-bit). Don't use 3-bit builds, and don't turn on
Ollama's compressed working memory (`OLLAMA_KV_CACHE_TYPE`).

**Why.** 3-bit cost 8 correct answers for 0.4 GB, and the model began putting its refusal code where
the app can't detect it. Compressed memory roughly doubled the time per answer on a CPU.

---

## D-002 · Low tier: Phi-4-mini replaces Qwen 2.5 3B

**Date:** 3 Nov 2026 · **Decided by:** owner · **Status:** done in code (`backend/app/catalog.py`)

**Problem.** Qwen 2.5 3B's licence (Qwen Research Licence) is "for non-commercial purposes only",
so it can't be sold. It also scored 2–7/20 across four runs: most answers were only a citation tag
such as `[E3]`.

**Candidates** (all measured on the test PC; 20 scored questions + 3 trick questions):

| Model | Score | Trick Qs refused | Time / answer | Memory | Download | Licence |
|---|---|---|---|---|---|---|
| **Phi-4-mini** | **17/20** | 3/3 | 15 s | 3.7 GB | 2.5 GB | MIT |
| Ministral 3 3B | 18/20 | 3/3 | 18 s | 3.3 GB | 3.0 GB | Apache 2.0 |
| Llama 3.2 3B | 14/20 | 2/3 | 13 s | 3.1 GB | 2.0 GB | Llama Community (conditions) |
| Granite 3.3 2B | 6/20 | 3/3 | 19 s | 2.4 GB | 1.5 GB | Apache 2.0 |
| Qwen 2.5 3B | 2–7/20 | 3/3 | 6 s | 2.4 GB | 1.9 GB | Non-commercial |

**Decision.** Phi-4-mini (`phi4-mini:latest`) is the low tier.

**Why.** It is the fastest of the accurate models, never invented an answer, and its MIT licence has no
conditions. Ministral 3 3B scored one point higher, but that is within noise and it is slower; the owner
judged its time per answer too high. Llama 3.2 3B invented an answer to a trick question (named a
hospital from another paper). Granite 3.3 2B refused 17 of 23 questions.

**Consequences.**
- Low tier needs about 1.3 GB more memory than before. On an 8 GB laptop OmniFront uses roughly
  4.6–5.0 GB in total (model 3.7 + search model 0.4 + app), leaving little spare beside Windows. To be
  confirmed on a real 8 GB laptop in Phase 6 (see open questions).
- The low tier now scores higher than medium (Qwen 2.5 7B, 16/20). Medium is unchanged for now.
- Phi-4-mini's MIT licence notice must be included with the installer (Phase 7).

---

## D-001 · How models are evaluated

**Date:** 3 Nov 2026 · **Status:** in use

- `backend/eval/run_eval.py` runs `ieee_project/eval/questions_v1.json` through the app's own
  pipeline and settings, in "open" mode: the search must find the right paper among all 73, as it does
  for customers.
- A question passes when the answer contains every expected fact. Trick questions (N1–N3) pass when
  the model declines.
- The earlier "17/20" for Qwen 2.5 7B was the colleagues' "selected" mode (papers pre-picked). Their
  open-mode score was 16/20, which this setup reproduces exactly. Compare future results with 16/20.
- Code, index and questions were checked file by file against the colleagues' `ieee_project`; they
  are identical.

---

## Still open

- **Minimum RAM to advertise (8 GB or 16 GB).** Time Phi-4-mini on a real 8 GB laptop with a browser
  open. If it's slow but works: "8 GB minimum, 16 GB recommended". If memory is too tight, try a
  6,144-token window for the low tier only (about 0.25 GB less, needs a re-run of the eval).
- **Medium tier.** Phi-4-mini (low) beats Qwen 2.5 7B (medium). Consider a stronger medium model.
- **Fine-tuned model.** The colleagues prepared training data (`yishith/dataprocess/train.jsonl`, 804
  examples) but no trained model exists. Many examples don't name the paper they are about; agree on
  what fine-tuning should improve before training.
- **Missing assistants.** The colleagues' demo had "General Assistant" and "Math Tutor" modes that
  OmniFront doesn't have. Confirm whether they are wanted.
