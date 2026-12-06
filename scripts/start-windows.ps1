param(
    # Start the machine API (http://127.0.0.1:8000/api/v1/docs) instead of the Twin Explorer.
    [switch]$Api
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

if (-not (Get-Command py.exe -ErrorAction SilentlyContinue)) {
    throw 'Install Python 3.12 for Windows with the Python Launcher, then run this command again.'
}

py.exe -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python 3.12 environment.' }

$python = Join-Path $PWD '.venv/Scripts/python.exe'
& $python -m pip install .
if ($LASTEXITCODE -ne 0) { throw 'Urbanium installation failed.' }

if ($Api) {
    $env:URBANIUM_HOST = '127.0.0.1'
    $env:URBANIUM_PORT = '8000'
    $env:URBANIUM_CITIES = Join-Path $PWD 'cities'
    Write-Host 'Open http://127.0.0.1:8000/api/v1/docs once the server is running. Press Ctrl+C to stop.'
    & $python -m urbanium.api
} else {
    Write-Host 'Building the twin from live sources, then serving the Twin Explorer on http://127.0.0.1:8000/'
    & $python -m urbanium.twin serve --port 8000
}
exit $LASTEXITCODE
