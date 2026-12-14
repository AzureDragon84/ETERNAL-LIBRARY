# Stop Eternal Library: stop the server that holds port 8181 and every
# lncrawl server process started from this folder.
param([switch]$Quiet)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = 8181

function Show-Message($text) {
    if ($Quiet) { Write-Host $text; return }
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($text, "Eternal Library", "OK", "Information") | Out-Null
}

$targets = New-Object System.Collections.Generic.List[int]

# The process that holds the port right now.
Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    ForEach-Object { $targets.Add([int]$_) }

# Any server process for this app: the listener, its launcher, or one that lost
# the port. Matched by the command line so no other program is touched.
Get-CimInstance Win32_Process -Filter "Name like '%python%' or Name like '%uv%'" -ErrorAction SilentlyContinue |
    Where-Object {
        $_.CommandLine -and
        $_.CommandLine -match "lncrawl\s+server" -and
        ($_.CommandLine -match "--port\s+$port" -or $_.CommandLine -match [regex]::Escape($root))
    } |
    ForEach-Object { $targets.Add([int]$_.ProcessId) }

$stopped = 0
foreach ($procId in ($targets | Sort-Object -Unique)) {
    if ($procId -and $procId -ne $PID) {
        try {
            Stop-Process -Id $procId -Force -ErrorAction Stop
            $stopped++
        } catch {
            # Already gone, or not ours to stop.
        }
    }
}

Start-Sleep -Seconds 1
$stillUp = $null -ne (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)

if ($stillUp) {
    Show-Message "Something still uses port $port and could not be stopped.`nUse Task Manager to end it."
} elseif ($stopped -gt 0) {
    Show-Message "Eternal Library is stopped. You can close the browser tab."
} else {
    Show-Message "Eternal Library is not running."
}
