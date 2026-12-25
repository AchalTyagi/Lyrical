' Start Lyrical without a console window. Usage: run.vbs [app|settings|logs]
Option Explicit
Dim shell, files, root, python, component
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
python = files.BuildPath(root, ".venv\Scripts\pythonw.exe")
If Not files.FileExists(python) Then python = "pythonw.exe"
component = "app"
If WScript.Arguments.Count > 0 Then component = WScript.Arguments(0)
shell.CurrentDirectory = root
shell.Run """" & python & """ """ & files.BuildPath(root, "run.py") & """ " & component, 0, False
