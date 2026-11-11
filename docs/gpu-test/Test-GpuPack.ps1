<#
.SYNOPSIS
  Tests whether OmniRAG's bundled Ollama can use NVIDIA GPU files that live OUTSIDE its program
  folder (reached through Windows folder junctions), which is what "download the GPU pack only on
  NVIDIA PCs" (Option B) needs.

.DESCRIPTION
  Run on a PC that has an NVIDIA graphics card and its normal driver installed (no CUDA toolkit
  needed). The script copies the bundled Ollama into a work folder, then runs 8 test cases, each
  starting a private Ollama on port 11500 (it never touches an Ollama you already run), asking the
  model one question twice, and recording which device was used, how fast it answered, and whether
  the graphics card's memory really filled up (measured by nvidia-smi, not just by Ollama's word).

  Cases:
    F  Control: the untouched bundled Ollama (normal layout). Must use CUDA, or the machine can't
       tell us anything and the other GPU cases are skipped.
    A  Base copy with no GPU files at all: must run on the CPU.
    B  GPU folders are junctions to EMPTY folders (pack not downloaded yet): must start and answer.
    C  CUDA 12 pack reached through a junction: must use CUDA. THE KEY TEST.
    D  CUDA 13 pack reached through a junction: CUDA if the driver is new enough (informational).
    E  Both packs through junctions ("download everything"): records which one Ollama picks.
    G  Pack folder deleted after install (junction points nowhere): must start and answer.
    H  Damaged pack (empty ggml-cuda.dll): must not crash; records whether Ollama says anything.

  Nothing outside the work folder is changed. Junctions are removed with "rmdir" (which removes only
  the link, never the files it points to). Needs about 6 GB free (more if -PullModel downloads).

.PARAMETER OllamaDir
  The bundled Ollama folder from the OmniRAG build: the one containing ollama.exe and lib\ollama\
  (cuda_v12 and cuda_v13 inside). Copy it from E:\OmniRAG-build\ollama.

.PARAMETER ModelsDir
  Folder with the Ollama models (the one that holds ministral-3:3b). Default: C:\ProgramData\OmniRAG\models
  if it exists, otherwise <WorkDir>\models (then use -PullModel; about 3.3 GB download).

.PARAMETER PullModel
  Download the model if it is missing from ModelsDir.

.PARAMETER KeepFiles
  Keep the work folder's copies afterwards (logs and the report are always kept).

.PARAMETER NoNvidia
  Script development only: lets the script run on a PC without NVIDIA to test its own mechanics.
  The GPU cases then fail on purpose.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\Test-GpuPack.ps1 -OllamaDir D:\ollama
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$OllamaDir,
  [string]$WorkDir = 'C:\omnirag-gputest',
  [string]$ModelsDir = '',
  [string]$Model = 'ministral-3:3b',
  [switch]$PullModel,
  [switch]$KeepFiles,
  [switch]$NoNvidia,
  [int]$Port = 11500
)

$ErrorActionPreference = 'Stop'
$Prompt = 'In two sentences, explain what a software licence portal does.'
$Results = New-Object System.Collections.ArrayList
$script:Server = $null

function Say($text, $color = 'Gray') { Write-Host $text -ForegroundColor $color }
function Step($text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }

# ---- helpers ------------------------------------------------------------------------------------

function New-Junction($link, $target) {
  if (-not (Test-Path -LiteralPath $target)) { New-Item -ItemType Directory -Path $target -Force | Out-Null }
  cmd /c "mklink /J `"$link`" `"$target`"" | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "Could not create the junction $link" }
}

# rmdir removes a junction (or an empty folder) and refuses a folder that still has files: safe.
function Remove-Junction($link) {
  if (Test-Path -LiteralPath $link) { cmd /c "rmdir `"$link`"" | Out-Null }
}

function Reset-Lib {
  foreach ($n in 'cuda_v12', 'cuda_v13', 'vulkan') { Remove-Junction (Join-Path $LibDir $n) }
}

function Stop-Ollama {
  if ($script:Server -and -not $script:Server.HasExited) {
    cmd /c "taskkill /PID $($script:Server.Id) /T /F" | Out-Null
    Start-Sleep -Seconds 2
  }
  $script:Server = $null
  $left = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
  foreach ($c in $left) { cmd /c "taskkill /PID $($c.OwningProcess) /T /F" | Out-Null }
  if ($left.Count) { Start-Sleep -Seconds 2 }
}

function Start-Ollama($exe, $label) {
  Stop-Ollama
  $log = Join-Path $LogDir "$label.log"
  $out = Join-Path $LogDir "$label.stdout.log"
  $vars = @{
    OLLAMA_HOST = "127.0.0.1:$Port"; OLLAMA_MODELS = $ModelsDir; OLLAMA_DEBUG = '1'
    OLLAMA_KEEP_ALIVE = '10m'; OLLAMA_NOPRUNE = '1'
    # cleared so nothing from this PC's own settings changes the result
    OLLAMA_VULKAN = $null; OLLAMA_LLM_LIBRARY = $null; OLLAMA_NUM_GPU = $null
    OLLAMA_IGPU_ENABLE = $null; CUDA_VISIBLE_DEVICES = $null; OLLAMA_LIBRARY_PATH = $null
  }
  $saved = @{}
  foreach ($k in $vars.Keys) {
    $saved[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
    [Environment]::SetEnvironmentVariable($k, $vars[$k], 'Process')
  }
  try {
    $script:Server = Start-Process -FilePath $exe -ArgumentList 'serve' -PassThru -WindowStyle Hidden `
      -RedirectStandardError $log -RedirectStandardOutput $out
  } finally {
    foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k], 'Process') }
  }
  $up = $false
  $deadline = (Get-Date).AddSeconds(60)
  while ((Get-Date) -lt $deadline -and -not $script:Server.HasExited) {
    try { Invoke-RestMethod "http://127.0.0.1:$Port/api/version" -TimeoutSec 2 | Out-Null; $up = $true; break }
    catch { Start-Sleep -Milliseconds 500 }
  }
  if ($up) {   # GPU discovery is logged a moment after the server starts listening
    $deadline = (Get-Date).AddSeconds(40)
    while ((Get-Date) -lt $deadline) {
      $txt = Get-Content -LiteralPath $log -Raw -ErrorAction SilentlyContinue
      if ($txt -and $txt -match 'inference compute') { break }
      Start-Sleep -Milliseconds 500
    }
  }
  return @{ Up = $up; Log = $log }
}

function Read-Compute($log) {
  $txt = Get-Content -LiteralPath $log -Raw -ErrorAction SilentlyContinue
  $devs = @()
  if (-not $txt) { return $devs }
  foreach ($m in [regex]::Matches($txt, 'msg="inference compute"[^\r\n]*')) {
    $lib = [regex]::Match($m.Value, 'library=(\S+)').Groups[1].Value
    $d = [regex]::Match($m.Value, 'description=(?:"([^"]*)"|(\S+))')
    $desc = if ($d.Groups[1].Success) { $d.Groups[1].Value } else { $d.Groups[2].Value }
    $dirs = [regex]::Match($m.Value, 'libdirs=(\S+)').Groups[1].Value
    $devs += [pscustomobject]@{ Library = $lib; Device = $desc; LibDirs = $dirs }
  }
  return $devs
}

function Invoke-Prompt {
  $body = @{ model = $Model; prompt = $Prompt; stream = $false
             options = @{ num_predict = 64; temperature = 0; seed = 42 } } | ConvertTo-Json -Depth 4
  $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/generate" -Method Post -Body $body `
         -ContentType 'application/json' -TimeoutSec 900
  $tps = 0
  if ($r.eval_duration -gt 0) { $tps = [math]::Round($r.eval_count / ($r.eval_duration / 1e9), 1) }
  return [pscustomobject]@{ Text = [string]$r.response; Tps = $tps; LoadSec = [math]::Round($r.load_duration / 1e9, 1) }
}

function Get-GpuMemUsedMB {
  if ($NoNvidia) { return 0 }
  $o = cmd /c "nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>nul"
  return [int](("$($o | Select-Object -First 1)").Trim())
}

# Runs one case against an already-prepared lib folder and returns what was observed.
function Invoke-Case($id, $title, $exe) {
  Step "Case $id - $title"
  $res = [ordered]@{ Id = $id; Title = $title; ServerStarted = $false; Library = ''; Device = ''; LibDirs = ''
                     Answered = $false; Tps = $null; LoadSec = $null; GpuMemDeltaMB = $null; OllamaVramMB = $null
                     LogNotes = @(); Error = '' }
  try {
    $s = Start-Ollama $exe $id
    $res.ServerStarted = $s.Up
    $logText = Get-Content -LiteralPath $s.Log -Raw -ErrorAction SilentlyContinue
    if ($s.Up) {
      $gpu = @(Read-Compute $s.Log) | Where-Object { $_.Library -ne 'cpu' } | Select-Object -First 1
      if ($gpu) { $res.Library = $gpu.Library; $res.Device = $gpu.Device; $res.LibDirs = $gpu.LibDirs }
      else { $res.Library = 'cpu'; $res.Device = 'cpu' }
      $before = Get-GpuMemUsedMB
      $first = Invoke-Prompt                       # loads the model
      $second = Invoke-Prompt                      # measured run
      $after = Get-GpuMemUsedMB
      $res.Answered = [bool]($first.Text.Trim() -and $second.Text.Trim())
      $res.Tps = $second.Tps; $res.LoadSec = $first.LoadSec; $res.GpuMemDeltaMB = $after - $before
      try {
        $ps = @((Invoke-RestMethod "http://127.0.0.1:$Port/api/ps" -TimeoutSec 5).models)
        if ($ps.Count) { $res.OllamaVramMB = [int]($ps[0].size_vram / 1MB) }
      } catch { }
      $logText = Get-Content -LiteralPath $s.Log -Raw -ErrorAction SilentlyContinue
    }
    if ($logText) {
      $res.LogNotes = @($logText -split "\r?\n" |
        Where-Object { $_ -match 'offloaded|ggml_cuda|cuda_v1|CUDA error|failed to load|unable to load|driver|error loading|panic' } |
        ForEach-Object { if ($_.Length -gt 220) { $_.Substring(0, 220) } else { $_ } } | Select-Object -First 12)
    }
  } catch { $res.Error = $_.Exception.Message }
  finally { Stop-Ollama }
  $o = [pscustomobject]$res
  Say ("   server: {0}   device: {1} ({2})   answered: {3}   speed: {4} tok/s   GPU memory change: {5} MB" -f `
       $o.ServerStarted, $o.Library, $o.Device, $o.Answered, $o.Tps, $o.GpuMemDeltaMB)
  if ($o.Error) { Say "   error: $($o.Error)" 'Red' }
  return $o
}

function Add-Outcome($case, $outcome, $meaning) {
  [void]$Results.Add([pscustomobject]@{
    Id = $case.Id; Title = $case.Title; Outcome = $outcome; Meaning = $meaning
    Device = "$($case.Library) / $($case.Device)"; LibDirs = $case.LibDirs; TokensPerSec = $case.Tps
    GpuMemDeltaMB = $case.GpuMemDeltaMB; OllamaVramMB = $case.OllamaVramMB; Answered = $case.Answered
    ServerStarted = $case.ServerStarted; Error = $case.Error; LogNotes = $case.LogNotes })
  $color = @{ PASS = 'Green'; FAIL = 'Red'; INFO = 'Yellow'; SKIP = 'DarkGray' }[$outcome]
  Say ("   -> {0}: {1}" -f $outcome, $meaning) $color
}

function Skip-Case($id, $title, $why) {
  Add-Outcome ([pscustomobject]@{ Id = $id; Title = $title; Library = ''; Device = ''; LibDirs = ''; Tps = $null
    GpuMemDeltaMB = $null; OllamaVramMB = $null; Answered = $false; ServerStarted = $false; Error = ''; LogNotes = @() }) 'SKIP' $why
}

# ---- preflight ----------------------------------------------------------------------------------

Step 'Preflight'
$OllamaDir = (Resolve-Path -LiteralPath $OllamaDir).Path
$srcExe = Join-Path $OllamaDir 'ollama.exe'
$srcLib = Join-Path $OllamaDir 'lib\ollama'
if (-not (Test-Path $srcExe)) { throw "ollama.exe not found in $OllamaDir. Give the bundled Ollama folder." }
if (-not (Test-Path (Join-Path $srcLib 'cuda_v12'))) { throw "lib\ollama\cuda_v12 not found in $OllamaDir. Give the folder from the OmniRAG build." }
$hasV13 = Test-Path (Join-Path $srcLib 'cuda_v13')

$gpuInfo = 'none (running with -NoNvidia)'
$cudaVersion = ''
if (-not $NoNvidia) {
  $smi = cmd /c "nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader 2>nul"
  if ($LASTEXITCODE -ne 0 -or -not $smi) {
    throw 'nvidia-smi did not answer: no NVIDIA driver on this PC. Run this on a PC with an NVIDIA card and its driver installed.'
  }
  $gpuInfo = ("$($smi | Select-Object -First 1)").Trim()
  $full = (cmd /c "nvidia-smi 2>nul") -join "`n"
  $cm = [regex]::Match($full, 'CUDA Version:\s*([\d.]+)')
  if ($cm.Success) { $cudaVersion = $cm.Groups[1].Value }
  Say "   NVIDIA GPU: $gpuInfo   (driver supports CUDA $cudaVersion)" 'Green'
}

if (@(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue).Count) {
  throw "Port $Port is already in use. Close that program or run with -Port <another number>."
}
if (Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue) {
  Say '   Note: another Ollama is running on this PC. It is not touched, but it may hold graphics memory; closing it gives cleaner numbers.' 'Yellow'
}

New-Item -ItemType Directory -Path $WorkDir -Force | Out-Null
$WorkDir = (Resolve-Path -LiteralPath $WorkDir).Path
$LogDir = Join-Path $WorkDir 'logs'
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
$BaseDir = Join-Path $WorkDir 'base\ollama'
$LibDir = Join-Path $BaseDir 'lib\ollama'
$PackDir = Join-Path $WorkDir 'pack'          # stands in for C:\ProgramData\OmniRAG\gpu
$EmptyDir = Join-Path $WorkDir 'empty'
$DamagedDir = Join-Path $WorkDir 'damaged'

$packBytes = (Get-ChildItem -LiteralPath (Join-Path $srcLib 'cuda_v12') -Recurse -File | Measure-Object Length -Sum).Sum
if ($hasV13) { $packBytes += (Get-ChildItem -LiteralPath (Join-Path $srcLib 'cuda_v13') -Recurse -File | Measure-Object Length -Sum).Sum }
$needGB = [math]::Round(($packBytes * 1.2) / 1GB + 1.5, 1)
$drive = Get-PSDrive -Name ($WorkDir.Substring(0, 1))
if ($drive.Free / 1GB -lt $needGB) { throw "Not enough free space on $($drive.Name): need about $needGB GB, have $([math]::Round($drive.Free / 1GB, 1)) GB. Use -WorkDir on another drive." }

if (-not $ModelsDir) {
  if (Test-Path 'C:\ProgramData\OmniRAG\models\manifests') { $ModelsDir = 'C:\ProgramData\OmniRAG\models' }
  else { $ModelsDir = Join-Path $WorkDir 'models'; New-Item -ItemType Directory -Path $ModelsDir -Force | Out-Null }
}
Say "   Ollama folder : $OllamaDir"
Say "   Work folder   : $WorkDir"
Say "   Models folder : $ModelsDir"
$ollamaVersion = (cmd /c "`"$srcExe`" --version 2>&1") -join ' '
Say "   $ollamaVersion"

# ---- build the test copies ----------------------------------------------------------------------

Step 'Preparing test copies (this copies about 2 GB and takes a minute)'
Reset-Lib
if (Test-Path $BaseDir) { Remove-Item -LiteralPath $BaseDir -Recurse -Force }
New-Item -ItemType Directory -Path $LibDir -Force | Out-Null
Copy-Item -LiteralPath $srcExe -Destination $BaseDir
Get-ChildItem -LiteralPath $srcLib -File | Copy-Item -Destination $LibDir      # base DLLs only, no GPU folders
New-Item -ItemType Directory -Path $PackDir -Force | Out-Null
foreach ($n in 'cuda_v12', 'cuda_v13') {
  $s = Join-Path $srcLib $n
  $d = Join-Path $PackDir $n
  if ((Test-Path $s) -and -not (Test-Path $d)) { Copy-Item -LiteralPath $s -Destination $d -Recurse }
}
$baseExe = Join-Path $BaseDir 'ollama.exe'
Say '   done.' 'Green'

# The model must be available (checked with the untouched Ollama).
Step 'Checking the model'
$s = Start-Ollama $srcExe 'prep'
if (-not $s.Up) { throw "The control Ollama did not start. See $($s.Log)" }
$have = @((Invoke-RestMethod "http://127.0.0.1:$Port/api/tags").models | ForEach-Object { $_.name })
if ($have -notcontains $Model) {
  if (-not $PullModel) { Stop-Ollama; throw "Model $Model is not in $ModelsDir. Copy the OmniRAG models folder there, or re-run with -PullModel (about 3.3 GB download)." }
  Say "   downloading $Model ..." 'Yellow'
  Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/pull" -Method Post -Body (@{ name = $Model; stream = $false } | ConvertTo-Json) `
    -ContentType 'application/json' -TimeoutSec 7200 | Out-Null
}
Stop-Ollama
Say "   $Model is ready." 'Green'

# ---- the cases ----------------------------------------------------------------------------------

try {
  $gpuMachineOk = $true

  # F: control
  $F = Invoke-Case 'F' 'Control: untouched bundled Ollama (normal layout)' $srcExe
  if ($F.ServerStarted -and $F.Answered -and $F.Library -match 'CUDA') {
    Add-Outcome $F 'PASS' "Normal layout uses the NVIDIA GPU ($($F.Device)). The machine can be tested."
    if ($F.GpuMemDeltaMB -lt 800 -and -not $NoNvidia) { Say '   (note: nvidia-smi saw little extra memory use; check the numbers)' 'Yellow' }
  } else {
    $gpuMachineOk = [bool]$NoNvidia        # with -NoNvidia (script testing) carry on so every case runs
    Add-Outcome $F 'FAIL' 'Even the normal layout did not use CUDA on this PC. Driver or card problem: the GPU cases below are skipped and the result is INCONCLUSIVE.'
  }

  # A: no GPU files
  Reset-Lib
  $A = Invoke-Case 'A' 'Base copy with no GPU files' $baseExe
  if ($A.ServerStarted -and $A.Answered -and $A.Library -eq 'cpu') { Add-Outcome $A 'PASS' 'Runs on the CPU when no GPU files are present.' }
  else { Add-Outcome $A 'FAIL' 'Did not run cleanly on the CPU without GPU files.' }

  # B: empty junctions
  Reset-Lib
  New-Junction (Join-Path $LibDir 'cuda_v12') (Join-Path $EmptyDir 'cuda_v12')
  New-Junction (Join-Path $LibDir 'cuda_v13') (Join-Path $EmptyDir 'cuda_v13')
  $B = Invoke-Case 'B' 'Empty junctions (pack not downloaded yet)' $baseExe
  if ($B.ServerStarted -and $B.Answered -and $B.Library -eq 'cpu') { Add-Outcome $B 'PASS' 'Starts and answers on the CPU while the GPU folders are empty. This is the state of most customers.' }
  else { Add-Outcome $B 'FAIL' 'Ollama does not cope with empty GPU folders. The junction design would need another way.' }

  # C: CUDA 12 pack through a junction (THE KEY TEST)
  if ($gpuMachineOk) {
    Reset-Lib
    New-Junction (Join-Path $LibDir 'cuda_v12') (Join-Path $PackDir 'cuda_v12')
    New-Junction (Join-Path $LibDir 'cuda_v13') (Join-Path $EmptyDir 'cuda_v13')
    $C = Invoke-Case 'C' 'CUDA 12 pack through a junction (key test)' $baseExe
    if ($C.ServerStarted -and $C.Answered -and $C.Library -match 'CUDA') {
      $mem = ''
      if (-not $NoNvidia -and $C.GpuMemDeltaMB -lt 800) { $mem = ' But nvidia-smi saw little graphics memory used: verify.' }
      $speed = ''
      if ($F.Tps -gt 0 -and $C.Tps -gt 0) { $speed = (' Speed {0} tok/s vs {1} tok/s in the normal layout.' -f $C.Tps, $F.Tps) }
      Add-Outcome $C 'PASS' ("Uses CUDA from a folder outside the program folder ($($C.Device)).$speed$mem")
    } else { Add-Outcome $C 'FAIL' 'Did not use CUDA through the junction. Option B will not work this way.' }
  } else { Skip-Case 'C' 'CUDA 12 pack through a junction (key test)' 'Skipped: the control case did not use CUDA.' }

  # D: CUDA 13 pack through a junction
  if ($gpuMachineOk -and $hasV13) {
    Reset-Lib
    New-Junction (Join-Path $LibDir 'cuda_v12') (Join-Path $EmptyDir 'cuda_v12')
    New-Junction (Join-Path $LibDir 'cuda_v13') (Join-Path $PackDir 'cuda_v13')
    $D = Invoke-Case 'D' 'CUDA 13 pack through a junction' $baseExe
    if ($D.ServerStarted -and $D.Answered -and $D.Library -match 'CUDA') { Add-Outcome $D 'PASS' "Uses the CUDA 13 pack ($($D.Device)). Driver supports CUDA $cudaVersion." }
    else { Add-Outcome $D 'INFO' "CUDA 13 pack was not used; driver supports CUDA $cudaVersion. This is normal on older drivers: it tells you which pack this PC needs." }
  } else { Skip-Case 'D' 'CUDA 13 pack through a junction' 'Skipped (no GPU, control failed, or no cuda_v13 folder).' }

  # E: both packs
  if ($gpuMachineOk -and $hasV13) {
    Reset-Lib
    New-Junction (Join-Path $LibDir 'cuda_v12') (Join-Path $PackDir 'cuda_v12')
    New-Junction (Join-Path $LibDir 'cuda_v13') (Join-Path $PackDir 'cuda_v13')
    $E = Invoke-Case 'E' 'Both packs through junctions (download everything)' $baseExe
    Add-Outcome $E 'INFO' "With both packs, Ollama chose: $($E.Library) / $($E.Device) (library folders: $($E.LibDirs))."
  } else { Skip-Case 'E' 'Both packs through junctions' 'Skipped (no GPU, control failed, or no cuda_v13 folder).' }

  # G: pack deleted after install
  Reset-Lib
  $gone12 = Join-Path $EmptyDir 'gone12'; $gone13 = Join-Path $EmptyDir 'gone13'
  New-Junction (Join-Path $LibDir 'cuda_v12') $gone12
  New-Junction (Join-Path $LibDir 'cuda_v13') $gone13
  Remove-Item -LiteralPath $gone12, $gone13 -Recurse -Force      # the junctions now point at nothing
  $G = Invoke-Case 'G' 'Pack folder deleted after install (dangling junction)' $baseExe
  if ($G.ServerStarted -and $G.Answered -and $G.Library -eq 'cpu') { Add-Outcome $G 'PASS' 'Still starts and answers on the CPU if the GPU folder disappears.' }
  else { Add-Outcome $G 'FAIL' 'A missing GPU folder breaks Ollama. The app would need to repair or remove the junction itself.' }
  Reset-Lib

  # H: damaged pack
  if (Test-Path (Join-Path $PackDir 'cuda_v12\ggml-cuda.dll')) {
    $dam = Join-Path $DamagedDir 'cuda_v12'
    if (Test-Path $dam) { Remove-Item -LiteralPath $dam -Recurse -Force }
    New-Item -ItemType Directory -Path $DamagedDir -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $PackDir 'cuda_v12') -Destination $dam -Recurse
    [IO.File]::WriteAllBytes((Join-Path $dam 'ggml-cuda.dll'), [byte[]]@())
    New-Junction (Join-Path $LibDir 'cuda_v12') $dam
    New-Junction (Join-Path $LibDir 'cuda_v13') (Join-Path $EmptyDir 'cuda_v13')
    $H = Invoke-Case 'H' 'Damaged pack (empty ggml-cuda.dll)' $baseExe
    $noise = @($H.LogNotes | Where-Object { $_ -match 'failed to load|discovery failed|ggml-cuda' }).Count
    if ($H.ServerStarted -and $H.Answered) {
      $say = 'No message in the log: the app must check the GPU itself.'
      if ($noise) { $say = 'Ollama logs the failed GPU file (see the log notes), so the app can detect a damaged pack from the log.' }
      Add-Outcome $H 'PASS' "Does not crash with a damaged pack; ran on $($H.Library). $say"
    } else { Add-Outcome $H 'FAIL' 'A damaged GPU file stops Ollama from working. The app must verify the pack (checksum) before using it.' }
    Reset-Lib
  } else { Skip-Case 'H' 'Damaged pack' 'Skipped (ggml-cuda.dll not found in the pack).' }
}
finally {
  Stop-Ollama
  Reset-Lib
}

# ---- report -------------------------------------------------------------------------------------

Step 'Report'
$failed = @($Results | Where-Object { $_.Outcome -eq 'FAIL' })
$byId = @{}; foreach ($r in $Results) { $byId[$r.Id] = $r }
if ($byId['F'].Outcome -ne 'PASS') { $verdict = 'INCONCLUSIVE: the NVIDIA GPU did not work even in the normal layout. Fix the driver/card first, then re-run.' }
elseif ($byId['C'].Outcome -eq 'PASS' -and $byId['B'].Outcome -eq 'PASS' -and $byId['G'].Outcome -eq 'PASS' -and $byId['H'].Outcome -eq 'PASS' -and $byId['A'].Outcome -eq 'PASS') {
  $verdict = 'OPTION B MECHANISM WORKS: Ollama uses CUDA files placed outside its program folder (via a junction), copes with empty, missing and damaged GPU folders.'
} elseif ($byId['C'].Outcome -eq 'PASS') { $verdict = 'PARTLY WORKS: CUDA through a junction works, but some safety cases failed: see the FAIL lines.' }
else { $verdict = 'DOES NOT WORK as designed: CUDA was not used through a junction. See the logs.' }

$machine = [ordered]@{
  Date = (Get-Date).ToString('yyyy-MM-dd HH:mm'); Computer = $env:COMPUTERNAME
  Windows = (Get-CimInstance Win32_OperatingSystem).Caption + ' ' + (Get-CimInstance Win32_OperatingSystem).Version
  Cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
  RamGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
  NvidiaGpu = $gpuInfo; CudaVersionSupportedByDriver = $cudaVersion; Ollama = $ollamaVersion; Model = $Model
}
$report = [ordered]@{ Verdict = $verdict; Machine = $machine; Cases = $Results }
$report | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $WorkDir 'report.json') -Encoding UTF8

$lines = New-Object System.Collections.ArrayList
[void]$lines.Add('OmniRAG GPU pack test report'); [void]$lines.Add('')
foreach ($k in $machine.Keys) { [void]$lines.Add(('{0,-30}{1}' -f $k, $machine[$k])) }
[void]$lines.Add(''); [void]$lines.Add("VERDICT: $verdict"); [void]$lines.Add('')
foreach ($r in $Results) {
  [void]$lines.Add(('[{0}] Case {1}: {2}' -f $r.Outcome, $r.Id, $r.Title))
  [void]$lines.Add("      $($r.Meaning)")
  if ($r.Outcome -ne 'SKIP') {
    [void]$lines.Add(("      device: {0}   speed: {1} tok/s   GPU memory change: {2} MB   Ollama says in graphics memory: {3} MB" -f $r.Device, $r.TokensPerSec, $r.GpuMemDeltaMB, $r.OllamaVramMB))
    foreach ($n in $r.LogNotes) { [void]$lines.Add("      log: $n") }
    if ($r.Error) { [void]$lines.Add("      error: $($r.Error)") }
  }
  [void]$lines.Add('')
}
Set-Content -LiteralPath (Join-Path $WorkDir 'report.txt') -Value $lines -Encoding UTF8

Write-Host ''
Write-Host ('{0,-3}{1,-8}{2}' -f 'Id', 'Result', 'Test') -ForegroundColor White
foreach ($r in $Results) {
  $c = @{ PASS = 'Green'; FAIL = 'Red'; INFO = 'Yellow'; SKIP = 'DarkGray' }[$r.Outcome]
  Write-Host ('{0,-3}{1,-8}{2}' -f $r.Id, $r.Outcome, $r.Title) -ForegroundColor $c
}
Write-Host ''
$vc = 'Yellow'; if ($verdict -like 'OPTION B*') { $vc = 'Green' } elseif ($verdict -like 'DOES NOT*') { $vc = 'Red' }
Write-Host "VERDICT: $verdict" -ForegroundColor $vc

# ---- tidy up and package the results ------------------------------------------------------------

if (-not $KeepFiles) {
  Reset-Lib
  $stillLinked = @(Get-ChildItem -LiteralPath $BaseDir -Recurse -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint })
  if ($stillLinked.Count) { Say 'Some junctions could not be removed; the copies were NOT deleted. Remove them by hand with "rmdir".' 'Yellow' }
  else { foreach ($d in 'base', 'pack', 'empty', 'damaged') { $p = Join-Path $WorkDir $d; if (Test-Path $p) { Remove-Item -LiteralPath $p -Recurse -Force } } }
}
$zip = Join-Path $WorkDir 'omnirag-gputest-results.zip'
if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $WorkDir 'report.txt'), (Join-Path $WorkDir 'report.json'), $LogDir -DestinationPath $zip
Write-Host ''
Write-Host "Send this file back: $zip" -ForegroundColor Cyan
