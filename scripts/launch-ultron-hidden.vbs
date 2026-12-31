' ULTRON hidden starter.
' The Desktop shortcut and start-ultron-app.bat point here so a normal
' launch shows NO CMD/PowerShell window at all: this runs the real
' launcher (scripts\launch-ultron.ps1) completely hidden. The launcher
' itself opens a visible window only for first-run install or an error.
Option Explicit

Dim shell, fso, root, ps1, extraArgs, i, arg, cmd
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")

' This file lives in ULTRON\scripts, so the ULTRON folder is one level up.
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
ps1 = root & "\scripts\launch-ultron.ps1"

If Not fso.FileExists(ps1) Then
    MsgBox "ULTRON launcher is missing:" & vbCrLf & ps1 & vbCrLf & vbCrLf & _
           "Please re-extract the ULTRON zip over this folder, Sir.", _
           vbExclamation, "ULTRON"
    WScript.Quit 1
End If

' Only fixed flags from our own .bat files are forwarded. Anything else
' is ignored, so no outside input is ever interpolated into the command.
extraArgs = ""
For i = 0 To WScript.Arguments.Count - 1
    arg = WScript.Arguments(i)
    If StrComp(arg, "-PetOnly", vbTextCompare) = 0 Then
        extraArgs = extraArgs & " -PetOnly"
    End If
Next

' The script path is quoted, so folders with spaces and parentheses
' like Downloads\ULTRON (3) 6 META\ULTRON work.
cmd = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & ps1 & """" & extraArgs

' Window style 0 = hidden, do not wait: the launcher handles the
' backend, pet, app window, and any error window by itself.
shell.Run cmd, 0, False
