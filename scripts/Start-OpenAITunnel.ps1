param()

$ErrorActionPreference = "Stop"
$composeFile = Join-Path $PSScriptRoot "..\infra\compose.yaml"
$envFile = Join-Path $PSScriptRoot "..\.env"
. (Join-Path $PSScriptRoot "Compose.ps1")

if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    throw "LOCALAPPDATA is not set. Run this script from your Windows user session."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd([IO.Path]::DirectorySeparatorChar)
$secretDirectory = Join-Path $env:LOCALAPPDATA "CapitalObservatory\secrets"
$secretPath = Join-Path $secretDirectory "openai-runtime-api-key"
$secretPathFull = [IO.Path]::GetFullPath($secretPath)
if ($secretPathFull.StartsWith($repoRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "The runtime key path must stay outside the repository."
}

$currentUserSid = [Security.Principal.WindowsIdentity]::GetCurrent().User
if ($null -eq $currentUserSid) {
    throw "Could not determine the current Windows user for the secret-file ACL."
}

function Set-PrivateDirectoryAcl {
    param([Parameter(Mandatory)][string]$Path)

    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($currentUserSid)
    $inheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit
    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
        $currentUserSid,
        [Security.AccessControl.FileSystemRights]::FullControl,
        $inheritance,
        [Security.AccessControl.PropagationFlags]::None,
        [Security.AccessControl.AccessControlType]::Allow
    )
    [void]$acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Set-PrivateFileAcl {
    param([Parameter(Mandatory)][string]$Path)

    $acl = [Security.AccessControl.FileSecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $acl.SetOwner($currentUserSid)
    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
        $currentUserSid,
        [Security.AccessControl.FileSystemRights]::FullControl,
        [Security.AccessControl.AccessControlType]::Allow
    )
    [void]$acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
}

$tunnelId = Read-Host "OpenAI Platform tunnel ID (tunnel_ followed by 32 lowercase hexadecimal characters)"
if ($tunnelId -notmatch '^tunnel_[0-9a-f]{32}$') {
    throw "The tunnel ID must use the OpenAI format: tunnel_ followed by 32 lowercase hexadecimal characters."
}

$secureApiKey = Read-Host "OpenAI runtime API key (input is hidden; do not use an admin key)" -AsSecureString
if ($secureApiKey.Length -eq 0) {
    $secureApiKey.Dispose()
    throw "A runtime API key is required."
}

$keyPointer = [IntPtr]::Zero
$apiKey = $null
$previousTunnelId = $env:CONTROL_PLANE_TUNNEL_ID
$composeArgs = @("--profile", "openai-tunnel", "--env-file", $envFile, "-f", $composeFile)
try {
    New-Item -ItemType Directory -Path $secretDirectory -Force | Out-Null
    Set-PrivateDirectoryAcl -Path $secretDirectory

    if (-not (Test-Path -LiteralPath $secretPath -PathType Leaf)) {
        $fileHandle = [IO.File]::Open($secretPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $fileHandle.Dispose()
    }
    Set-PrivateFileAcl -Path $secretPath

    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureApiKey)
    $apiKey = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    [IO.File]::WriteAllText($secretPath, $apiKey, [Text.UTF8Encoding]::new($false))

    $env:CONTROL_PLANE_TUNNEL_ID = $tunnelId
    Invoke-Compose @composeArgs up -d --force-recreate openai_tunnel
    if ($LASTEXITCODE -ne 0) {
        throw "OpenAI tunnel-client did not start. The protected key file was retained for retry."
    }
}
finally {
    if ($null -eq $previousTunnelId) {
        Remove-Item Env:\CONTROL_PLANE_TUNNEL_ID -ErrorAction SilentlyContinue
    }
    else {
        $env:CONTROL_PLANE_TUNNEL_ID = $previousTunnelId
    }
    if ($keyPointer -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
    }
    $apiKey = $null
    $secureApiKey.Dispose()
}

$containerId = (Invoke-Compose @composeArgs ps -q openai_tunnel | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($containerId)) {
    throw "Could not find the OpenAI tunnel-client container to check readiness. The protected key file was retained."
}

$deadline = [DateTime]::UtcNow.AddSeconds(120)
while ([DateTime]::UtcNow -lt $deadline) {
    $healthState = (Invoke-Engine inspect --format '{{.State.Health.Status}}' $containerId 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0) {
        throw "Could not read tunnel-client health. The protected key file was retained."
    }

    if ($healthState -eq "healthy") {
        Write-Output "OpenAI tunnel-client is ready: /readyz passed. Keep the sidecar running while connecting and testing ChatGPT."
        exit 0
    }
    if ($healthState -eq "unhealthy") {
        throw "OpenAI tunnel-client did not pass /readyz. Check the local container status and logs without sharing unreviewed output. The protected key file was retained."
    }

    $containerState = (Invoke-Engine inspect --format '{{.State.Status}}' $containerId 2>$null | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $containerState -in @("exited", "dead")) {
        throw "OpenAI tunnel-client stopped before passing /readyz. Check local container status and logs without sharing unreviewed output. The protected key file was retained."
    }
    Start-Sleep -Seconds 3
}

throw "OpenAI tunnel-client did not pass /readyz within 120 seconds. Check tunnel ID, runtime-key permissions, workspace association, and local service status. The protected key file was retained for retry."
