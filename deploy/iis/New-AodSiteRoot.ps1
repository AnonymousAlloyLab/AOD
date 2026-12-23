#Requires -Version 5.1
# Render a new, proxy-only IIS root. No app files or credentials belong here.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Destination,
    [Parameter(Mandatory)][string]$PublicOrigin,
    [ValidateRange(1, 65535)][int]$BackendPort = 8791
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$uri = $null
if ($PublicOrigin -cnotmatch '^https://[a-z0-9.-]+(:[0-9]+)?$' -or
    -not [Uri]::TryCreate($PublicOrigin, [UriKind]::Absolute, [ref]$uri) -or
    $uri.Port -eq 0 -or $PublicOrigin -cne ('https://' + $uri.Authority)) {
    throw 'Use the canonical HTTPS origin, for example https://aod.example.org without a path or trailing slash.'
}
if ($BackendPort -eq $uri.Port) {
    throw 'Use different ports for the public IIS binding and the private AOD backend.'
}
$root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $root) {
    throw 'Choose a new site directory. Existing directories and sites are never overwritten.'
}
$template = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'web.config.template'))
$config = $template.Replace('@@HOST@@', [Regex]::Escape($uri.Authority)).Replace('@@PORT@@', [string]$BackendPort)
[void]([xml]$config)
New-Item -ItemType Directory -Path $root | Out-Null
$file = Join-Path $root 'web.config'
[IO.File]::WriteAllText($file, $config, [Text.UTF8Encoding]::new($false))
Write-Output "Created $file for $PublicOrigin. Bind only this new directory to the HTTPS site."
