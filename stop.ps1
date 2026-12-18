# Closes the Mantella server. It is asked to close, as closing its window by hand would, so its clean-up runs
# (Singing Settler's own songs go back in their folder, what it keeps is saved). A server that has not closed in
# MANTELLA_STOP_WAIT seconds (30) is closed by force. Another program on the port is never closed.
param([int]$Port = 0)

if (-not $Port) { $Port = if ($env:MANTELLA_PORT) { [int]$env:MANTELLA_PORT } else { 4999 } }
$wait = if ($env:MANTELLA_STOP_WAIT) { [int]$env:MANTELLA_STOP_WAIT } else { 30 }

$owners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique)
if (-not $owners) {
    Write-Host "Mantella is not running (nothing is on port $Port)."
    exit 0
}

# the server is known by its answer; one that does not answer at all, by its Python running main.py
$answered = $false
try {
    $reply = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$Port/stop" -Headers @{ 'X-Mantella-Stop' = '1' } `
        -TimeoutSec 10
    $answered = ($reply.stopping -eq $true)
} catch {
    $status = $null
    if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode }
    if ($status) {
        Write-Host "The program on port $Port is not Mantella (it answered $status), so it was left running."
        exit 1
    }
}

$mantella = @($owners | Where-Object {
    $answered -or ((Get-CimInstance Win32_Process -Filter "ProcessId=$_" -ErrorAction SilentlyContinue).CommandLine -match 'main\.py')
})
if (-not $mantella) {
    Write-Host "The program on port $Port is not Mantella, so it was left running."
    exit 1
}
if ($answered) { Write-Host "Mantella is closing..." } else { Write-Host "Mantella did not answer." }

$deadline = (Get-Date).AddSeconds($wait)
do {
    $left = @($mantella | Where-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue })
    if (-not $left) {
        Write-Host "Mantella closed."
        exit 0
    }
    Start-Sleep -Milliseconds 500
} while ((Get-Date) -lt $deadline)

foreach ($p in $left) { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue }
Write-Host "Mantella had not closed after $wait seconds, so it was closed by force."
exit 0
