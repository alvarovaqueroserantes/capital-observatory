[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$BundlePath,
    [Parameter(Mandatory)][ValidateNotNullOrEmpty()][string]$StoreRoot
)

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureRecovery.psm1") -Force

$securePassphrase = $null
$passphraseBytes = $null
try {
    $securePassphrase = Read-Host "Recovery passphrase" -AsSecureString
    $passphraseBytes = Convert-SecureStringToPrivateDisclosureRecoveryBytes -SecureString $securePassphrase
    [void](Restore-PrivateDisclosureRecoveryBundle -BundlePath $BundlePath -StoreRoot $StoreRoot -PassphraseBytes $passphraseBytes)
    Write-Output "Encrypted recovery bundle restored to the new local store. Verify it before using it."
}
finally {
    Clear-PrivateDisclosureRecoveryBytes -Bytes $passphraseBytes
    if ($null -ne $securePassphrase) { $securePassphrase.Dispose() }
}
