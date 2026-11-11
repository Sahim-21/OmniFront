# GPU pack test (NVIDIA)

Purpose: find out whether OmniRAG can ship **without** the 2 GB of NVIDIA GPU files and fetch them
only on PCs that have an NVIDIA card ("Option B", see `docs/PROGRESS.md`).

The design being tested: the installer (which runs with admin rights) creates two folder junctions
inside Ollama's program folder, `lib\ollama\cuda_v12` and `lib\ollama\cuda_v13`, pointing to
`C:\ProgramData\OmniRAG\gpu\...`. The app downloads the GPU files into those writable folders later.

What is already known (tested on an AMD PC, 11 Nov 2026):
- Ollama ignores `OLLAMA_LIBRARY_PATH` as a user setting; it always uses the folder next to `ollama.exe`.
- A **junction** to a separate folder works: Ollama found the AMD graphics through it and loaded a
  model on it.
- Not yet known (this test answers it): the same for **NVIDIA CUDA**, an empty junction target (the
  state of most customers), a deleted pack, a damaged pack, and which CUDA version a PC needs.

## What you need

1. A Windows PC with an **NVIDIA graphics card and its normal driver** (open a command window and
   run `nvidia-smi`: it must print the card's name). No CUDA toolkit needed. Any NVIDIA card from
   about the last 8 years; a card with 6 GB or more is best; note which card it is.
2. About **6 GB free disk space** (the script copies about 2 GB; more if it must download the model).
3. These from the OmniRAG build PC (copy by USB stick):
   - the folder `E:\OmniRAG-build\ollama` (2.1 GB: it holds `ollama.exe` and `lib\ollama\cuda_v12`,
     `cuda_v13`), copied to e.g. `D:\ollama`
   - `Test-GpuPack.ps1` (this folder)
   - the model, either copy `C:\ProgramData\OmniRAG\models` (3.1 GB, has `ministral-3:3b`) to the
     test PC, or let the script download it with `-PullModel` (needs internet, 3.3 GB).
4. Close games, video editors and any Ollama or AI app first, so the graphics memory is free.

## Run it

Open **PowerShell** (normal, not necessarily as administrator) in the folder with the script:

```powershell
# models copied next to it:
powershell -ExecutionPolicy Bypass -File .\Test-GpuPack.ps1 -OllamaDir D:\ollama -ModelsDir D:\models

# or let it download the model:
powershell -ExecutionPolicy Bypass -File .\Test-GpuPack.ps1 -OllamaDir D:\ollama -PullModel
```

Options: `-WorkDir C:\omnirag-gputest` (where it works, default shown), `-Port 11500` (its private
Ollama; your own Ollama is never touched), `-KeepFiles` (keep the copies afterwards).

It takes about **10 to 20 minutes**. It prints each case as it goes and ends with a table and a
one-line VERDICT. It never changes anything outside its work folder; junctions are removed with
`rmdir`, which removes only the link.

## What it tests

| Case | What it does | Good result |
|---|---|---|
| F | Control: the untouched Ollama, normal layout | Uses CUDA. If not, the PC (driver/card) is the problem and the rest is skipped as inconclusive |
| A | Copy of Ollama with no GPU files | Runs on the CPU |
| B | GPU folders are junctions to **empty** folders (pack not downloaded yet) | Starts and answers on the CPU |
| **C** | **CUDA 12 pack reached through a junction** | **Uses CUDA** (the key test) |
| D | CUDA 13 pack through a junction | CUDA if the driver is new enough (INFO either way: tells which pack this PC needs) |
| E | Both packs through junctions | INFO: which one Ollama picks |
| G | Pack folder deleted after install (junction points nowhere) | Starts and answers on the CPU |
| H | Damaged pack (empty `ggml-cuda.dll`) | Does not crash; the report says whether Ollama mentions the problem |

For each case it records the device Ollama chose, tokens per second, and how much the graphics
card's memory grew according to `nvidia-smi` (independent of Ollama's own claim).

## Reading the result

- **OPTION B MECHANISM WORKS**: C, B, G, H and A all PASS. The GPU pack can live in
  `C:\ProgramData\OmniRAG\gpu` behind junctions; no admin rights needed at run time.
- **PARTLY WORKS**: C passes but a safety case fails. Say which: the app then needs extra handling
  (for example repairing a broken junction at start-up, or checking the pack's checksum first).
- **DOES NOT WORK**: C fails. The GPU files must sit inside the program folder, so downloading them
  later needs admin rights, and Option A (two installers) is the safer plan.
- **INCONCLUSIVE**: F failed, the PC's NVIDIA setup isn't usable. Update the driver and re-run.
- Compare C's speed with F's: they should be about the same (a junction should not slow it).
- Case D tells you whether this driver can use CUDA 13; the app will choose between the packs
  using that driver information. Run the test on PCs with an older and a newer driver if you can.

## Send back

The script ends with `Send this file back: ...\omnirag-gputest-results.zip` (report, JSON and all
logs). Also write down the graphics card model and driver version (the report includes them).

## If something goes wrong

- *"nvidia-smi did not answer"*: no NVIDIA driver is installed on this PC.
- *"Port 11500 is already in use"*: add `-Port 11600` (any free number).
- *"Model ... is not in ..."*: copy the models folder or add `-PullModel`.
- Antivirus or Smart App Control blocks a DLL: note the message and tell me; that is a real finding
  for the signing question.
- The script stops half way: run `rmdir` on any `lib\ollama\cuda_v12`, `cuda_v13` folders under
  `<WorkDir>\base\ollama` (they are junctions), then delete `<WorkDir>`. Never use "delete
  recursively" on a junction before removing the link with `rmdir`.
