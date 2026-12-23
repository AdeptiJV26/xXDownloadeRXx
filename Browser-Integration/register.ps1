# Registers (or removes) the Windows-DLP browser helper for the CURRENT USER only. No admin rights needed.
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$extId = 'oeleeaiajmphmddfkiekimfgicnapbpe'          # fixed by the "key" inside Chrome-Extension\manifest.json
$hostName = 'com.windlp.host'
$manifest = Join-Path $here "$hostName.json"
$keys = @(
  "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$hostName",
  "HKCU:\Software\Microsoft\Edge\NativeMessagingHosts\$hostName",
  "HKCU:\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\$hostName")
$proto = 'HKCU:\Software\Classes\windlp'

if ($Remove) {
  foreach ($k in $keys) { Remove-Item $k -Recurse -Force -ErrorAction SilentlyContinue }
  Remove-Item $proto -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item $manifest -Force -ErrorAction SilentlyContinue
  Write-Host 'Browser integration removed.'
  return
}

$hostBat = Join-Path $here 'host.bat'
$json = [ordered]@{
  name = $hostName
  description = 'Windows-DLP helper: passes links from the browser extension to the app'
  path = $hostBat
  type = 'stdio'
  allowed_origins = @("chrome-extension://$extId/")
} | ConvertTo-Json
[IO.File]::WriteAllText($manifest, $json, (New-Object Text.UTF8Encoding($false)))
foreach ($k in $keys) {
  New-Item -Path $k -Force | Out-Null
  Set-ItemProperty -Path $k -Name '(default)' -Value $manifest
}

# windlp://add?url=...  (fallback without the extension; the app asks before adding anything)
$py = Join-Path (Split-Path -Parent $here) 'python\python.exe'
New-Item -Path "$proto\shell\open\command" -Force | Out-Null
Set-ItemProperty -Path $proto -Name '(default)' -Value 'URL:Windows-DLP link'
New-ItemProperty -Path $proto -Name 'URL Protocol' -Value '' -Force | Out-Null
$cmd = '"' + $py + '" "' + (Join-Path $here 'bridge.py') + '" "%1"'
Set-ItemProperty -Path "$proto\shell\open\command" -Name '(default)' -Value $cmd
Write-Host 'Browser integration installed for Chrome, Edge and Brave.'
