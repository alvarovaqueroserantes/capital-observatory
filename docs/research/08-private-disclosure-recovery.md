# Private disclosure recovery bundle

**Status:** implemented and covered by synthetic acceptance tests. No real F05–F07 store has been exported or restored, so this does not yet establish an operational backup or an independent recovery copy.

## Boundary

The current political-disclosure store is protected by Windows DPAPI for the current user. This recovery flow remains a separate, explicit local operation. It has no upload, network, shared-database, MCP, Windmill, parser, or report-display path. Both commands require explicit paths, and neither command selects the default private-store path automatically. The output bundle must stay outside the Git repository.

Only synthetic documents belong in the acceptance test. Never use a real store, real manifest, or report PDF as a test fixture or copy test output into Git, a hosted service, or this note.

## Format and integrity

The bundle is a directory with a small public format header, one authenticated encrypted manifest, and one authenticated encrypted file per PDF. The manifest preserves the original record fields, including source URL, document ID, report reference, dates, object name, and SHA-256. Random object names keep that mapping inside the encrypted manifest. The bundle does not alter or delete the source store.

The format derives a 256-bit key with PBKDF2-HMAC-SHA-256 and a fresh 128-bit salt, then encrypts the manifest and each PDF with AES-256-GCM. The iteration count is fixed in format version 1; the salt and bundle ID are public. Each encrypted component has a fresh 96-bit nonce, and the exporter checks for nonce reuse within a bundle. The authenticated associated data binds every component to the format version, bundle ID, and component name. Restore verifies the authentication tag, PDF signature, byte count, and original SHA-256 before encrypting the document for the restoring Windows user with the existing DPAPI entropy.

The public header reveals the recovery format, KDF settings, random salt, and random bundle ID. The directory reveals an object count and approximate encrypted sizes. It contains no source, person, report-reference, URL, date, or document hash fields. These visible bundle properties should be treated as metadata.

## Commands and safeguards

- `scripts/Export-PrivateDisclosureRecovery.ps1` requires an explicit source-store path and new bundle path. It asks for a hidden passphrase twice, requires at least 16 characters, takes a mutex shared with store writes, verifies every source hash and byte count, and refuses to replace an existing destination.
- `scripts/Restore-PrivateDisclosureRecovery.ps1` requires an explicit bundle path and a new destination path. It asks for the passphrase without echo, refuses an existing destination, validates the bundle structure and authenticated contents, builds a staged DPAPI store, reads that staged store back to verify it, and then moves it into place.
- Both commands reject UNC/mapped-network paths, reparse points, and any path inside the Git checkout. For a future real-store run, select a local removable drive and keep its mount folder available:

```powershell
$store = Join-Path $env:LOCALAPPDATA "CapitalObservatory\private-disclosures"
$bundle = "E:\capital-observatory-private-recovery-20261004"
pwsh -NoProfile -File scripts/Export-PrivateDisclosureRecovery.ps1 -StoreRoot $store -BundlePath $bundle

# After safely copying only the encrypted bundle to the removable drive,
# restore it into a new local temporary directory and verify the restored store.
$restore = Join-Path $env:TEMP "capital-observatory-private-restore-check"
pwsh -NoProfile -File scripts/Restore-PrivateDisclosureRecovery.ps1 -BundlePath $bundle -StoreRoot $restore
```

The example has not been run against the real store. Change `E:` to the actual local removable-drive letter and choose a fresh, unused restore path. The prompts read the passphrase without echo; never add it to the command line.
- Restore does not delete an old store or merge into an existing store. Use a new path and inspect the result before changing any application configuration.
- Error messages and normal output do not print document-level values. Managed .NET strings cannot be reliably zeroed; the commands clear byte arrays they own and do not promise process-memory erasure.
- Format version 1 caps each PDF at 100 MiB, the encrypted manifest at 64 MiB, the number of records at 10,000, and aggregate PDF payload at 20 GiB. Export and restore estimate their output size and require that amount plus reserved manifest and safety space to be available on the destination volume before creating a staging directory. Export includes nonce/tag overhead; restore reserves up to 4 KiB of DPAPI overhead per document. These are conservative preflight estimates, not a guarantee against later disk use, filesystem quotas, or concurrent writers consuming space. A larger store needs an explicitly reviewed format change; this code fails closed at those bounds.
- Path overlap checks resolve existing ancestors through Windows final-volume paths, which catches local aliases such as 8.3 short paths and SUBST drive paths where Windows can resolve them. If an ancestor cannot be opened and canonicalized, the operation fails closed. Reparse points are rejected separately. These checks reduce alias-based boundary bypasses but cannot eliminate filesystem races between validation and file operations.

## Key custody, rotation, and limitations

The recovery passphrase is the only way to open a bundle if the original Windows profile is lost. Use a long, unique passphrase stored separately from the encrypted bundle, such as in an independently protected password manager or sealed offline record. Do not store it in this repository, the Obsidian vault, the bundle directory, a shell command, or a log. Keep the bundle on user-controlled encrypted removable media under physical control; this implementation does not copy it off-device or to a cloud service.

To rotate, export a new bundle from the current DPAPI store with a new passphrase, validate it through a restore to a fresh path, then apply the user's retention policy to old bundles. A passphrase change does not re-encrypt older bundles. Secure deletion cannot be guaranteed on flash media or copy-on-write filesystems. Losing the passphrase makes that bundle unrecoverable.

The test script uses only temporary synthetic fixtures. It also exercises secret-byte array identity/cleanup, local canonical path containment and (when the filesystem exposes one) a short-path alias, aggregate-size bounds, and an impossible free-space request. Passing it verifies format behavior under that test runtime; it does not prove that a real store has been backed up, that any off-device copy exists, or that a recovery workflow is operational. Windows, PowerShell, .NET cryptography, DPAPI, and access controls remain required.

## References

- Microsoft .NET [`AesGcm`](https://learn.microsoft.com/dotnet/api/system.security.cryptography.aesgcm) API.
- Microsoft .NET [`AesGcm.Encrypt`](https://learn.microsoft.com/dotnet/api/system.security.cryptography.aesgcm.encrypt) API. GCM requires that a nonce not be reused with the same key.
- Microsoft .NET [`Rfc2898DeriveBytes.Pbkdf2`](https://learn.microsoft.com/dotnet/api/system.security.cryptography.rfc2898derivebytes.pbkdf2) API.
