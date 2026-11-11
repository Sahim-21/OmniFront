; OmniRAG installer hooks for the SMALL ("download") installer variant. Same as hooks.nsh, plus the
; GPU slot: Ollama is installed WITHOUT its NVIDIA library folder, and
;     <install>\ollama\lib\ollama\cuda_v12
; is made a folder junction (a link, takes no space) to
;     C:\ProgramData\OmniRAG\gpu\cuda_v12
; which every Windows user can write. On a PC with a suitable NVIDIA card the app downloads the GPU
; files into that folder (backend/app/gpu.py); Ollama finds them through the link on its next start.
; PCs without an NVIDIA card never download them and the link points at an empty folder.
;
; Safety: `RmDir` WITHOUT /r on the link removes only the link. It is always done before any `RmDir /r`
; so the clean-up can never reach the downloaded files through it. Keep this file in step with hooks.nsh.

!macro NSIS_HOOK_PREINSTALL
  RmDir "$INSTDIR\ollama\lib\ollama\cuda_v12"
  RmDir "$INSTDIR\ollama\lib\ollama\cuda_v13"
  RmDir /r "$INSTDIR\backend"
  RmDir /r "$INSTDIR\ollama"
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ReadEnvStr $0 PROGRAMDATA
  CreateDirectory "$0\OmniRAG"
  CreateDirectory "$0\OmniRAG\gpu"
  CreateDirectory "$0\OmniRAG\gpu\cuda_v12"
  nsExec::ExecToLog 'icacls "$0\OmniRAG" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q'
  Pop $1
  DetailPrint "Data folder $0\OmniRAG ready for all users (icacls exit $1)"
  ; The GPU slot link. (A fresh install has no cuda_v12 folder yet; RmDir is a no-op then.)
  RmDir "$INSTDIR\ollama\lib\ollama\cuda_v12"
  nsExec::ExecToLog 'cmd /c mklink /J "$INSTDIR\ollama\lib\ollama\cuda_v12" "$0\OmniRAG\gpu\cuda_v12"'
  Pop $2
  DetailPrint "GPU folder link created (exit $2)"
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  RmDir "$INSTDIR\ollama\lib\ollama\cuda_v12"
  RmDir "$INSTDIR\ollama\lib\ollama\cuda_v13"
  RmDir /r "$INSTDIR\backend"
  RmDir /r "$INSTDIR\ollama"
  RmDir "$INSTDIR"
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    ReadEnvStr $0 PROGRAMDATA
    RmDir /r "$0\OmniRAG"
    DetailPrint "Removed OmniRAG data in $0\OmniRAG"
  ${EndIf}
!macroend
