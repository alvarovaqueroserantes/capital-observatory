[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$StoreRoot,
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$BundlePath
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureRecovery.psm1") -Force

$firstSecure = $null
$confirmSecure = $null
$firstBytes = $null
$confirmBytes = $null
try {
    $firstSecure = Read-Host "Recovery passphrase (at least 16 characters)" -AsSecureString
    $firstBytes = Convert-SecureStringToPrivateDisclosureRecoveryBytes -SecureString $firstSecure
    $confirmSecure = Read-Host "Confirm recovery passphrase" -AsSecureString
    $confirmBytes = Convert-SecureStringToPrivateDisclosureRecoveryBytes -SecureString $confirmSecure
    if (-not (Test-PrivateDisclosureRecoveryByteEquality -Left $firstBytes -Right $confirmBytes)) {
        throw "The recovery passphrases did not match; no bundle was created."
    }

    [void](Export-PrivateDisclosureRecoveryBundle -StoreRoot $StoreRoot -BundlePath $BundlePath -PassphraseBytes $firstBytes)
    Write-Output "Encrypted recovery bundle created successfully. Keep its passphrase separately."
}
finally {
    Clear-PrivateDisclosureRecoveryBytes -Bytes $firstBytes
    Clear-PrivateDisclosureRecoveryBytes -Bytes $confirmBytes
    if ($null -ne $firstSecure) { $firstSecure.Dispose() }
    if ($null -ne $confirmSecure) { $confirmSecure.Dispose() }
}
