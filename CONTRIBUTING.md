# Contributing to Lyrical

## Development setup

Use Windows 10 or later with Python 3.13.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Double-click `run.vbs` to launch Lyrical silently, or use `run.vbs settings`
or `run.vbs logs` for the other components.

Run the app and settings editor from the project directory:

```powershell
.\.venv\Scripts\python.exe run.py app
.\.venv\Scripts\python.exe run.py settings
.\.venv\Scripts\python.exe run.py logs
```

## Before submitting

- Keep changes focused and describe the user-visible behavior.
- Preserve `settings.json` as local-only state; update `default_settings.json`
  when adding or changing shipped defaults.
- Compile Python sources with `python -m compileall -q .`.
- Test the affected UI on Windows, including Settings navigation and reset behavior.
- Do not commit secrets, personal paths, local databases, logs, or `.venv`.
