$ErrorActionPreference = "SilentlyContinue"

$pythonw = Resolve-Path ".\.venv\Scripts\pythonw.exe"
if (-not $pythonw) {
    exit 0
}

Get-CimInstance Win32_Process |
    Where-Object { $_.ExecutablePath -eq $pythonw.Path } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
