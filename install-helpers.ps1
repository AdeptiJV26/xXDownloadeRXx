# install-helpers.ps1 - safety helpers used by INSTALL.bat (do not run by hand)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File install-helpers.ps1 <action> [A1] [A2] [A3]
# Exit code 0 = OK. 130 = cancelled from the installer window. Anything else = problem (a message has been printed).
param(
    [string]$Action,
    [string]$A1,
    [string]$A2,
    [string]$A3,
    [string]$A4
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

function Say([string]$m) {
    Write-Host ('      ' + $m)
    # INSTALL.bat sets WDLP_LOG so everything said here also lands in install-log.txt
    if ($env:WDLP_LOG) { try { Add-Content -LiteralPath $env:WDLP_LOG -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] helper: ' + $m) } catch { } }
}

# ---------------------------------------------------------------------------------------------
# download + integrity helpers (used by the 'fetch' action)
# ---------------------------------------------------------------------------------------------
# ---------------------------------------------------------------------------------------------
# progress channel to the installer window (install-ui.ps1). INSTALL.bat sets WDLP_UIDIR when the window is
# running; without it every function below does nothing and the text view is used.
# ---------------------------------------------------------------------------------------------
function Set-UiFile([string]$name, [string[]]$lines) {
    if (-not $env:WDLP_UIDIR) { return }
    try {
        $p = Join-Path $env:WDLP_UIDIR $name
        $tmp = $p + '.new'
        [IO.File]::WriteAllLines($tmp, $lines)
        Move-Item -LiteralPath $tmp -Destination $p -Force
    } catch { }
}

# phase: download | verify | idle
function Set-UiDownload([string]$phase, [string]$label, [int64]$bytes, [int64]$total, [double]$speed, [string]$note, [string]$url) {
    $hostName = ''
    if ($url) { try { $hostName = ([Uri]$url).Host } catch { } }
    Set-UiFile 'dl.txt' @(
        ('phase=' + $phase), ('label=' + $label), ('bytes=' + $bytes), ('total=' + $total),
        ('speed=' + [int64]$speed), ('note=' + $note), ('host=' + $hostName))
}

function Test-Cancelled {
    if (-not $env:WDLP_UIDIR) { return $false }
    return (Test-Path -LiteralPath (Join-Path $env:WDLP_UIDIR 'cancel.txt'))
}

# One download through .NET, reporting bytes and speed to the window as it goes.
function Get-FileStream([string]$url, [string]$part, [string]$label, [string]$note) {
    $resp = $null; $in = $null; $fs = $null
    $done = [int64]0
    try {
        $req = [Net.HttpWebRequest]::Create($url)
        $req.UserAgent = 'Windows-DLP-installer'
        $req.Timeout = 30000
        $req.ReadWriteTimeout = 30000
        if ($req.Proxy) { try { $req.Proxy.Credentials = [Net.CredentialCache]::DefaultNetworkCredentials } catch { } }
        $resp = $req.GetResponse()
        $total = [int64]$resp.ContentLength
        $in = $resp.GetResponseStream()
        $fs = New-Object IO.FileStream($part, [IO.FileMode]::Create, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $buf = New-Object byte[] 262144
        $sw = [Diagnostics.Stopwatch]::StartNew()
        $lastMs = [int64]0
        $lastBytes = [int64]0
        $speed = [double]0
        Set-UiDownload 'download' $label 0 $total 0 $note $url
        while ($true) {
            $n = $in.Read($buf, 0, $buf.Length)
            if ($n -le 0) { break }
            $fs.Write($buf, 0, $n)
            $done += $n
            $ms = $sw.ElapsedMilliseconds
            if (($ms - $lastMs) -ge 250) {
                $inst = ($done - $lastBytes) * 1000.0 / ($ms - $lastMs)
                if ($speed -le 0) { $speed = $inst } else { $speed = (0.7 * $speed) + (0.3 * $inst) }
                $lastMs = $ms
                $lastBytes = $done
                Set-UiDownload 'download' $label $done $total $speed $note $url
                if (Test-Cancelled) { throw 'cancelled' }
            }
        }
        $fs.Flush()
        Set-UiDownload 'download' $label $done $total $speed $note $url
        if ($total -gt 0 -and $done -ne $total) {
            Say ('The download was cut off at ' + $done + ' of ' + $total + ' bytes.')
            return $false
        }
        return $true
    } catch {
        if ($_.Exception.Message -eq 'cancelled') { throw }
        Say ('Download error: ' + $_.Exception.Message)
        return $false
    } finally {
        if ($fs) { $fs.Dispose() }
        if ($in) { $in.Dispose() }
        if ($resp) { $resp.Close() }
    }
}

# curl.exe (ships with Windows 10/11) - the original method, used for the text view and as a fallback
function Get-FileCurl([string]$url, [string]$part, [bool]$quiet) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        $mode = '--progress-bar'
        if ($quiet) { $mode = '--silent' }
        & $curl.Source -L --fail --retry 3 --retry-delay 3 --connect-timeout 20 --speed-limit 10240 --speed-time 60 $mode -o $part $url
        return ($LASTEXITCODE -eq 0)
    }
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $part -TimeoutSec 600
        return $true
    } catch { return $false }
}

function Get-File([string]$url, [string]$out, [string]$label, [string]$note) {
    $part = $out + '.part'
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Force -ErrorAction SilentlyContinue }
    $ok = $false
    if ($env:WDLP_UIDIR) {
        $ok = Get-FileStream $url $part $label $note
        if (-not $ok) {
            # nothing arrived at all (proxy / TLS quirk of .NET): give curl one quiet try
            $got = [int64]0
            if (Test-Path -LiteralPath $part) { $got = (Get-Item -LiteralPath $part).Length }
            if ($got -eq 0) { $ok = Get-FileCurl $url $part $true }
        }
    } else {
        $ok = Get-FileCurl $url $part $false
    }
    if ($ok -and (Test-Path -LiteralPath $part)) {
        Move-Item -LiteralPath $part -Destination $out -Force
        return $true
    }
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force -ErrorAction SilentlyContinue }
    return $false
}

function Test-Program([string]$path, [int64]$minKB) {
    if (-not (Test-Path -LiteralPath $path)) { Say 'The file is missing.'; return $false }
    $f = Get-Item -LiteralPath $path
    if ($f.Length -lt ($minKB * 1KB)) {
        Say ('File is too small (' + [math]::Round($f.Length / 1KB) + ' KB) - the download was cut off.')
        return $false
    }
    $fs = [IO.File]::OpenRead($path)
    try { $b1 = $fs.ReadByte(); $b2 = $fs.ReadByte() } finally { $fs.Dispose() }
    if ($b1 -ne 0x4D -or $b2 -ne 0x5A) {
        Say 'The file is not a Windows program (probably an error page or a corrupted download).'
        return $false
    }
    return $true
}

function Test-ZipFile([string]$path, [string[]]$names, [int64]$minKB) {
    if (-not (Test-Path -LiteralPath $path)) { Say 'The download is missing.'; return $false }
    $len = (Get-Item -LiteralPath $path).Length
    if ($len -lt ($minKB * 1KB)) {
        Say ('The download is too small (' + [math]::Round($len / 1KB) + ' KB) - it was cut off.')
        return $false
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $z = $null
    try {
        $z = [IO.Compression.ZipFile]::OpenRead($path)
        foreach ($n in $names) {
            if (-not $n) { continue }
            $e = $z.Entries | Where-Object { $_.Name -ieq $n } | Select-Object -First 1
            if (-not $e) { Say ('The archive does not contain ' + $n); return $false }
            $s = $e.Open()
            try { $s.CopyTo([IO.Stream]::Null) } finally { $s.Dispose() }
        }
    } catch {
        Say ('The archive is damaged: ' + $_.Exception.Message)
        return $false
    } finally {
        if ($z) { $z.Dispose() }
    }
    return $true
}

# the digest GitHub recorded when the release file was uploaded (null when GitHub has none)
function Get-GitHubDigest([string]$repo, [string]$tag, [string]$asset) {
    if (-not $repo -or -not $tag -or -not $asset) { return $null }
    if ($tag -eq '@latest') { $api = 'https://api.github.com/repos/' + $repo + '/releases/latest' }
    else { $api = 'https://api.github.com/repos/' + $repo + '/releases/tags/' + $tag }
    try {
        $r = Invoke-RestMethod -UseBasicParsing -Uri $api -TimeoutSec 60 -Headers @{ 'User-Agent' = 'Windows-DLP-installer'; 'Accept' = 'application/vnd.github+json' }
        foreach ($a in $r.assets) {
            if ($a.name -eq $asset -and ([string]$a.digest) -match '^sha256:([0-9a-fA-F]{64})$') { return $Matches[1].ToLower() }
        }
    } catch { }
    return $null
}

# a SHA2-256SUMS style list published next to the release file
function Get-ListedHash([string]$listUrl, [string]$name) {
    if (-not $listUrl -or -not $name) { return $null }
    try {
        $txt = (Invoke-WebRequest -UseBasicParsing -Uri $listUrl -TimeoutSec 60).Content
        if ($txt -is [byte[]]) { $txt = [Text.Encoding]::UTF8.GetString($txt) }
        foreach ($line in ($txt -split "`n")) {
            $parts = $line.Trim() -split '\s+'
            if ($parts.Count -ge 2 -and $parts[1].TrimStart('*') -eq $name -and $parts[0] -match '^[0-9a-fA-F]{64}$') { return $parts[0].ToLower() }
        }
    } catch { }
    return $null
}

# Returns the SHA-256 a file MUST have, and where that value came from. $null when no trusted value exists.
function Get-ExpectedHash($src) {
    if ($src.sha256 -and ([string]$src.sha256) -match '^[0-9a-fA-F]{64}$') {
        return @{ hash = ([string]$src.sha256).ToLower(); from = 'pinned in components.json' }
    }
    $h = Get-GitHubDigest $src.repo $src.tag $src.asset
    if ($h) { return @{ hash = $h; from = 'GitHub release digest' } }
    $h = Get-ListedHash $src.sums $src.sums_name
    if ($h) { return @{ hash = $h; from = 'published checksum list' } }
    return $null
}

function Test-Signed([string]$path, [string]$signer) {
    $s = Get-AuthenticodeSignature -LiteralPath $path
    $st = [string]$s.Status
    if ($st -ne 'Valid') {
        Say ('Digital signature check failed (' + $st + ') - the file is corrupted, was tampered with, or Windows cannot verify it.')
        return $false
    }
    if ($signer) {
        $subj = ''
        if ($s.SignerCertificate) { $subj = [string]$s.SignerCertificate.Subject }
        if ($subj -notlike ('*' + $signer + '*')) {
            Say ('The file is signed by someone unexpected (' + $subj + ') - refusing it.')
            return $false
        }
    }
    Say ('Signature valid: ' + $signer)
    return $true
}

function Read-Components([string]$path) {
    if (-not $path) { $path = Join-Path $PSScriptRoot 'components.json' }
    try { return (Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json) }
    catch { return $null }
}

function Reach([string]$u) {
    try {
        Invoke-WebRequest -UseBasicParsing -Method Head -Uri $u -TimeoutSec 20 | Out-Null
        return $true
    } catch {
        # an HTTP error page still proves the server is reachable
        if ($_.Exception.Response) { return $true } else { return $false }
    }
}

try {
    switch ($Action) {

        # A1 = install folder. 10 = inside a zip, 11 = not writable, 12 = risky characters
        'checkpath' {
            $p = $A1
            if ($p -match '\.zip(\\|$)' -or $p -match '\\Temp\\Temp\d+_') {
                Say 'This folder is inside a ZIP file (Windows is only previewing it).'
                Say 'Right-click the zip, choose "Extract All...", then run INSTALL.bat from the extracted folder.'
                exit 10
            }
            if ($p -match '[%^&!]') {
                Say 'The folder path contains one of these characters:  %  ^  &  !'
                Say 'Batch files cannot handle them. Move the Windows-DLP folder somewhere simpler, e.g. C:\Windows-DLP'
                exit 12
            }
            $t = Join-Path $p ('.write-test-' + [guid]::NewGuid().ToString('N'))
            try {
                [IO.File]::WriteAllText($t, 'x')
                Remove-Item -LiteralPath $t -Force
            } catch {
                Say ('Windows does not let this installer write into: ' + $p)
                Say 'Move the Windows-DLP folder to a normal place (Desktop, Documents, C:\Windows-DLP) and try again.'
                exit 11
            }
            exit 0
        }

        # A1 = folder, A2 = GB needed
        'diskfree' {
            try {
                $root = [IO.Path]::GetPathRoot((Resolve-Path -LiteralPath $A1).Path)
                $d = New-Object IO.DriveInfo($root)
                $free = $d.AvailableFreeSpace
                Say ('Free space on ' + $root + ' : ' + [math]::Round($free / 1GB, 1) + ' GB (about ' + $A2 + ' GB needed)')
                if ($free -lt ([double]$A2 * 1GB)) { exit 1 }
            } catch {
                Say 'Could not measure free disk space - continuing.'
            }
            exit 0
        }

        'online' {
            $bad = @()
            foreach ($u in @('https://github.com', 'https://www.python.org', 'https://aka.ms')) {
                if (-not (Reach $u)) { $bad += $u }
            }
            if ($bad.Count -gt 0) {
                Say ('Cannot reach: ' + ($bad -join ', '))
                exit 1
            }
            exit 0
        }

        # A1 = lock file. exit 1 = lock is fresh (another installer may be running)
        'lockage' {
            if (-not (Test-Path -LiteralPath $A1)) { exit 0 }
            $age = ((Get-Date) - (Get-Item -LiteralPath $A1).LastWriteTime).TotalMinutes
            if ($age -lt 30) { exit 1 }
            exit 0
        }

        # A1 = major.minor (e.g. 3.12). Prints the folder of a registered Python of that version, if any
        'regpy' {
            $keys = @()
            $keys += ('HKCU:\Software\Python\PythonCore\' + $A1 + '\InstallPath')
            $keys += ('HKLM:\Software\Python\PythonCore\' + $A1 + '\InstallPath')
            foreach ($k in $keys) {
                try {
                    $v = (Get-ItemProperty -LiteralPath $k -ErrorAction Stop).'(default)'
                    if ($v) {
                        Write-Output ($v.TrimEnd('\'))
                        exit 0
                    }
                } catch { }
            }
            exit 0
        }

        # A1 = file, A2 = minimum size in KB, A3 = 'signed' to also check the digital signature
        'checkexe' {
            if (-not (Test-Path -LiteralPath $A1)) { Say 'The file is missing.'; exit 1 }
            $f = Get-Item -LiteralPath $A1
            if ($f.Length -lt ([int64]$A2 * 1KB)) {
                Say ('File is too small (' + [math]::Round($f.Length / 1KB) + ' KB) - the download was cut off.')
                exit 1
            }
            $fs = [IO.File]::OpenRead($A1)
            try { $b1 = $fs.ReadByte(); $b2 = $fs.ReadByte() } finally { $fs.Dispose() }
            if ($b1 -ne 0x4D -or $b2 -ne 0x5A) {
                Say 'The file is not a Windows program (probably an error page or a corrupted download).'
                exit 1
            }
            if ($A3 -eq 'signed') {
                $s = Get-AuthenticodeSignature -LiteralPath $A1
                $st = [string]$s.Status
                if ($st -ne 'Valid') {
                    Say ('Digital signature check failed (' + $st + ') - the file is corrupted or was tampered with.')
                    exit 1
                }
            }
            exit 0
        }

        # A1 = zip, A2 = comma separated names that must be inside, A3 = minimum size in KB
        'checkzip' {
            if (-not (Test-Path -LiteralPath $A1)) { Say 'The download is missing.'; exit 1 }
            $len = (Get-Item -LiteralPath $A1).Length
            if ($len -lt ([int64]$A3 * 1KB)) {
                Say ('The download is too small (' + [math]::Round($len / 1KB) + ' KB) - it was cut off.')
                exit 1
            }
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            $z = $null
            try {
                $z = [IO.Compression.ZipFile]::OpenRead($A1)
                foreach ($n in ($A2 -split ',')) {
                    if (-not $n) { continue }
                    $e = $z.Entries | Where-Object { $_.Name -ieq $n } | Select-Object -First 1
                    if (-not $e) { Say ('The archive does not contain ' + $n); exit 1 }
                    $s = $e.Open()
                    try { $s.CopyTo([IO.Stream]::Null) } finally { $s.Dispose() }
                }
            } catch {
                Say ('The archive is damaged: ' + $_.Exception.Message)
                exit 1
            } finally {
                if ($z) { $z.Dispose() }
            }
            exit 0
        }

        # A1 = file, A2 = URL of a SHA2-256SUMS style list, A3 = file name inside that list
        # exit 0 = verified, 1 = MISMATCH or no checksum available. A missing checksum is a FAILURE, never a skip.
        'sha' {
            $want = Get-ListedHash $A2 $A3
            if (-not $want) { Say 'No checksum could be obtained for this file - refusing it.'; exit 1 }
            $got = (Get-FileHash -LiteralPath $A1 -Algorithm SHA256).Hash.ToLower()
            if ($got -ne $want) {
                Say 'Checksum MISMATCH - the file is corrupted or was tampered with.'
                exit 1
            }
            Say 'Checksum verified (SHA-256).'
            exit 0
        }

        # A1 = component name in components.json, A2 = output file, A3 = components.json (optional)
        # Downloads the component from its first source that passes every check:
        #   size / program-or-zip sanity  ->  SHA-256 (pinned value, GitHub digest or published list)  or  signature.
        # exit 0 = file ready, 1 = nothing could be verified, 20 = components.json unreadable.
        'fetch' {
            $doc = Read-Components $A3
            if (-not $doc) { Say 'components.json is missing or unreadable - extract the whole zip again.'; exit 20 }
            $c = $doc.components.$A1
            if (-not $c) { Say ('components.json has no entry named ' + $A1); exit 20 }
            $minKB = [int64]$c.min_kb
            $kind = [string]$c.kind

            if ($kind -eq 'signed') {
                for ($try = 1; $try -le 3; $try++) {
                    Say ('Downloading ' + $c.label + ' (attempt ' + $try + ' of 3)')
                    if (-not (Get-File $c.url $A2 ([string]$c.label) ('Attempt ' + $try + ' of 3'))) { Say 'Download failed.'; continue }
                    Set-UiDownload 'verify' ([string]$c.label) (Get-Item -LiteralPath $A2).Length (Get-Item -LiteralPath $A2).Length 0 'Checking the digital signature' $c.url
                    if ((Test-Program $A2 $minKB) -and (Test-Signed $A2 ([string]$c.signer))) { Set-UiDownload 'idle' '' 0 0 0 '' ''; exit 0 }
                    Remove-Item -LiteralPath $A2 -Force -ErrorAction SilentlyContinue
                    Start-Sleep -Seconds 3
                }
                Set-UiDownload 'idle' '' 0 0 0 '' ''
                exit 1
            }

            $names = @(); if ($c.names) { $names = @($c.names) }
            $count = @($c.sources).Count
            $idx = 0
            foreach ($src in @($c.sources)) {
                $idx++
                $ver = ''; if ($src.version) { $ver = ' - ' + $src.version }
                Say ('Source ' + $idx + ' of ' + $count + $ver)
                for ($try = 1; $try -le 3; $try++) {
                    Say ('Downloading (attempt ' + $try + ' of 3): ' + $src.url)
                    $note = 'Source ' + $idx + ' of ' + $count + ' - attempt ' + $try + ' of 3'
                    if (-not (Get-File $src.url $A2 ([string]$c.label) $note)) { Say 'Download failed.'; Start-Sleep -Seconds 3; continue }
                    $gotLen = (Get-Item -LiteralPath $A2).Length
                    Set-UiDownload 'verify' ([string]$c.label) $gotLen $gotLen 0 'Checking the file and its SHA-256' $src.url
                    $sane = $false
                    if ($kind -eq 'zip') { $sane = Test-ZipFile $A2 $names $minKB } else { $sane = Test-Program $A2 $minKB }
                    if (-not $sane) { Remove-Item -LiteralPath $A2 -Force -ErrorAction SilentlyContinue; Start-Sleep -Seconds 3; continue }
                    $exp = Get-ExpectedHash $src
                    if (-not $exp) {
                        Say 'No trusted checksum is available for this file, so it is NOT used.'
                        Remove-Item -LiteralPath $A2 -Force -ErrorAction SilentlyContinue
                        break
                    }
                    $got = (Get-FileHash -LiteralPath $A2 -Algorithm SHA256).Hash.ToLower()
                    if ($got -eq $exp.hash) {
                        Say ('SHA-256 verified (' + $exp.from + ').')
                        Set-UiDownload 'idle' '' 0 0 0 '' ''
                        exit 0
                    }
                    Say ('Checksum MISMATCH (' + $exp.from + ') - the file is corrupted or was tampered with. It is NOT used.')
                    Remove-Item -LiteralPath $A2 -Force -ErrorAction SilentlyContinue
                    Start-Sleep -Seconds 3
                }
            }
            Say 'No source passed the integrity checks.'
            Set-UiDownload 'idle' '' 0 0 0 '' ''
            exit 1
        }

        # (maintainer tool) Downloads every pinned, versioned file once, compares it with GitHub's own digest and
        # writes its SHA-256 into components.json. After that the hash is checked on every install, so even a
        # replaced release file is refused. Rolling builds (tag 'latest') cannot be pinned and are skipped.
        'pin' {
            $mf = Join-Path $PSScriptRoot 'components.json'
            $doc = Read-Components $mf
            if (-not $doc) { Say 'components.json is missing or unreadable.'; exit 20 }
            $tmp = Join-Path ([IO.Path]::GetTempPath()) ('windlp-pin-' + [guid]::NewGuid().ToString('N'))
            New-Item -ItemType Directory -Path $tmp -Force | Out-Null
            $changed = 0
            try {
                foreach ($name in @($doc.components.PSObject.Properties.Name)) {
                    $c = $doc.components.$name
                    if (-not $c.sources) { continue }
                    foreach ($src in @($c.sources)) {
                        if (-not $src.tag -or $src.tag -eq 'latest' -or $src.tag -eq '@latest') { Say ($name + ': rolling build - cannot be pinned, skipped.'); continue }
                        if ($src.sha256) { Say ($name + ' ' + $src.tag + ': already pinned.'); continue }
                        $file = Join-Path $tmp ($name + '.download')
                        Say ($name + ' ' + $src.tag + ': downloading to measure its SHA-256...')
                        if (-not (Get-File $src.url $file)) { Say 'Download failed - not pinned.'; continue }
                        $got = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLower()
                        $gh = Get-GitHubDigest $src.repo $src.tag $src.asset
                        if ($gh -and $gh -ne $got) { Say ('MISMATCH with the GitHub digest for ' + $name + ' - NOT pinned. Try again later.'); continue }
                        if (-not $gh) { Say 'Note: GitHub has no digest for this file, so the value comes from this download alone.' }
                        $src.sha256 = $got
                        $changed++
                        Say ('Pinned ' + $name + ' ' + $src.tag + '  ' + $got)
                    }
                }
            } finally {
                Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
            }
            if ($changed -gt 0) {
                $json = $doc | ConvertTo-Json -Depth 10
                [IO.File]::WriteAllText($mf, $json, (New-Object Text.UTF8Encoding($false)))
                Say ('components.json updated (' + $changed + ' value(s) written).')
            } else {
                Say 'Nothing to change.'
            }
            exit 0
        }

        # A1 = component, A2 = field name. Prints one top-level value from components.json (empty when absent).
        'field' {
            $doc = Read-Components $A3
            if ($doc) {
                $c = $doc.components.$A1
                if ($c -and $c.$A2) { Write-Output ([string]$c.$A2) }
            }
            exit 0
        }

        # A1 = zip, A2 = comma separated names, A3 = staging folder (emptied first)
        'extract' {
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            if (Test-Path -LiteralPath $A3) { Remove-Item -LiteralPath $A3 -Recurse -Force }
            New-Item -ItemType Directory -Path $A3 -Force | Out-Null
            $z = [IO.Compression.ZipFile]::OpenRead($A1)
            try {
                foreach ($n in ($A2 -split ',')) {
                    if (-not $n) { continue }
                    $e = $z.Entries | Where-Object { $_.Name -ieq $n } | Select-Object -First 1
                    if (-not $e) { throw ('missing ' + $n) }
                    [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $A3 $n), $true)
                }
            } finally {
                $z.Dispose()
            }
            exit 0
        }

        # A1 = folder with the already-tested new files, A2 = comma separated names, A3 = destination
        # The old file is renamed to *.bak first and put back automatically if anything goes wrong.
        'install' {
            foreach ($n in ($A2 -split ',')) {
                if (-not $n) { continue }
                $src = Join-Path $A1 $n
                $dst = Join-Path $A3 $n
                $new = $dst + '.new'
                $bak = $dst + '.' + (Get-Date -Format 'yyyyMMddHHmmss') + '.bak'
                Copy-Item -LiteralPath $src -Destination $new -Force
                if (Test-Path -LiteralPath $dst) { Move-Item -LiteralPath $dst -Destination $bak -Force }
                try {
                    Move-Item -LiteralPath $new -Destination $dst -Force
                } catch {
                    if (Test-Path -LiteralPath $bak) { Move-Item -LiteralPath $bak -Destination $dst -Force }
                    throw
                }
            }
            exit 0
        }

        # A1 = bin folder, A2 = comma separated names. Heals an interrupted swap and removes old backups.
        'recover' {
            foreach ($n in ($A2 -split ',')) {
                if (-not $n) { continue }
                $dst = Join-Path $A1 $n
                $baks = @(Get-ChildItem -LiteralPath $A1 -Filter ($n + '.*.bak') -ErrorAction SilentlyContinue |
                          Sort-Object LastWriteTime -Descending)
                if (-not (Test-Path -LiteralPath $dst) -and $baks.Count -gt 0) {
                    Move-Item -LiteralPath $baks[0].FullName -Destination $dst -Force
                    Say ('Restored ' + $n + ' from its backup (an earlier install was interrupted).')
                }
                if (Test-Path -LiteralPath $dst) {
                    foreach ($b in $baks) {
                        try { Remove-Item -LiteralPath $b.FullName -Force } catch { }
                    }
                }
                Get-ChildItem -LiteralPath $A1 -Filter ($n + '.new') -ErrorAction SilentlyContinue |
                    ForEach-Object { try { Remove-Item -LiteralPath $_.FullName -Force } catch { } }
            }
            exit 0
        }

        # Writes what Windows has registered for Python into the log (used when the Python step fails)
        'pyinfo' {
            foreach ($k in @('HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore', 'HKLM:\Software\WOW6432Node\Python\PythonCore')) {
                try {
                    foreach ($sub in (Get-ChildItem -LiteralPath $k -ErrorAction Stop)) {
                        try {
                            $ip = (Get-ItemProperty -LiteralPath ($sub.PSPath + '\InstallPath') -ErrorAction Stop).'(default)'
                            Say ('registered Python ' + $sub.PSChildName + ' (' + $k.Substring(0, 4) + '): ' + $ip + '   folder exists: ' + (Test-Path -LiteralPath $ip))
                        } catch { Say ('registered Python ' + $sub.PSChildName + ' (' + $k.Substring(0, 4) + '): no InstallPath') }
                    }
                } catch { }
            }
            foreach ($u in @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall', 'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall')) {
                try {
                    foreach ($e in (Get-ChildItem -LiteralPath $u -ErrorAction Stop)) {
                        try {
                            $p = Get-ItemProperty -LiteralPath $e.PSPath -ErrorAction Stop
                            if ($p.DisplayName -and ($p.DisplayName -like 'Python 3*')) {
                                Say ('apps entry (' + $u.Substring(0, 4) + '): ' + $p.DisplayName + ' | ' + $p.DisplayVersion + ' | ' + $p.InstallLocation + ' | ' + $p.UninstallString)
                            }
                        } catch { }
                    }
                } catch { }
            }
            exit 0
        }

        # A1 = file (wildcards allowed), A2 = number of lines: writes the end of the newest matching file into the log
        'tail' {
            $f = Get-ChildItem -Path $A1 -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
            if (-not $f) { Say ('(no file ' + $A1 + ')'); exit 0 }
            Say ('last lines of ' + $f.Name + ':')
            Get-Content -LiteralPath $f.FullName -Tail ([int]$A2) -ErrorAction SilentlyContinue | ForEach-Object { Say ('  ' + $_) }
            exit 0
        }

        # A1 = folder | desktop | hasdesktop, A2 = install folder. A failed shortcut never stops the install.
        'shortcut' {
            $desk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Windows-DLP.lnk'
            if ($A1 -eq 'hasdesktop') { if (Test-Path -LiteralPath $desk) { exit 0 } else { exit 1 } }
            try {
                $sh = New-Object -ComObject WScript.Shell
                $ico = Join-Path $A2 'assets\arc-reactor.ico'
                if ($A1 -eq 'desktop') {
                    $lnk = $sh.CreateShortcut($desk)
                    $lnk.TargetPath = Join-Path $A2 'python\pythonw.exe'
                    $lnk.Arguments = '"' + (Join-Path $A2 'app.py') + '"'
                } else {
                    $lnk = $sh.CreateShortcut((Join-Path $A2 'Windows-DLP.lnk'))
                    $lnk.TargetPath = Join-Path $A2 'START.bat'
                    $lnk.WindowStyle = 7
                }
                $lnk.WorkingDirectory = $A2
                if (Test-Path -LiteralPath $ico) { $lnk.IconLocation = $ico + ',0' }
                $lnk.Save()
            } catch { Say ('Could not create the shortcut: ' + $_.Exception.Message) }
            exit 0
        }

        # A1 = hide | show. Hides or shows THIS console; A2 = the window's folder, told the handle for 'See terminal log'.
        'console' {
            try {
                Add-Type -Namespace WinDlp -Name Con -MemberDefinition '[DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow(); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd); [DllImport("user32.dll")] public static extern IntPtr GetSystemMenu(IntPtr h, bool revert); [DllImport("user32.dll")] public static extern bool DeleteMenu(IntPtr m, uint pos, uint flags);'
                $h = [WinDlp.Con]::GetConsoleWindow()
                if ($h -ne [IntPtr]::Zero) {
                    if ($A1 -eq 'hide') {
                        # the terminal's X would kill the install half way, so it is taken away
                        [void][WinDlp.Con]::DeleteMenu([WinDlp.Con]::GetSystemMenu($h, $false), 0xF060, 0)
                        [void][WinDlp.Con]::ShowWindow($h, 0)
                        if ($A2) { [IO.File]::WriteAllText((Join-Path $A2 'console.txt'), [string]$h.ToInt64()) }
                    } else {
                        [void][WinDlp.Con]::ShowWindow($h, 9)
                    }
                }
            } catch { Say ('Could not switch the terminal window: ' + $_.Exception.Message) }
            exit 0
        }

        default {
            Say ('Unknown helper action: ' + $Action)
            exit 98
        }
    }
} catch {
    if ($_.Exception.Message -eq 'cancelled') {
        Say 'Cancelled from the installer window.'
        Set-UiDownload 'idle' '' 0 0 0 '' ''
        exit 130
    }
    Say ('Error: ' + $_.Exception.Message)
    exit 99
}
exit 0
