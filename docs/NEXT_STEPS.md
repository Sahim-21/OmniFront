# Next steps (written 16 Nov 2026)

State: the small installer ("GPU download" build, `--gpu-packs download`) is merged into `main` and
passed its NVIDIA PC test (see `docs/PROGRESS.md` section 8). The original build is still the default.
Nothing here has been released to customers.

## A. Finish the small installer (needs hosting)

Customers can't yet download the 934 MB GPU pack: the app has no default address (only
`OMNI_GPU_PACK_URL` or `<data>\gpu\source.txt`).

1. Owner: add a payment method to Cloudflare R2 (stays $0: 10 GB free, no download fees).
2. Create bucket `omnirag-gpu`; make it public. Preferred: a custom domain on Cloudflare (for example
   `gpu.<yourdomain>`). `r2.dev` works but is rate-limited and the address is baked into every installed
   app, so changing it later means a rebuild.
3. Upload `E:\OmniRAG-build-gpu\gpu-packs\cuda_v12.zip` (934,181,158 bytes). The dashboard stops at ~300 MB:
   use the R2 S3 API (rclone or a Python script) with an Object Read & Write token limited to that bucket.
   Never put the token in a repo or chat; delete it after the upload.
4. Check: `Content-Length` 934181158 and SHA-256
   `798105ac5da735da64541156d056658edc30a66ed5524a84d9b5375477bbe2e2`.
5. Claude: set the base address as the default in `backend/app/gpu.py` (the app fetches
   `<address>/cuda_v12.zip`; `OMNI_GPU_PACK_URL` still overrides), add a test, rebuild the small installer
   (`desktop/build_desktop.py --gpu-packs download`, see PROGRESS.md section 8), update the test kit.
6. Test on the NVIDIA PC with **no** `source.txt`: the Download button must work by itself.
7. If the pack is ever rebuilt (new Ollama version), its size/SHA-256 change: rebuild the installer, because
   the pin ships inside it, and re-upload.

## B. Small checks still open

- On the AMD test PC, open Models and confirm there is no "Graphics card" box (installer already verified).
- Optional: answer timings on a 6 GB+ NVIDIA card. The 4 GB RTX 3050 gained about 30 s (the model doesn't fit fully).
- Decide which build to sell: small (0.4 GB installed without NVIDIA, needs the hosted pack) or original (896 MB,
  nothing to host). The default build stays `bundled` either way.

## C. Release blockers that don't depend on the GPU work

1. Code signing (Smart App Control blocks unsigned native code).
2. EULA text; IEEE papers' distribution rights.
3. Portal: turn off Supabase sign-ups; custom domain decision (the address is baked into the app);
   back up the three production secrets in two places.
4. App text for offline activation still says to upload on the portal; the portal is admin-only now, so point
   customers to the owner instead.
5. Hardware tests: real microphone (voice), 8 GB laptop timing (sets the minimum RAM).
6. Owner decisions in `docs/decision.md` (medium tier, users per PC, Windows only or macOS, what the payment includes).

## D. Where things are

- Original installer: `E:\OmniRAG-build\cargo-target\release\bundle\nsis\OmniRAG_1.0.0_x64-setup.exe`
  (copy on F:).
- Small installer + pack + kit: `E:\OmniRAG-build-gpu\` (`nvidia-test-kit\`; test guide `docs/gpu-test/TEST_ALTERNATE_BUILD.md`).
- F: copies are from 11 Nov and don't include the 16 Nov docs; re-zip when F: is mounted.
