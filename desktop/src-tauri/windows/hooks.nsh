; OmniRAG installer hooks (Tauri NSIS). Tauri inserts these macros into its own installer script.
;
; OmniRAG keeps everything it writes in C:\ProgramData\OmniRAG, shared by every Windows user of
; the PC (accounts, chats, uploads, downloaded models, licence, logs). See docs/phase7_plan.md.

; Before files are copied (install and every update): empty OmniRAG's own program sub-folders so an
; update never keeps an old version's files (e.g. old screen files with different names). They hold
; only program files; all user data lives in C:\ProgramData\OmniRAG.
!macro NSIS_HOOK_PREINSTALL
  RmDir /r "$INSTDIR\backend"
  RmDir /r "$INSTDIR\ollama"
!macroend

; After install (and after every update): create the data folder and let every local user change
; it. Without this, only the user who installed OmniRAG (as administrator) could write there.
; *S-1-5-32-545 is the built-in Users group by its fixed ID, so it works in every Windows language.
; /T also fixes the files of an existing install; /C carries on past a locked file.
!macro NSIS_HOOK_POSTINSTALL
  ReadEnvStr $0 PROGRAMDATA
  CreateDirectory "$0\OmniRAG"
  nsExec::ExecToLog 'icacls "$0\OmniRAG" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q'
  Pop $1
  DetailPrint "Data folder $0\OmniRAG ready for all users (icacls exit $1)"
!macroend

; After uninstall: the confirm page has Tauri's "Delete the application data" checkbox. When the
; customer ticks it, also remove OmniRAG's shared data folder. Never during an update (the old
; version is uninstalled with /UPDATE then), and never when the box is left unticked, so a
; reinstall keeps accounts, chats, models and the licence.
!macro NSIS_HOOK_POSTUNINSTALL
  ; Program files only: remove whatever is left in our sub-folders, then the folder if it's empty.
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
