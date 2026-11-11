# Testing the small installer ("GPU download" build) on an NVIDIA PC

Branch `phase8-gpu-download`. This build is **not** the one you tested on 6 Nov; that one is
unchanged. Differences:

| | Original build | Small ("GPU download") build |
|---|---|---|
| Installer | 896 MB, NVIDIA files inside | **103 MiB (108.5 MB)**, no NVIDIA files |
| Installed size (PC without NVIDIA) | about 1.7 GB | about 0.4 GB |
| NVIDIA support | already inside | one extra download, **934 MB**, only offered on PCs that can use it |

How it works: the installer makes `C:\Program Files\OmniRAG\ollama\lib\ollama\cuda_v12` a folder
link (junction) to `C:\ProgramData\OmniRAG\gpu\cuda_v12`. On a PC with an NVIDIA card (4 GB or more,
driver supporting CUDA 12+), **Models > Graphics card** offers "Download GPU files". The app checks the
file against a checksum fixed in the installer, unpacks it into that folder, and Ollama uses it after
the next restart. PCs without NVIDIA never see the card and never download anything.

## What you need

On the NVIDIA PC:
- Windows 10/11 with an NVIDIA card and its normal driver. `nvidia-smi` in a command window must
  print the card. Note the card, memory and driver version (the report asks).
- About 6 GB free on C: (app 0.4 GB, pack 0.9 GB zipped + 1.2 GB unpacked, model 3.3 GB).
- Internet for activating the licence and downloading the model (about 3.3 GB).
- A **test licence key**: create one in https://omnirag-portal.pages.dev/admin (1 PC, IEEE). This is a
  release build, so it activates against the live portal. Release the PC afterwards.
- Copy from the kit folder (`E:\OmniRAG-build-gpu\nvidia-test-kit`) via USB stick to, say, `D:\kit`:
  - `OmniRAG_x64-setup-gpu-download.exe` (108.5 MB)
  - `gpu-packs\cuda_v12.zip` (934 MB) and `gpu-packs\manifest.json`
  - this guide

Checksums, to be sure the copy is intact (PowerShell `Get-FileHash <file>`):
- installer SHA-256: `e7fdd41831c062869d5a68691add9e96ee894754098866cb9eec73ce89d5314c`
- cuda_v12.zip SHA-256: `798105ac5da735da64541156d056658edc30a66ed5524a84d9b5375477bbe2e2`

If OmniRAG is already installed on that PC, uninstall it first (leave "delete data" unticked or
ticked, as you like; ticked gives the cleanest test).

## Part 1: install and check the folder link

1. Run `OmniRAG_x64-setup-gpu-download.exe` (accept the administrator prompt) and finish the install.
2. In PowerShell:
   ```powershell
   Get-Item 'C:\Program Files\OmniRAG\ollama\lib\ollama\cuda_v12' | Format-List FullName, LinkType, Target
   Get-ChildItem 'C:\ProgramData\OmniRAG\gpu\cuda_v12'          # should be empty
   '{0:N0} MB' -f ((Get-ChildItem 'C:\Program Files\OmniRAG' -Recurse -File | Measure-Object Length -Sum).Sum / 1MB)
   ```
   **Expect:** `LinkType : Junction`, `Target : {C:\ProgramData\OmniRAG\gpu\cuda_v12}`, the data folder empty,
   and a total size of roughly 400 MB.
3. Start OmniRAG, activate with the test key, create the first account, and when asked pick the
   **Ministral 3 3B** model (the low tier) and let it download.

## Part 2: before the GPU files (CPU baseline)

4. Open **Models**. **Expect** a "Graphics card" box that says your NVIDIA card (name) can make answers much
   faster, with a button "Download GPU files (934 MB)" **or** the message "GPU support isn't available to download
   yet" (no source set yet: that is expected, see step 6).
5. Ask the same question twice, for example "What topics do the papers cover?" Note how long the answer
   takes. Then check what Ollama used:
   ```powershell
   Select-String 'C:\ProgramData\OmniRAG\logs\ollama.log' -Pattern 'inference compute' | Select-Object -Last 3
   ```
   **Expect** `library=cpu` (no GPU files yet).

## Part 3: download the GPU files

6. Tell the app where the pack is (the folder that holds `cuda_v12.zip`):
   ```powershell
   Set-Content -Path 'C:\ProgramData\OmniRAG\gpu\source.txt' -Value 'D:\kit\gpu-packs'
   ```
   Close the Models window and open it again.
7. Press **Download GPU files**. **Expect** a progress bar ("Checking", "Installing"), then
   **"GPU support is installed. Close and reopen OmniRAG to start using it."**
   Check: `Get-ChildItem C:\ProgramData\OmniRAG\gpu\cuda_v12` now lists `ggml-cuda.dll`, `cublas64_12.dll`,
   `cudart64_12.dll` and others, and `C:\ProgramData\OmniRAG\gpu\installed.json` exists.
8. **Close OmniRAG completely** (close the window; check Task Manager that `ollama.exe` and
   `omnirag-backend.exe` are gone) and open it again.
9. Ask the same question twice. **Expect** it to be clearly faster. Then:
   ```powershell
   Select-String 'C:\ProgramData\OmniRAG\logs\ollama.log' -Pattern 'inference compute' | Select-Object -Last 3
   nvidia-smi
   ```
   **Expect** `library=CUDA` with your card's name in the log, `ollama.exe` (or its runner) listed in
   `nvidia-smi` with memory in use while a model is loaded, and **Models > Graphics card** saying
   "Your NVIDIA card is being used." This is the key result of the whole test.

## Part 4: things that must not break

10. **Damaged files.** Close OmniRAG. Empty one file:
    `Clear-Content 'C:\ProgramData\OmniRAG\gpu\cuda_v12\cudart64_12.dll'`. Start OmniRAG.
    **Expect** the chat still answers (CPU) and the Graphics card box says the files are damaged with an
    "Install again" button; pressing it repairs them (then restart OmniRAG to use the GPU again).
11. **Tampered download.** Copy `cuda_v12.zip` to `D:\bad`, then `Add-Content D:\bad\cuda_v12.zip -Value 'x'`,
    set `source.txt` to `D:\bad` and, after **Remove GPU files**, try the download. **Expect** it to fail with
    "didn't match its checksum" and nothing to be installed. Set `source.txt` back to the good folder.
12. **Remove.** Press **Remove GPU files**. **Expect** the folder to empty and, after a restart,
    `library=cpu` again. Install again (Part 3) before the next steps.
13. **Update over an existing install.** Run the installer again (same version). **Expect** the junction
    to exist again (step 2) and `C:\ProgramData\OmniRAG\gpu\cuda_v12` to **still contain the files**; after
    starting OmniRAG the GPU is still used without downloading again.
14. **Uninstall, data box unticked.** Uninstall. **Expect** `C:\ProgramData\OmniRAG\gpu\cuda_v12` still has
    its files (the uninstaller must remove only the link), and `C:\Program Files\OmniRAG` is gone.
    Reinstall: GPU works straight away, no new download.
15. **Uninstall, data box ticked.** **Expect** `C:\ProgramData\OmniRAG` is gone and nothing is left
    in `C:\Program Files\OmniRAG`.

## Part 5: a PC without NVIDIA (also worth doing once, e.g. the AMD test PC)

16. Install the small installer on a PC with no NVIDIA card. **Expect** the install to finish, the app to
    work normally on the processor, and **no** "Graphics card" box in Models. `ollama.log` shows
    `library=cpu`. Nothing GPU-related is downloaded.

## What to send back

- A screenshot of **Models > Graphics card** at each stage (offered, downloading, installed, "being used").
- Answer times for the same question before and after (steps 5 and 9).
- `C:\ProgramData\OmniRAG\logs\ollama.log` and `backend.log` (zip them), the output of `nvidia-smi`, and
  the card model, memory and driver version.
- For each numbered step: passed, failed, or what you saw instead.

## If something goes wrong

- The box says "GPU support isn't available to download yet": `source.txt` is missing or wrong. Recreate it
  (step 6) and reopen Models.
- "Your NVIDIA driver is too old": update the NVIDIA driver (the app needs CUDA 12.0 or newer; the box
  shows what your driver supports).
- Installed, but `library=cpu` after a restart: make sure OmniRAG was fully closed and reopened; then send
  the `ollama.log` lines mentioning `ggml-cuda` or `failed to load`.
- To undo everything: uninstall with the data box ticked.
