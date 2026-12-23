#Requires -Version 5.1
#Requires -RunAsAdministrator
# Provision a disposable CI machine. ARR settings below are server-wide.
[CmdletBinding()]
param(
    [string]$AppRoot = (Join-Path $PSScriptRoot '..'),
    [switch]$Bundled
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows' -or
    $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Run this test only on a disposable GitHub-hosted Windows runner.'
}

$source = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$AppRoot = (Resolve-Path -LiteralPath $AppRoot).Path
$output = Join-Path $source '.cache'
New-Item -ItemType Directory -Force -Path $output | Out-Null
$report = [ordered]@{
    status = 'FAIL'
    revision = $env:GITHUB_SHA
    platform = 'Windows Server 2022, IIS 10, URL Rewrite 2.1, ARR 3'
    stage = 'initialize'
    checks = @()
}
$site = 'AodNativeCI'
$fixture = Join-Path ($env:SystemDrive + '\') ('AOD CI ' + [Guid]::NewGuid().ToString('N'))
$web = Join-Path $fixture 'proxy'
$origin = 'https://127.0.0.1:18443'
$backend = $null
$cert = $null
$poolCreated = $false
$siteCreated = $false
$bound = $false

function Assert-AodCheck([bool]$Condition, [string]$Name) {
    if (-not $Condition) { throw "Failed check $Name" }
    $script:report.checks += $Name
    Write-Host "PASS $Name"
}

function Install-AodExtension([string]$Name, [string]$Url, [string]$Digest) {
    $file = Join-Path $fixture "$Name.msi"
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $file -TimeoutSec 120
    $signature = Get-AuthenticodeSignature -LiteralPath $file
    Assert-AodCheck ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -eq $Digest -and
        $signature.Status -eq 'Valid' -and $signature.SignerCertificate.Subject -match 'O=Microsoft Corporation(?:,|$)') "$Name digest and Microsoft signature"
    $installer = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -ArgumentList @(
        '/i', ('"' + $file + '"'), '/qn', '/norestart'
    ) -PassThru -Wait
    Assert-AodCheck ($installer.ExitCode -eq 0) "$Name installed"
}

try {
    New-Item -ItemType Directory -Path $fixture | Out-Null
    if ($Bundled) {
        $python = (Get-Item -LiteralPath (Join-Path $AppRoot 'runtime\python\python.exe')).FullName
        $java = (Get-Item -LiteralPath (Join-Path $AppRoot 'runtime\java\bin\java.exe')).FullName
    } else {
        $python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Path
    }
    $report.stage = 'install IIS and proxy extensions'
    $features = Install-WindowsFeature Web-Server, Web-Static-Content, Web-Default-Doc, Web-Http-Errors, Web-Filtering, Web-Scripting-Tools -IncludeManagementTools
    Assert-AodCheck ($features.Success -and [string]$features.RestartNeeded -eq 'No') 'IIS prerequisites'
    Install-AodExtension 'Rewrite' 'https://download.microsoft.com/download/1/2/8/128E2E22-C1B9-44A4-BE2A-5859ED1D4592/rewrite_amd64_en-US.msi' '37342FF2F585F263F34F48E9DE59EB1051D61015A8E967DBDE4075716230A32A'
    Install-AodExtension 'ARR' 'https://download.microsoft.com/download/e/9/8/e9849d6a-020e-47e4-9fd0-a023e99b54eb/requestRouter_amd64.msi' 'FB61FDB7101795A34D5129CB37EEE43AB675C7ED76BA3A3B23B039D8C90C2A4B'
    Import-Module WebAdministration
    $appcmd = "$env:SystemRoot\System32\inetsrv\appcmd.exe"
    & $appcmd set config -section:system.webServer/proxy /enabled:true /preserveHostHeader:true /timeout:00:02:00 /commit:apphost
    Assert-AodCheck ($LASTEXITCODE -eq 0) 'ARR enabled with original host'
    & $appcmd set config -section:system.webServer/rewrite/allowedServerVariables "/+[name='HTTP_X_REAL_IP']" /commit:apphost
    Assert-AodCheck ($LASTEXITCODE -eq 0) 'Rewrite may set X-Real-IP'

    $report.stage = 'create isolated HTTPS site'
    foreach ($port in @(18443, 18791)) {
        if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
            throw "Occupied test port $port"
        }
    }
    & (Join-Path $AppRoot 'deploy\iis\New-AodSiteRoot.ps1') -Destination $web -BackendPort 18791 -PublicOrigin $origin
    $files = @(Get-ChildItem -LiteralPath $web -Force)
    Assert-AodCheck ($files.Count -eq 1 -and $files[0].Name -eq 'web.config') 'Dedicated proxy-only site root'
    & icacls.exe $web /grant '*S-1-5-32-568:(OI)(CI)(RX)' '*S-1-5-17:(OI)(CI)(RX)' | Out-Null
    Assert-AodCheck ($LASTEXITCODE -eq 0) 'IIS read access to proxy root'
    $cert = New-SelfSignedCertificate -Subject 'CN=localhost' -CertStoreLocation 'Cert:\LocalMachine\My' `
        -KeyExportPolicy NonExportable -NotAfter (Get-Date).AddDays(1) `
        -TextExtension '2.5.29.17={text}DNS=localhost&IPAddress=127.0.0.1'
    Export-Certificate -Cert $cert -FilePath (Join-Path $fixture 'site.cer') -Type CERT | Out-Null
    New-WebAppPool -Name $site | Out-Null
    $poolCreated = $true
    Set-ItemProperty "IIS:\AppPools\$site" -Name managedRuntimeVersion -Value ''
    New-Website -Name $site -Port 18443 -IPAddress '127.0.0.1' -Ssl -PhysicalPath $web -ApplicationPool $site | Out-Null
    $siteCreated = $true
    (Get-WebBinding -Name $site -Protocol https -Port 18443).AddSslCertificate($cert.Thumbprint, 'My')
    $bound = $true

    $report.stage = 'start packaged public server'
    $config = Join-Path $fixture 'public.json'
    $settings = @{
        deployment = 'public'
        public_origin = $origin
        account_db = 'state/accounts.sqlite3'
        verification = @{question = 'Which color is snow?'; answers = @('white')}
        providers = @{}
    }
    [IO.File]::WriteAllText($config, ($settings | ConvertTo-Json -Depth 4))
    $options = @('--port', '18791', '--config', ('"' + $config + '"'), '--require-public-origin', $origin)
    if ($Bundled) {
        # The Unicode app path travels as a working directory, never as batch text.
        # Give the launcher only Windows system directories, even on a developer image.
        $oldPath = $env:Path
        $oldJavaHome = $env:JAVA_HOME
        try {
            $env:Path = "$env:SystemRoot\System32;$env:SystemRoot"
            $env:JAVA_HOME = $null
            $backend = Start-Process -FilePath $env:ComSpec -WorkingDirectory $AppRoot -NoNewWindow -PassThru `
                -ArgumentList (@('/d', '/c', 'call', 'run.cmd') + $options)
        } finally {
            $env:Path = $oldPath
            $env:JAVA_HOME = $oldJavaHome
        }
    } else {
        $launcher = Join-Path $AppRoot 'run.py'
        $backend = Start-Process -FilePath $python -WorkingDirectory $fixture -NoNewWindow -PassThru `
            -ArgumentList (@('-B', '-u', ('"' + $launcher + '"')) + $options)
    }
    $deadline = [DateTime]::UtcNow.AddSeconds(120)
    do {
        Start-Sleep -Milliseconds 500
        if ($backend.HasExited) { throw "Backend exit $($backend.ExitCode)" }
        $listeners = @(Get-NetTCPConnection -LocalPort 18791 -State Listen -ErrorAction SilentlyContinue)
    } until ($listeners.Count -gt 0 -or [DateTime]::UtcNow -gt $deadline)
    Assert-AodCheck ($listeners.Count -eq 1 -and $listeners[0].LocalAddress -eq '127.0.0.1') 'Loopback-only Python listener'
    if ($Bundled) {
        $serverId = $listeners[0].OwningProcess
        $server = Get-CimInstance Win32_Process -Filter "ProcessId = $serverId"
        Assert-AodCheck ($server.ExecutablePath -eq $python) 'HTTPS backend runs bundled Python'
    }

    $report.stage = 'test HTTPS routes, solver and accounts'
    $checks = @(& $python -I -B (Join-Path $PSScriptRoot 'native_iis.py') $fixture)
    $report.checks += $checks
    Assert-AodCheck ($LASTEXITCODE -eq 0 -and $checks.Count -gt 0) 'End-to-end HTTPS checks'
    if ($Bundled) {
        $workers = @(Get-CimInstance Win32_Process -Filter "ParentProcessId = $serverId AND Name = 'java.exe'")
        # A short Windows path or a junction may refer to the same executable.
        $workerPaths = @($workers | ForEach-Object { $_.ExecutablePath })
        & $python -I -B -c 'import os,sys; sys.exit(not (len(sys.argv)>2 and all(os.path.samefile(sys.argv[1], p) for p in sys.argv[2:])))' $java @workerPaths
        Assert-AodCheck ($LASTEXITCODE -eq 0) 'Alloy workers run bundled Java'
    }
    $report.stage = 'complete'
    $report.status = 'PASS'
} finally {
    # Upload only fixed check names, status and revision. Never upload the
    # site files, certificates, settings, database or request/response data.
    $report | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $output 'native-iis.json') -Encoding ASCII
    if ($backend -and -not $backend.HasExited) {
        & taskkill.exe /PID $backend.Id /T /F | Out-Null
    }
    if ($bound) { Remove-Item 'IIS:\SslBindings\127.0.0.1!18443' -Force }
    if ($siteCreated) { Remove-Website -Name $site }
    if ($poolCreated) { Remove-WebAppPool -Name $site }
    if ($cert) { Remove-Item "Cert:\LocalMachine\My\$($cert.Thumbprint)" -DeleteKey }
    Remove-Item -LiteralPath $fixture -Recurse -Force
}
