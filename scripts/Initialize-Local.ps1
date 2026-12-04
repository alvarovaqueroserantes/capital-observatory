param([switch]$Start)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) {
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    $password = [Convert]::ToHexString($bytes).ToLowerInvariant()
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    $token = [Convert]::ToHexString($bytes).ToLowerInvariant()
    @("POSTGRES_PASSWORD=$password", "COLLECTOR_TOKEN=$token", 'SEC_USER_AGENT=') |
      Set-Content -LiteralPath $envPath -Encoding utf8
    $acl = Get-Acl -LiteralPath $envPath
    $acl.SetAccessRuleProtection($true, $false)
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($user, 'FullControl', 'Allow')
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $envPath -AclObject $acl
    Write-Output 'Created private .env. Set SEC_USER_AGENT to your operator name and contact email before SEC access.'
} else {
    Write-Output 'Existing .env retained.'
}
if ($Start) {
    . (Join-Path $PSScriptRoot 'Compose.ps1')
    Invoke-Compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') up -d --build
}
