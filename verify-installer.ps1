# verify-installer.ps1 - checks that every program file of Windows-DLP is present and untouched, and repairs it.
# Start it with Verify-Installer.bat (double-click). It is separate from INSTALL.bat on purpose: it only looks at the
# installer's OWN files (scripts, app code, extension, components.json). Downloaded tools in python\ and bin\ are
# INSTALL.bat's job; this only tells you whether they are there.
#
#   Verify-Installer.bat                  look, explain, ask before changing anything
#   Verify-Installer.bat -CheckOnly       look only. Exit code 0 = all fine, 1 = something is missing or changed
#   Verify-Installer.bat -Auto            repair without asking (for scripts)
#   Verify-Installer.bat -Source <zip>    where to take clean files from (a Windows-DLP zip, or an https address)
#   -ManifestSha256 <hex>                 the SHA-256 of integrity-manifest.json as published by whoever gave you the app
#   -NoPause                              do not wait for Enter at the end
#
# How it decides:
#   * every file in integrity-manifest.json is compared by size and SHA-256
#   * a few bad files            -> REPAIR: only those files are replaced
#   * many bad files, or the manifest itself is damaged -> REPLACE AS A WHOLE: every program file is put back from a clean copy
#   * clean files come from a Windows-DLP zip: the one you name, one found next to this folder / in Downloads / Desktop /
#     Documents, or a download address (integrity-manifest.json "source_url", or the update address in update-config.json).
#     A zip is only used when EVERY file it supplies matches the manifest exactly; otherwise it is ignored.
#   * nothing is deleted: replaced files go to integrity-backup\<time>\, unknown program files to integrity-quarantine\<time>\.
#     If anything fails half way, the files already swapped are put back.
#
# Exit codes: 0 fine or repaired, 1 still not fine / check found problems, 2 no clean source found, 3 stopped or failed.
# Keep this file plain ASCII (Windows PowerShell 5.1 reads a file without a BOM as ANSI).
param(
    [string]$Source,
    [string]$ManifestSha256,
    [switch]$CheckOnly,
    [switch]$Auto,
    [switch]$NoPause
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$Root = $PSScriptRoot
$LogFile = Join-Path $Root 'verify-log.txt'
$Stage = Join-Path $Root '_integrity_stage'
$ManifestName = 'integrity-manifest.json'
$ScriptExt = @('.bat', '.cmd', '.ps1', '.py', '.js', '.vbs', '.exe', '.dll', '.pyd', '.hta', '.jar', '.lnk')
$TempFiles = New-Object System.Collections.ArrayList

# ---------------------------------------------------------------------------------------------------------
# output
# ---------------------------------------------------------------------------------------------------------
function Say([string]$m, [string]$color = 'Gray') {
    Write-Host $m -ForegroundColor $color
    try { Add-Content -LiteralPath $LogFile -Value ('[' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '] ' + $m) } catch { }
}

function Cleanup {
    try { if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force } } catch { }
    foreach ($t in $TempFiles) { try { Remove-Item -LiteralPath $t -Force } catch { } }
}

function Finish([int]$code) {
    Cleanup
    if (-not $NoPause -and -not $Auto) {
        Write-Host ''
        [void](Read-Host 'Press Enter to close')
    }
    exit $code
}

function Confirm-Yes([string]$question) {
    if ($Auto) { return $true }
    $a = Read-Host ($question + ' [Y/n]')
    return ($a.Trim() -eq '' -or $a.Trim() -match '^(y|yes)$')
}

# ---------------------------------------------------------------------------------------------------------
# hashing and paths
# ---------------------------------------------------------------------------------------------------------
function Get-Sha256([string]$path) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $fs = $null
    try {
        $fs = New-Object IO.FileStream($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        $b = $sha.ComputeHash($fs)
        return (([BitConverter]::ToString($b)) -replace '-', '').ToLower()
    } finally {
        if ($fs) { $fs.Dispose() }
        $sha.Dispose()
    }
}

function Get-BytesSha256([byte[]]$bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return (([BitConverter]::ToString($sha.ComputeHash($bytes))) -replace '-', '').ToLower() }
    finally { $sha.Dispose() }
}

# a manifest path must be a plain relative path with '/' separators - never absolute, never '..'
function Test-RelPath([string]$rel) {
    if (-not $rel) { return $false }
    if ($rel.StartsWith('/') -or $rel.Contains('\') -or $rel.Contains(':')) { return $false }
    foreach ($seg in $rel.Split('/')) {
        if ($seg -eq '' -or $seg -eq '.' -or $seg -eq '..') { return $false }
    }
    return $true
}

function Get-LocalPath([string]$base, [string]$rel) {
    return (Join-Path $base ($rel.Replace('/', '\')))
}

function New-ParentFolder([string]$file) {
    $dir = Split-Path -Parent $file
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
}

# ---------------------------------------------------------------------------------------------------------
# the manifest
# ---------------------------------------------------------------------------------------------------------
function ConvertTo-Manifest([string]$text) {
    $j = $null
    try { $j = $text | ConvertFrom-Json } catch { return $null }
    if (-not $j -or -not $j.files) { return $null }
    $list = New-Object System.Collections.ArrayList
    $seen = @{}
    foreach ($f in @($j.files)) {
        $p = [string]$f.path
        $h = ([string]$f.sha256).ToLower()
        if (-not (Test-RelPath $p)) { return $null }
        if ($h -notmatch '^[0-9a-f]{64}$') { return $null }
        if ($seen.ContainsKey($p.ToLower())) { return $null }
        $seen[$p.ToLower()] = $true
        [void]$list.Add([pscustomobject]@{ Path = $p; Sha = $h; Size = [int64]$f.size })
    }
    if ($list.Count -lt 5) { return $null }
    return [pscustomobject]@{ Files = $list; Version = [string]$j.app_version; SourceUrl = [string]$j.source_url }
}

function Read-LocalManifest {
    $p = Join-Path $Root $ManifestName
    if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { return @{ ok = $false; why = ($ManifestName + ' is missing') } }
    try {
        $bytes = [IO.File]::ReadAllBytes($p)
        $txt = [Text.Encoding]::UTF8.GetString($bytes).TrimStart([char]0xFEFF)
        $m = ConvertTo-Manifest $txt
    } catch { $m = $null }
    if (-not $m) { return @{ ok = $false; why = ($ManifestName + ' is damaged or unreadable') } }
    return @{ ok = $true; m = $m; sha = (Get-BytesSha256 $bytes) }
}

# ---------------------------------------------------------------------------------------------------------
# checking this folder
# ---------------------------------------------------------------------------------------------------------
function Test-Files($manifest) {
    $res = New-Object System.Collections.ArrayList
    foreach ($e in $manifest.Files) {
        $full = Get-LocalPath $Root $e.Path
        $st = 'ok'
        $why = ''
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) {
            $st = 'missing'
        } else {
            $len = (Get-Item -LiteralPath $full).Length
            if ($len -ne $e.Size) {
                $st = 'modified'
                $why = 'size ' + $len + ' instead of ' + $e.Size
            } else {
                $got = ''
                try { $got = Get-Sha256 $full } catch { $why = 'cannot be read' }
                if ($got -ne $e.Sha) {
                    $st = 'modified'
                    if (-not $why) { $why = 'content differs' }
                }
            }
        }
        [void]$res.Add([pscustomobject]@{ Path = $e.Path; Sha = $e.Sha; Status = $st; Why = $why })
    }
    return $res
}

# program-type files inside the managed folders that the manifest does not know about
function Find-Extras($manifest) {
    $known = @{}
    $managed = @{}
    foreach ($e in $manifest.Files) {
        $known[$e.Path.ToLower()] = $true
        if ($e.Path.Contains('/')) { $managed[$e.Path.Split('/')[0]] = $true }
    }
    $found = New-Object System.Collections.ArrayList
    $files = New-Object System.Collections.ArrayList
    foreach ($f in @(Get-ChildItem -LiteralPath $Root -File -Force -ErrorAction SilentlyContinue)) { [void]$files.Add($f) }
    foreach ($d in $managed.Keys) {
        $dir = Join-Path $Root $d
        if (Test-Path -LiteralPath $dir) {
            foreach ($f in @(Get-ChildItem -LiteralPath $dir -Recurse -File -Force -ErrorAction SilentlyContinue)) { [void]$files.Add($f) }
        }
    }
    $rootLen = $Root.TrimEnd('\').Length + 1
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($rootLen).Replace('\', '/')
        if ($rel -match '(^|/)__pycache__/') { continue }
        if ($known.ContainsKey($rel.ToLower())) { continue }
        if ($rel -ieq $ManifestName) { continue }
        if ($ScriptExt -notcontains $f.Extension.ToLower()) { continue }
        if ($f.Name -eq 'Windows-DLP.lnk') { continue }   # the arc reactor shortcut INSTALL.bat makes on this PC
        [void]$found.Add($rel)
    }
    return $found
}

function Show-Runtime {
    $items = @(
        @('python\pythonw.exe', 1), @('bin\yt-dlp.exe', 3000000), @('bin\ffmpeg.exe', 10000000),
        @('bin\ffprobe.exe', 10000000), @('bin\deno.exe', 10000000)
    )
    $miss = @()
    foreach ($it in $items) {
        $p = Join-Path $Root $it[0]
        if (-not (Test-Path -LiteralPath $p) -or (Get-Item -LiteralPath $p).Length -lt $it[1]) { $miss += $it[0] }
    }
    if ($miss.Count -gt 0) {
        Say ('Downloaded components missing or cut off: ' + ($miss -join ', ') + '  ->  run INSTALL.bat, it fetches and verifies them.') 'Yellow'
    } else {
        Say 'Downloaded components (python, yt-dlp, ffmpeg, ffprobe, deno) are present.' 'Green'
    }
}

# ---------------------------------------------------------------------------------------------------------
# finding and checking a clean copy
# ---------------------------------------------------------------------------------------------------------
function Open-Source([string]$zipPath) {
    $z = $null
    try { $z = [IO.Compression.ZipFile]::OpenRead($zipPath) } catch { return $null }
    $prefix = $null
    foreach ($e in $z.Entries) {
        $n = $e.FullName
        if ($n -ieq 'INSTALL.bat') { $prefix = ''; break }
        if ($n -match '^[^/]+/INSTALL\.bat$') { $prefix = $n.Substring(0, $n.Length - 11); break }
    }
    if ($null -eq $prefix) { $z.Dispose(); return $null }
    $map = @{}
    foreach ($e in $z.Entries) {
        if ($e.FullName.EndsWith('/')) { continue }
        if (-not $e.FullName.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { continue }
        $rel = $e.FullName.Substring($prefix.Length)
        if (-not (Test-RelPath $rel)) { continue }
        $map[$rel.ToLower()] = $e
    }
    return @{ zip = $z; map = $map }
}

# unpack the wanted files into the staging folder and check each against its SHA-256; returns the list of problems
function Copy-FromSource($src, $needed) {
    $problems = @()
    if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
    New-Item -ItemType Directory -Path $Stage -Force | Out-Null
    foreach ($n in $needed) {
        $e = $src.map[$n.Path.ToLower()]
        if (-not $e) { $problems += ($n.Path + ' is not in this zip'); continue }
        $dst = Get-LocalPath $Stage $n.Path
        New-ParentFolder $dst
        [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dst, $true)
        if ((Get-Sha256 $dst) -ne $n.Sha) { $problems += ($n.Path + ' in this zip is a different version') }
    }
    return $problems
}

# returns @{ auth; needed } when the zip supplies every needed file exactly, otherwise $null
function Test-Source([string]$zipPath, $local, $res, [string]$mode) {
    $src = Open-Source $zipPath
    if (-not $src) { Say '  not a Windows-DLP package - skipped.' 'DarkGray'; return $null }
    try {
        $auth = $null
        $manifestEntry = $null
        if ($local.ok) {
            $auth = $local.m
        } else {
            $me = $src.map[$ManifestName.ToLower()]
            if (-not $me) { Say ('  this zip has no ' + $ManifestName + ' - skipped.') 'DarkGray'; return $null }
            $s = $me.Open()
            $ms = New-Object IO.MemoryStream
            try { $s.CopyTo($ms) } finally { $s.Dispose() }
            $bytes = $ms.ToArray()
            $sha = Get-BytesSha256 $bytes
            if ($ManifestSha256 -and $sha -ne $ManifestSha256.Trim().ToLower()) {
                Say '  its manifest does not match the -ManifestSha256 you gave - skipped.' 'Yellow'
                return $null
            }
            $auth = ConvertTo-Manifest ([Text.Encoding]::UTF8.GetString($bytes).TrimStart([char]0xFEFF))
            if (-not $auth) { Say '  its manifest is unreadable - skipped.' 'DarkGray'; return $null }
            $manifestEntry = [pscustomobject]@{ Path = $ManifestName; Sha = $sha; Size = [int64]$bytes.Length }
            Say ('  using the manifest inside this zip (version ' + $auth.Version + ', SHA-256 ' + $sha + ')') 'Gray'
        }
        $needed = New-Object System.Collections.ArrayList
        if ($mode -eq 'repair') {
            $bad = @{}
            foreach ($r in $res) { if ($r.Status -ne 'ok') { $bad[$r.Path.ToLower()] = $true } }
            foreach ($e in $auth.Files) { if ($bad.ContainsKey($e.Path.ToLower())) { [void]$needed.Add($e) } }
        } else {
            foreach ($e in $auth.Files) { [void]$needed.Add($e) }
        }
        if ($manifestEntry) { [void]$needed.Add($manifestEntry) }
        $problems = @(Copy-FromSource $src $needed)
        if ($problems.Count -gt 0) {
            Say ('  not usable: ' + $problems[0] + $(if ($problems.Count -gt 1) { ' (and ' + ($problems.Count - 1) + ' more)' } else { '' })) 'Yellow'
            return $null
        }
        return @{ auth = $auth; needed = $needed }
    } finally {
        $src.zip.Dispose()
    }
}

function Get-LocalCandidates {
    $dirs = @()
    $dirs += (Split-Path -Parent $Root)
    $dirs += $Root
    $dirs += (Join-Path $Root 'Publisher\dist')
    if ($env:USERPROFILE) { $dirs += (Join-Path $env:USERPROFILE 'Downloads') }
    foreach ($sf in @('Desktop', 'MyDocuments')) {
        try { $dirs += [Environment]::GetFolderPath($sf) } catch { }
    }
    $zips = New-Object System.Collections.ArrayList
    $seen = @{}
    foreach ($d in $dirs) {
        if (-not $d -or -not (Test-Path -LiteralPath $d)) { continue }
        foreach ($f in @(Get-ChildItem -LiteralPath $d -Filter 'Windows-DLP*.zip' -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)) {
            if (-not $seen.ContainsKey($f.FullName.ToLower())) { $seen[$f.FullName.ToLower()] = $true; [void]$zips.Add($f.FullName) }
        }
    }
    return $zips
}

function Save-Download([string]$url, [string]$expectedSha) {
    if (-not $url.StartsWith('https://')) { return $null }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('windlp-verify-' + [guid]::NewGuid().ToString('N') + '.zip')
    [void]$TempFiles.Add($tmp)
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp -TimeoutSec 300 -Headers @{ 'User-Agent' = 'Windows-DLP-verify' } | Out-Null
    } catch {
        Say ('  download failed: ' + $_.Exception.Message) 'Yellow'
        return $null
    }
    if ((Get-Item -LiteralPath $tmp).Length -gt 150MB) { Say '  the download is far too big - dropped.' 'Yellow'; return $null }
    if ($expectedSha -and (Get-Sha256 $tmp) -ne $expectedSha.ToLower()) {
        Say '  the download does not match the published SHA-256 - dropped.' 'Red'
        return $null
    }
    return $tmp
}

# download addresses: the one in the manifest, and the one the app's own updater uses
function Get-RemoteSources($local) {
    $out = New-Object System.Collections.ArrayList
    if ($Source -and $Source.StartsWith('https://')) { [void]$out.Add(@{ url = $Source; sha = '' }) }
    if ($local.ok -and $local.m.SourceUrl) { [void]$out.Add(@{ url = $local.m.SourceUrl; sha = '' }) }
    $cfgPath = Join-Path $Root 'update-config.json'
    if (Test-Path -LiteralPath $cfgPath) {
        try {
            $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($cfg.manifest_url -and ([string]$cfg.manifest_url).StartsWith('https://')) {
                $mj = Invoke-RestMethod -UseBasicParsing -Uri ([string]$cfg.manifest_url) -TimeoutSec 60
                if ($mj.url) {
                    $u = New-Object Uri -ArgumentList (New-Object Uri -ArgumentList ([string]$cfg.manifest_url)), ([string]$mj.url)
                    [void]$out.Add(@{ url = $u.AbsoluteUri; sha = [string]$mj.sha256 })
                }
            }
        } catch { }
    }
    return $out
}

# ---------------------------------------------------------------------------------------------------------
# changing files (always with a way back)
# ---------------------------------------------------------------------------------------------------------
function Install-Staged($needed, [string]$backupDir) {
    $done = New-Object System.Collections.ArrayList
    try {
        foreach ($n in $needed) {
            $stg = Get-LocalPath $Stage $n.Path
            $dst = Get-LocalPath $Root $n.Path
            $existed = Test-Path -LiteralPath $dst -PathType Leaf
            $bk = ''
            if ($existed) {
                $same = $false
                try { $same = ((Get-Sha256 $dst) -eq $n.Sha) } catch { }
                if ($same) { continue }
                $bk = Get-LocalPath $backupDir $n.Path
                New-ParentFolder $bk
                Copy-Item -LiteralPath $dst -Destination $bk -Force
            }
            New-ParentFolder $dst
            $tmp = $dst + '.verify-new'
            Copy-Item -LiteralPath $stg -Destination $tmp -Force
            Move-Item -LiteralPath $tmp -Destination $dst -Force
            [void]$done.Add(@{ dst = $dst; existed = $existed; bk = $bk })
        }
    } catch {
        Say ('Could not replace a file: ' + $_.Exception.Message) 'Red'
        Say 'Putting back what was already swapped...' 'Yellow'
        foreach ($d in $done) {
            try {
                if ($d.existed) { Copy-Item -LiteralPath $d.bk -Destination $d.dst -Force }
                else { Remove-Item -LiteralPath $d.dst -Force }
            } catch { }
        }
        return $false
    }
    return $true
}

function Move-Extras($extras, [string]$quarantineDir) {
    foreach ($rel in $extras) {
        try {
            $dst = Get-LocalPath $quarantineDir $rel
            New-ParentFolder $dst
            Move-Item -LiteralPath (Get-LocalPath $Root $rel) -Destination $dst -Force
            Say ('  moved aside: ' + $rel) 'Yellow'
        } catch { Say ('  could not move ' + $rel + ': ' + $_.Exception.Message) 'Red' }
    }
}

function Remove-OldFolders([string]$parent, [int]$keep) {
    if (-not (Test-Path -LiteralPath $parent)) { return }
    $dirs = @(Get-ChildItem -LiteralPath $parent -Directory | Sort-Object Name -Descending)
    for ($i = $keep; $i -lt $dirs.Count; $i++) {
        try { Remove-Item -LiteralPath $dirs[$i].FullName -Recurse -Force } catch { }
    }
}

# =========================================================================================================
# main
# =========================================================================================================
try {
    Say ''
    Say '=== Windows-DLP installer check ===' 'Cyan'
    Say ('Folder: ' + $Root)

    $local = Read-LocalManifest
    if ($local.ok -and $ManifestSha256 -and $local.sha -ne $ManifestSha256.Trim().ToLower()) {
        Say ('! ' + $ManifestName + ' does not match the SHA-256 you gave - it was changed. It is treated as damaged.') 'Red'
        $local = @{ ok = $false; why = 'it does not match the SHA-256 you gave' }
    }

    $res = @()
    $extras = @()
    $bad = 0
    if ($local.ok) {
        $m = $local.m
        Say ('List: version ' + $m.Version + ', ' + $m.Files.Count + ' files   (manifest SHA-256 ' + $local.sha + ')') 'Gray'
        $res = @(Test-Files $m)
        $extras = @(Find-Extras $m)
        $missing = @($res | Where-Object { $_.Status -eq 'missing' })
        $changed = @($res | Where-Object { $_.Status -eq 'modified' })
        $bad = $missing.Count + $changed.Count
        foreach ($r in $missing) { Say ('  MISSING   ' + $r.Path) 'Red' }
        foreach ($r in $changed) { Say ('  CHANGED   ' + $r.Path + '   (' + $r.Why + ')') 'Red' }
        foreach ($x in $extras) { Say ('  UNKNOWN   ' + $x + '   (a program file that is not part of this release)') 'Yellow' }
        if ($bad -eq 0) { Say ('All ' + $m.Files.Count + ' program files are present and unchanged.') 'Green' }
        else { Say ($res.Count.ToString() + ' files checked: ' + ($res.Count - $bad) + ' fine, ' + $missing.Count + ' missing, ' + $changed.Count + ' changed.') 'Yellow' }
    } else {
        Say ('! ' + $local.why + '. Nothing can be checked file by file.') 'Red'
    }
    Show-Runtime

    # ---- what to do
    $mode = 'none'
    $why = ''
    if (-not $local.ok) {
        $mode = 'replace'
        $why = 'the list of correct files is not usable, so no single file can be trusted'
    } elseif ($bad -gt 0) {
        $limit = [Math]::Max(5, [int][Math]::Ceiling($res.Count * 0.2))
        if ($bad -gt $limit) {
            $mode = 'replace'
            $why = $bad.ToString() + ' of ' + $res.Count + ' files are wrong (more than ' + $limit + '), which points to a bad copy rather than a few lost files'
        } else {
            $mode = 'repair'
            $why = 'only ' + $bad + ' of ' + $res.Count + ' files are wrong'
        }
    } elseif ($extras.Count -gt 0) {
        $mode = 'tidy'
    }

    if ($mode -eq 'none') { Finish 0 }

    if ($CheckOnly) {
        if ($mode -eq 'tidy') { Say 'Only unknown extra files were found. Run without -CheckOnly to move them aside.' 'Yellow'; Finish 0 }
        Say ('Check only - nothing was changed. A ' + $mode.ToUpper() + ' would be needed.') 'Yellow'
        Finish 1
    }

    Say ''
    if ($mode -eq 'repair') {
        Say ('Plan: REPAIR - ' + $why + '. Only those files are replaced, from a copy that is checked first.') 'Cyan'
    } elseif ($mode -eq 'replace') {
        Say ('Plan: REPLACE AS A WHOLE - ' + $why + '. Every program file is put back from a clean copy.') 'Cyan'
    } else {
        Say 'Plan: move the unknown program files aside (nothing is deleted).' 'Cyan'
    }
    Say 'Your settings, queue, downloads, python\ and bin\ are not touched. Replaced files are kept in integrity-backup\.' 'Gray'
    if (-not (Confirm-Yes 'Go ahead?')) { Say 'Stopped. Nothing was changed.' 'Yellow'; Finish 3 }

    # ---- find a clean copy
    $picked = $null
    if ($mode -ne 'tidy') {
        Say ''
        Say 'Looking for a clean copy...' 'Cyan'
        $cands = New-Object System.Collections.ArrayList
        $given = ''
        if ($Source) { $given = $Source.Trim().Trim('"') }
        if ($given -and -not $given.StartsWith('https://')) {
            if (Test-Path -LiteralPath $given -PathType Leaf) { [void]$cands.Add($given) } else { Say ('  The file you named does not exist: ' + $given) 'Yellow' }
        }
        foreach ($c in @(Get-LocalCandidates)) { if (-not $cands.Contains($c)) { [void]$cands.Add($c) } }
        foreach ($c in $cands) {
            Say ('- ' + $c) 'Gray'
            $picked = Test-Source $c $local $res $mode
            if ($picked) { Say '  clean copy found - every file matches.' 'Green'; break }
        }
        if (-not $picked) {
            $remote = @(Get-RemoteSources $local)
            foreach ($r in $remote) {
                Say ('- downloading ' + $r.url) 'Gray'
                $tmp = Save-Download $r.url $r.sha
                if ($tmp) {
                    $picked = Test-Source $tmp $local $res $mode
                    if ($picked) { Say '  clean copy found - every file matches.' 'Green'; break }
                }
            }
        }
        $tries = 0
        while (-not $picked -and -not $Auto -and $tries -lt 3) {
            $tries++
            Say ''
            Say 'No clean copy was found automatically.' 'Yellow'
            $typed = Read-Host 'Type or drag in the path of the original Windows-DLP zip (Enter = give up)'
            $typed = $typed.Trim().Trim('"')
            if (-not $typed) { break }
            if (Test-Path -LiteralPath $typed -PathType Leaf) {
                $picked = Test-Source $typed $local $res $mode
                if ($picked) { Say '  clean copy found - every file matches.' 'Green' }
            } else { Say '  That file does not exist.' 'Yellow' }
        }
        if (-not $picked) {
            Say ''
            Say 'Nothing was changed: no zip with matching files was found.' 'Red'
            Say 'Put the original Windows-DLP zip next to this folder (or in Downloads) and run Verify-Installer.bat again,' 'Gray'
            Say 'or name it:  Verify-Installer.bat -Source "C:\path\Windows-DLP.zip"' 'Gray'
            Finish 2
        }
    }

    # ---- change things
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $backupDir = Join-Path (Join-Path $Root 'integrity-backup') $stamp
    if ($picked) {
        Say ''
        Say 'Replacing files...' 'Cyan'
        if (-not (Install-Staged $picked.needed $backupDir)) {
            Say 'Nothing was changed.' 'Red'
            Finish 3
        }
    }
    if ($extras.Count -gt 0) {
        Say 'Moving unknown program files aside...' 'Cyan'
        Move-Extras $extras (Join-Path (Join-Path $Root 'integrity-quarantine') $stamp)
    }
    Remove-OldFolders (Join-Path $Root 'integrity-backup') 3
    Remove-OldFolders (Join-Path $Root 'integrity-quarantine') 3

    # ---- prove it worked
    $final = $null
    if ($picked) { $final = $picked.auth } else { $final = $local.m }
    $after = @(Test-Files $final)
    $left = @($after | Where-Object { $_.Status -ne 'ok' })
    Say ''
    if ($left.Count -eq 0) {
        Say ('Done. All ' + $after.Count + ' program files are present and unchanged.') 'Green'
        if (Test-Path -LiteralPath $backupDir) { Say ('The old versions of replaced files are in: ' + $backupDir) 'Gray' }
        Show-Runtime
        Finish 0
    }
    foreach ($r in $left) { Say ('  still wrong: ' + $r.Path) 'Red' }
    Say 'Some files are still not right. Run this again or get a fresh copy of the zip.' 'Red'
    Finish 1
} catch {
    Say ('Stopped by an error: ' + $_.Exception.Message) 'Red'
    Finish 3
}
