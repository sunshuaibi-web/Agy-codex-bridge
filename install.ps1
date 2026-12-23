[CmdletBinding()]
param([switch]$DryRun, [switch]$InstallWakeupTask, [switch]$RebuildUI, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$py = $null
foreach ($name in 'python.exe','py.exe','python3.exe') {
    foreach ($candidate in (Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue)) {
        $exe = $candidate.Source
        if ($exe -match '[\\/]WindowsApps[\\/]python3?\.exe$') { continue }
        $prefix = @()
        if ($name -eq 'py.exe') { $prefix = @('-3') }
        try {
            $path = & $exe @prefix -I -B -c "import sys; sys.version_info >= (3,11) or sys.exit(1); import base64; print(base64.b64encode(sys.executable.encode()).decode())" 2>$null
            if ($LASTEXITCODE -ne 0 -or !$path) { continue }
            $path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($path))
            if (Test-Path -LiteralPath $path -PathType Leaf) {
                $py = $path
                break
            }
        } catch { continue }
    }
    if ($py) { break }
}
if (!$py) { throw 'Install Python 3.11+ on PATH or via py -3. Windows Store placeholders are skipped.' }
Write-Host "[PASS] Python $py"
$node = Get-Command node.exe -ErrorAction SilentlyContinue
if ($node) { Write-Host "[PASS] Node $($node.Source)" }
else { Write-Host '[WARN] No Node. A prebuilt panel is sufficient.' }
$ui = Join-Path $PSScriptRoot 'ui'
$bundle = Join-Path $ui 'dist\panel.html'
if (!$Uninstall -and ($RebuildUI -or !(Test-Path -LiteralPath $bundle))) {
    Write-Host 'Build panel with npm ci and node build.mjs'
    if (!$DryRun) {
        if (!$node) { throw 'Install Node 22+ to build the panel.' }
        Push-Location -LiteralPath $ui
        try {
            & npm.cmd ci --ignore-scripts --no-audit --no-fund
            if ($LASTEXITCODE) { throw 'npm ci failed' }
            & node.exe build.mjs
            if ($LASTEXITCODE) { throw 'Panel build failed' }
        } finally { Pop-Location }
    }
} elseif (!$Uninstall) { Write-Host '[PASS] Using offline panel from checkout' }

$flags = @()
if ($DryRun) { $flags += '--dry-run' }
if ($Uninstall) { $flags += '--remove' }
$daemon = Join-Path $PSScriptRoot 'wakeup_daemon.py'
$runArgs = '-B "' + $daemon + '" run'
$task = 'AgyCodexBridge-' + [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
if ($InstallWakeupTask) { Write-Host "Optional logon task $task" }
& $py -B -X utf8 (Join-Path $PSScriptRoot 'setup_bridge.py') @flags
if ($LASTEXITCODE -ne 0) { throw 'Configuration check failed. Resolve conflicts before retrying.' }
if ($DryRun) { return }
if ($InstallWakeupTask -or $Uninstall) {
    $old = Get-ScheduledTask -TaskName $task -TaskPath '\' -ErrorAction SilentlyContinue
    if ($old -and $old.Actions.Arguments -ne $runArgs) {
        Write-Warning 'Task belongs to a different installation. Left unchanged.'
    } elseif ($Uninstall) {
        if ($old) {
            Stop-ScheduledTask -InputObject $old
            Unregister-ScheduledTask -InputObject $old -Confirm:$false
        }
    } elseif (!$old) {
        $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
        $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
        $pythonw = Join-Path (Split-Path -Parent $py) 'pythonw.exe'
        if (!(Test-Path -LiteralPath $pythonw)) { $pythonw = $py }
        $action = New-ScheduledTaskAction -Execute $pythonw -Argument $runArgs -WorkingDirectory $PSScriptRoot
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal -Settings $settings | Out-Null
        Start-ScheduledTask -TaskName $task
    }
}
if (!$Uninstall) { Write-Host 'Run python doctor.py and restart both clients after resolving any missing CLI warnings.' }
