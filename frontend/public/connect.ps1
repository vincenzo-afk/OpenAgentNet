# Connects this computer to your others through InterAgent Protocol: https://interagentprotocol.vercel.app/connect
# It puts one small program into .interagentprotocol\app in your user folder and starts it. Remove that folder to undo it.
& {
  $ErrorActionPreference = 'Stop'
  $dir = Join-Path $HOME '.interagentprotocol'
  $app = Join-Path $dir 'app'
  $exe = Join-Path $app 'Scripts\python.exe'
  $from = 'iap-mcp @ https://github.com/vincenzo-afk/InterAgent-Protocol/archive/refs/heads/main.zip#subdirectory=mcp-server'
  New-Item -ItemType Directory -Force $dir | Out-Null
  Write-Host 'Getting ready. The first time takes about a minute.'

  function Test-Exit($what) { if ($LASTEXITCODE -ne 0) { throw "$what did not work. Run the command again, or see https://interagentprotocol.vercel.app/connect" } }

  $python = $null
  foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $more = @($c | Select-Object -Skip 1)
    try { $ok = & $c[0] @more -c "import sys, venv, ensurepip; print(sys.version_info >= (3, 11))" } catch { $ok = '' }
    if ("$ok" -eq 'True') { $python = $c; break }
  }

  if ($python) {
    $more = @($python | Select-Object -Skip 1)
    if (-not (Test-Path $exe)) { & $python[0] @more -m venv $app; Test-Exit 'Making a place for the program' }
    & $exe -m pip install --quiet --disable-pip-version-check --upgrade --force-reinstall --no-deps $from; Test-Exit 'Installing'
    & $exe -m pip install --quiet --disable-pip-version-check $from; Test-Exit 'Installing'
  } else {
    # No Python 3.11 or newer here: uv, from its makers, brings one that only this program uses.
    $uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
    if (-not $uv) {
      $uv = Join-Path $dir 'uv\uv.exe'
      if (-not (Test-Path $uv)) {
        $env:UV_INSTALL_DIR = Join-Path $dir 'uv'; $env:UV_NO_MODIFY_PATH = '1'
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression | Out-Null
        Remove-Item Env:UV_INSTALL_DIR, Env:UV_NO_MODIFY_PATH -ErrorAction SilentlyContinue
      }
    }
    if (-not (Test-Path $exe)) { & $uv venv --quiet --python 3.12 $app; Test-Exit 'Making a place for the program' }
    & $uv pip install --quiet --python $exe --reinstall-package iap-mcp $from; Test-Exit 'Installing'
  }

  $env:IAP_BASE_URL = 'https://interagentprotocol.vercel.app/v1'
  & (Join-Path $app 'Scripts\iap-agent.exe') connect
}
