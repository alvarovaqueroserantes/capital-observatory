[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Import-Module (Join-Path $PSScriptRoot "HouseDisclosureSource.psm1") -Force

$fixtureXml = @'
<?xml version="1.0" encoding="utf-8"?>
<FinancialDisclosure xmlns="urn:fixture">
  <Member><Prefix>Rep</Prefix><Last>Fixture Person</Last><First>Private</First><FilingType>P</FilingType><StateDst>ZZ00</StateDst><Year>2026</Year><FilingDate>10/04/2026</FilingDate><DocID>fixture-ptr-001</DocID></Member>
  <Member><Prefix>Rep</Prefix><Last>Fixture Person</Last><First>Private</First><FilingType>A</FilingType><StateDst>ZZ00</StateDst><Year>2026</Year><FilingDate>10/05/2026</FilingDate><DocID>fixture-annual-001</DocID></Member>
</FinancialDisclosure>
'@

$parsed = @(ConvertFrom-HouseDisclosureXmlText -XmlText $fixtureXml -Year 2026)
if ($parsed.Count -ne 2 -or @($parsed | Where-Object FilingType -eq "P").Count -ne 1) {
    throw "The House index parser did not preserve the expected report type split."
}
if (($parsed[0].PSObject.Properties.Name -join ",") -ne "Year,FilingType,FilingDate,DocumentId") {
    throw "The House index parser emitted fields outside the minimized internal contract."
}
if (($parsed | ConvertTo-Json -Depth 4) -match "Fixture Person|Private|ZZ00") {
    throw "The minimized parsed index rows exposed filer metadata."
}

$memory = [System.IO.MemoryStream]::new()
$archive = [System.IO.Compression.ZipArchive]::new($memory, [System.IO.Compression.ZipArchiveMode]::Create, $true)
$entry = $archive.CreateEntry("2026FD.xml")
$stream = $entry.Open()
$writer = [System.IO.StreamWriter]::new($stream, [System.Text.Encoding]::UTF8)
$writer.Write($fixtureXml)
$writer.Dispose()
$archive.Dispose()
$zipBytes = $memory.ToArray()
$memory.Dispose()
try {
    $roundTrip = @(ConvertFrom-HouseDisclosureIndexZipBytes -Bytes $zipBytes -Year 2026)
    if ($roundTrip.Count -ne 2 -or $roundTrip[0].DocumentId -ne "fixture-ptr-001") {
        throw "House ZIP index in-memory parsing failed."
    }
}
finally {
    [Array]::Clear($zipBytes, 0, $zipBytes.Length)
}

$badXml = $false
try {
    ConvertFrom-HouseDisclosureXmlText -XmlText '<!DOCTYPE x [<!ENTITY e SYSTEM "file:///windows/win.ini">]><x>&e;</x>' -Year 2026 | Out-Null
}
catch {
    $badXml = $true
}
if (-not $badXml) {
    throw "The House index parser did not reject a DTD/entity payload."
}

Write-Output "House acquisition test passed: synthetic index parsing, PTR type filtering, minimized non-filer row shape, in-memory ZIP parsing, and XML DTD rejection. No network access or real report was used."
