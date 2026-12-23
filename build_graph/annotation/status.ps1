param([string]$RunDir = '')
$ErrorActionPreference = 'Stop'
if (-not $RunDir) {
    $RunDir = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'current_run.txt') -Encoding UTF8 -Raw).Trim()
}
$states = @(Get-ChildItem -LiteralPath (Join-Path $RunDir 'state') -Filter '*.json' -ErrorAction SilentlyContinue | ForEach-Object {
    Get-Content -LiteralPath $_.FullName -Encoding UTF8 -Raw | ConvertFrom-Json
})
$valid = @($states | Where-Object { $_.status -eq 'VALIDATED' })
$failed = @($states | Where-Object { $_.status -eq 'FAILED' })
$total = 5183
$percent = 100.0 * $valid.Count / $total
$filled = [Math]::Min(30, [int][Math]::Floor(30 * $valid.Count / $total))
$bar = ('#' * $filled) + ('-' * (30 - $filled))
Write-Output ('Annotation [{0}] {1}/{2} ({3:N2}%) | failed={4}' -f $bar,$valid.Count,$total,$percent,$failed.Count)
Write-Output ('Findings: {0}' -f (($valid | Measure-Object -Property finding_count -Sum).Sum))
Write-Output ('Run: {0}' -f $RunDir)
if (Test-Path -LiteralPath (Join-Path $RunDir 'live_status.json')) {
    $live = Get-Content -LiteralPath (Join-Path $RunDir 'live_status.json') -Encoding UTF8 -Raw | ConvertFrom-Json
    Write-Output ('Last heartbeat: {0} | phase={1}' -f $live.time,$live.phase)
}
$auditDir = Join-Path $RunDir 'claim_audit'
$audited = 0
if (Test-Path -LiteralPath $auditDir) {
    $auditFiles = @(Get-ChildItem -LiteralPath $auditDir -Filter '*.json')
    foreach ($auditFile in $auditFiles) {
        $entry = Get-Content -LiteralPath $auditFile.FullName -Encoding UTF8 -Raw | ConvertFrom-Json
        if ($entry.status -eq 'VALIDATED') { $audited++ }
    }
}
Write-Output ('Training claim coverage audits: {0}/50' -f $audited)
if (Test-Path -LiteralPath (Join-Path $RunDir 'final_status.json')) {
    Write-Output 'Last recorded exit state (check whether a resume is now running):'
    Get-Content -LiteralPath (Join-Path $RunDir 'final_status.json') -Encoding UTF8 -Raw
}
Write-Output 'Latest events:'
Get-Content -LiteralPath (Join-Path $RunDir 'progress.log') -Encoding UTF8 -Tail 3
