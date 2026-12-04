[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
$testRoot = Join-Path $tempRoot ("CapitalObservatory-private-pdf-probe-test-" + [guid]::NewGuid().ToString("N"))
$fixturePath = Join-Path $tempRoot ("CapitalObservatory-synthetic-text-pdf-" + [guid]::NewGuid().ToString("N") + ".pdf")
$encoding = [System.Text.Encoding]::ASCII
$memory = [System.IO.MemoryStream]::new()
$writer = [System.IO.BinaryWriter]::new($memory, $encoding, $true)

function Write-Ascii([System.IO.BinaryWriter]$Stream, [string]$Text) {
    $bytes = [System.Text.Encoding]::ASCII.GetBytes($Text)
    $Stream.Write($bytes, 0, $bytes.Length)
}

try {
    $contentBytes = $encoding.GetBytes("BT /F1 12 Tf 72 720 Td (AMENDED REPORT synthetic-only fixture) Tj ET`n")
    $contentObject = "<< /Length $($contentBytes.Length) >>`nstream`n" + $encoding.GetString($contentBytes) + "endstream"
    $emptyContentObject = "<< /Length 0 >>`nstream`nendstream"
    $objects = @(
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        $contentObject,
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 7 0 R >>",
        $emptyContentObject
    )

    Write-Ascii $writer "%PDF-1.4`n"
    $offsets = [System.Collections.Generic.List[long]]::new()
    $offsets.Add(0)
    for ($i = 0; $i -lt $objects.Count; $i++) {
        $offsets.Add($memory.Position)
        Write-Ascii $writer ("{0} 0 obj`n" -f ($i + 1))
        Write-Ascii $writer ([string]$objects[$i])
        Write-Ascii $writer "`nendobj`n"
    }
    $xrefOffset = $memory.Position
    Write-Ascii $writer ("xref`n0 {0}`n" -f ($objects.Count + 1))
    Write-Ascii $writer "0000000000 65535 f `n"
    for ($i = 1; $i -lt $offsets.Count; $i++) {
        Write-Ascii $writer ("{0:D10} 00000 n `n" -f $offsets[$i])
    }
    Write-Ascii $writer ("trailer`n<< /Size {0} /Root 1 0 R >>`nstartxref`n{1}`n%%EOF`n" -f ($objects.Count + 1), $xrefOffset)
    $fixtureBytes = $memory.ToArray()
    [System.IO.File]::WriteAllBytes($fixturePath, $fixtureBytes)

    Import-Module (Join-Path $PSScriptRoot "PrivateDisclosureStore.psm1") -Force
    $stored = Import-PrivateDisclosurePdf `
        -SourceId F05 `
        -SourceUrl "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/synthetic.pdf" `
        -Path $fixturePath `
        -FilingDate "2026-10-04" `
        -ReportReference "House:F05:2026:synthetic-only" `
        -StoreRoot $testRoot
    if ($stored.Result -ne "imported") {
        throw "Synthetic text fixture was not stored for the integration test."
    }

    $pwsh = Join-Path $PSHOME "pwsh.exe"
    $jsonText = & $pwsh -NoProfile -File (Join-Path $PSScriptRoot "Probe-PrivateDisclosureText.ps1") `
        -SourceId F05 `
        -MaxDocuments 1 `
        -AcceptPrivateLocalProcessing `
        -StoreRoot $testRoot
    if ($LASTEXITCODE -ne 0) {
        throw "The private text probe integration process failed."
    }
    $result = ConvertFrom-Json -InputObject ($jsonText -join "`n")
    if ($result.DocumentsConsidered -ne 1 -or
        $result.DocumentsProbed -ne 1 -or
        $result.Pages -ne 2 -or
        $result.PagesWithText -ne 1 -or
        $result.PagesWithoutText -ne 1 -or
        $result.DocumentsWithAmendmentCues -ne 1 -or
        $result.DocumentsNeedingOcrOrManualReview -ne 1 -or
        $result.MixedTextManualReviewDocuments -ne 1 -or
        $result.PersonLevelContentPrinted -ne $false -or
        $result.TextWasPersisted -ne $false -or
        $result.StateCounts.mixed_text_manual_review -ne 1) {
        throw "The private text probe did not return the expected aggregate-only result."
    }
    if (($jsonText -join "`n") -match "synthetic-only|DocumentId|report_reference|AMENDED REPORT") {
        throw "The private text probe emitted content or a document-level identifier."
    }

    Write-Output "Private PDF probe integration passed: encrypted synthetic fixture returned text-layer, textless-page, mixed-page-review, and amendment-cue metadata without content or document identifiers."
}
finally {
    if ($null -ne $fixtureBytes) {
        [Array]::Clear($fixtureBytes, 0, $fixtureBytes.Length)
    }
    $writer.Dispose()
    $memory.Dispose()
    if (Test-Path -LiteralPath $fixturePath -PathType Leaf) {
        Remove-Item -LiteralPath $fixturePath -Force
    }
    $resolvedTestRoot = [System.IO.Path]::GetFullPath($testRoot)
    $allowedTempPrefix = $tempRoot.TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($resolvedTestRoot.StartsWith($allowedTempPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and
        (Split-Path -Leaf $resolvedTestRoot) -like "CapitalObservatory-private-pdf-probe-test-*" -and
        (Test-Path -LiteralPath $resolvedTestRoot -PathType Container)) {
        Remove-Item -LiteralPath $resolvedTestRoot -Recurse -Force
    }
}
