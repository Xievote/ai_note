' AI Notes - double-click launcher for the native desktop app (no console window).
' Usage:
'   double click                   -> start the native desktop window
'   cscript THIS_FILE.vbs --smoke -> headless self-check (writes launcher.log)
' Uses python.exe because pywebview/WinForms runs best on the standard
' interpreter; WScript.Run with window style 0 hides the console anyway.
Option Explicit
Dim fso, ws, here, py, script, cmd, i, extra, waitFor, rc
Set fso = CreateObject("Scripting.FileSystemObject")
Set ws = CreateObject("WScript.Shell")

here = fso.GetParentFolderName(WScript.ScriptFullName)
script = here & "\launcher.py"
py = here & "\backend\.venv\Scripts\python.exe"
If Not fso.FileExists(py) Then py = here & "\backend\.venv\Scripts\pythonw.exe"

If Not fso.FileExists(script) Then
    MsgBox "launcher.py not found in " & here, 16, "AI Notes"
    WScript.Quit 1
End If
If Not fso.FileExists(py) Then
    MsgBox "Python not found. Recreate backend\.venv first:" & vbCrLf & py, 16, "AI Notes"
    WScript.Quit 1
End If

extra = ""
For i = 0 To WScript.Arguments.Count - 1
    extra = extra & " " & WScript.Arguments(i)
Next
waitFor = (WScript.Arguments.Count > 0)

cmd = """" & py & """ """ & script & """" & extra
ws.CurrentDirectory = here
If waitFor Then
    rc = ws.Run(cmd, 0, True)
    WScript.Quit rc
Else
    ws.Run cmd, 0, False
End If
