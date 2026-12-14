# Start Eternal Library, wait until it answers, then open it in the browser
# named in browser.txt (next to this file). If the app already runs, only open
# the browser.
param([switch]$Quiet)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$url = "http://127.0.0.1:8181"
$env:LNCRAWL_DATA_PATH = Join-Path $root ".data"

function Test-App {
    try {
        $r = Invoke-WebRequest -Uri "$url/health" -UseBasicParsing -TimeoutSec 3
        return $r.StatusCode -eq 200
    } catch {
        return $false
    }
}

function Get-Browser {
    $known = [ordered]@{
        chrome  = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
        brave   = "$env:ProgramFiles\BraveSoftware\Brave-Browser\Application\brave.exe"
        edge    = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
        firefox = "$env:ProgramFiles\Mozilla Firefox\firefox.exe"
    }
    $value = ""
    $cfg = Join-Path $root "browser.txt"
    if (Test-Path $cfg) {
        $line = Get-Content $cfg |
            Where-Object { $_.Trim() -and -not $_.TrimStart().StartsWith("#") } |
            Select-Object -First 1
        if ($line) { $value = $line.Trim() }
    }
    # A full path wins; then a known name; then the first installed browser.
    if ($value -and (Test-Path $value)) { return $value }
    if ($value -and $known.Contains($value.ToLower())) {
        $path = $known[$value.ToLower()]
        if (Test-Path $path) { return $path }
    }
    foreach ($path in $known.Values) {
        if (Test-Path $path) { return $path }
    }
    return $null
}

function Open-App {
    $browser = Get-Browser
    if ($browser) {
        Start-Process -FilePath $browser -ArgumentList $url
    } else {
        Start-Process $url
    }
}

function Show-Message($text, $icon) {
    if ($Quiet) { Write-Host $text; return }
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show($text, "Eternal Library", "OK", $icon) | Out-Null
}

if (Test-App) {
    if (-not $Quiet) { Open-App }
    exit 0
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Show-Message "Python was not found here:`n$python`n`nThe app cannot start." "Error"
    exit 1
}

$logs = Join-Path $root "logs"
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$out = Join-Path $logs "server.log"
$err = Join-Path $logs "server.err.log"

Start-Process -FilePath $python `
    -ArgumentList "-m", "lncrawl", "server", "--port", "8181" `
    -WorkingDirectory $root `
    -WindowStyle Hidden `
    -RedirectStandardOutput $out `
    -RedirectStandardError $err

for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    if (Test-App) {
        if (-not $Quiet) { Open-App }
        exit 0
    }
}

Show-Message "The app did not start in 60 seconds.`n`nRead this file:`n$err" "Error"
exit 1
