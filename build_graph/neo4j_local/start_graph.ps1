$ErrorActionPreference = 'Stop'
$python = (Get-Command python).Source
Start-Process -FilePath $python -ArgumentList @('"' + (Join-Path $PSScriptRoot 'start_graph.py') + '"') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $PSScriptRoot 'start_stdout.log') -RedirectStandardError (Join-Path $PSScriptRoot 'start_stderr.log')
