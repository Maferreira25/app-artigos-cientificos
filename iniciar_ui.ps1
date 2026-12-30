$ErrorActionPreference = 'SilentlyContinue'
$base = 'd:\App_Artigos_Cientificos'
$python = Join-Path $base '.venv\Scripts\python.exe'
$url = 'http://127.0.0.1:8000'

function Test-ServerUp {
    try {
        $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
        return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
    } catch {
        return $false
    }
}

if (-not (Test-ServerUp)) {
    Start-Process -FilePath $python `
        -ArgumentList '-m', 'uvicorn', 'src.web:app', '--host', '127.0.0.1', '--port', '8000' `
        -WorkingDirectory $base `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $base 'output\ui_server.log') `
        -RedirectStandardError (Join-Path $base 'output\ui_server_err.log') | Out-Null

    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-ServerUp) { break }
    }
}

Start-Process $url
