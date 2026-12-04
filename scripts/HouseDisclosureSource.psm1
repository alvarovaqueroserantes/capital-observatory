Set-StrictMode -Version Latest

$script:HouseDisclosureHost = "disclosures-clerk.house.gov"
$script:HouseDisclosureIndexBase = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs"
$script:HouseDisclosurePtrBase = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs"
$script:HouseDisclosureMaxIndexBytes = 20MB
$script:HouseDisclosureMaxXmlBytes = 10MB
$script:HouseDisclosureMaxPdfBytes = 100MB

function New-HouseDisclosureHttpClient {
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [timespan]::FromSeconds(45)
    $client.DefaultRequestHeaders.UserAgent.ParseAdd("CapitalObservatoryPrivateResearch/0.1 (+https://github.com/Platform-build/capital-observatory)")
    $client.DefaultRequestHeaders.Accept.ParseAdd("*/*")
    return $client
}

function Get-HouseDisclosureHttpBytes {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Url,
        [Parameter(Mandatory)][ValidateRange(5, 104857600)][int]$MaximumBytes
    )

    $uri = $null
    if (-not [uri]::TryCreate($Url, [System.UriKind]::Absolute, [ref]$uri) -or
        $uri.Scheme -ne "https" -or
        $uri.IdnHost -ne $script:HouseDisclosureHost -or
        -not [string]::IsNullOrEmpty($uri.UserInfo)) {
        throw "The House source URL is outside the approved official HTTPS host."
    }

    $client = New-HouseDisclosureHttpClient
    $response = $null
    try {
        $response = $client.GetAsync($uri).GetAwaiter().GetResult()
        $status = [int]$response.StatusCode
        if ($status -ge 300 -and $status -lt 400) {
            throw "The official source redirected the request; redirects are not followed."
        }
        if ($status -ne 200) {
            throw "The official House source returned HTTP $status."
        }
        if ($null -ne $response.Content.Headers.ContentLength -and $response.Content.Headers.ContentLength -gt $MaximumBytes) {
            throw "The official House response exceeds its configured size limit."
        }

        $bytes = $response.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
        if ($bytes.Length -gt $MaximumBytes) {
            [Array]::Clear($bytes, 0, $bytes.Length)
            throw "The official House response exceeds its configured size limit."
        }
        return ,$bytes
    }
    finally {
        if ($null -ne $response) {
            $response.Dispose()
        }
        $client.Dispose()
    }
}

function ConvertFrom-HouseDisclosureXmlText {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$XmlText,
        [Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$Year
    )

    $settings = [System.Xml.XmlReaderSettings]::new()
    $settings.DtdProcessing = [System.Xml.DtdProcessing]::Prohibit
    $settings.XmlResolver = $null
    $textReader = [System.IO.StringReader]::new($XmlText)
    $xmlReader = [System.Xml.XmlReader]::Create($textReader, $settings)
    $document = [System.Xml.XmlDocument]::new()
    $document.XmlResolver = $null
    try {
        $document.Load($xmlReader)
    }
    finally {
        $xmlReader.Dispose()
        $textReader.Dispose()
    }

    $nodes = $document.SelectNodes("//*[local-name()='Member']")
    if ($null -eq $nodes -or $nodes.Count -eq 0 -or $nodes.Count -gt 100000) {
        throw "The House annual index has an empty or implausible Member row count."
    }

    $records = foreach ($node in $nodes) {
        $typeNode = $node.SelectSingleNode("*[local-name()='FilingType']")
        $dateNode = $node.SelectSingleNode("*[local-name()='FilingDate']")
        $docIdNode = $node.SelectSingleNode("*[local-name()='DocID']")
        if ($null -eq $typeNode -or $null -eq $dateNode -or $null -eq $docIdNode) {
            throw "The House annual index schema is missing a required field."
        }

        $docId = [string]$docIdNode.InnerText
        if ($docId -notmatch '^[A-Za-z0-9_-]{1,64}$') {
            throw "The House annual index contains an invalid document identifier."
        }

        $dateText = [string]$dateNode.InnerText
        $filingDate = $null
        if (-not [string]::IsNullOrWhiteSpace($dateText)) {
            $date = [datetime]::MinValue
            $parsedDate = $false
            foreach ($format in @("M/d/yyyy", "MM/d/yyyy", "M/dd/yyyy", "MM/dd/yyyy", "yyyy-MM-dd")) {
                if ([datetime]::TryParseExact(
                    $dateText.Trim(),
                    $format,
                    [System.Globalization.CultureInfo]::InvariantCulture,
                    [System.Globalization.DateTimeStyles]::AssumeUniversal,
                    [ref]$date
                )) {
                    $parsedDate = $true
                    break
                }
            }
            if (-not $parsedDate) {
                throw "The House annual index contains an unrecognized filing date format."
            }
            $filingDate = $date.ToString("yyyy-MM-dd", [System.Globalization.CultureInfo]::InvariantCulture)
        }
        elseif (([string]$typeNode.InnerText).Trim().ToUpperInvariant() -eq "P") {
            throw "A House periodic transaction report has no filing date in the official index."
        }

        [pscustomobject]@{
            Year = $Year
            FilingType = ([string]$typeNode.InnerText).Trim().ToUpperInvariant()
            FilingDate = $filingDate
            DocumentId = $docId
        }
    }

    return @($records)
}

function ConvertFrom-HouseDisclosureIndexZipBytes {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][byte[]]$Bytes,
        [Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$Year
    )

    if ($Bytes.Length -lt 4 -or $Bytes.Length -gt $script:HouseDisclosureMaxIndexBytes) {
        throw "The House index archive size is outside the accepted range."
    }

    $memory = [System.IO.MemoryStream]::new($Bytes, $false)
    $archive = $null
    try {
        $archive = [System.IO.Compression.ZipArchive]::new($memory, [System.IO.Compression.ZipArchiveMode]::Read, $false)
        if ($archive.Entries.Count -lt 1 -or $archive.Entries.Count -gt 5) {
            throw "The House index archive contains an unexpected number of entries."
        }

        $expectedName = "${Year}FD.xml"
        $entry = @($archive.Entries | Where-Object { $_.Name -ceq $expectedName -and $_.FullName -ceq $expectedName } | Select-Object -First 1)
        if ($entry.Count -ne 1 -or $entry[0].Length -gt $script:HouseDisclosureMaxXmlBytes) {
            throw "The House index archive does not contain the expected bounded XML entry."
        }

        $entryStream = $entry[0].Open()
        $reader = [System.IO.StreamReader]::new($entryStream, [System.Text.Encoding]::UTF8, $true, 4096, $false)
        try {
            $xmlText = $reader.ReadToEnd()
        }
        finally {
            $reader.Dispose()
        }
        return ConvertFrom-HouseDisclosureXmlText -XmlText $xmlText -Year $Year
    }
    finally {
        if ($null -ne $archive) {
            $archive.Dispose()
        }
        $memory.Dispose()
    }
}

function Get-HouseAnnualDisclosureRows {
    [CmdletBinding()]
    param([Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$Year)

    $url = "$script:HouseDisclosureIndexBase/${Year}FD.zip"
    $bytes = Get-HouseDisclosureHttpBytes -Url $url -MaximumBytes $script:HouseDisclosureMaxIndexBytes
    try {
        $rows = @(ConvertFrom-HouseDisclosureIndexZipBytes -Bytes $bytes -Year $Year)
        return [pscustomobject]@{
            Rows = $rows
            ArchiveBytes = $bytes.Length
        }
    }
    finally {
        [Array]::Clear($bytes, 0, $bytes.Length)
    }
}

function Get-HouseDisclosureInventory {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$StartYear,
        [Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$EndYear,
        [ValidateRange(0, 10000)][int]$DelayMilliseconds = 1000
    )

    if ($StartYear -gt $EndYear -or $EndYear -gt [datetime]::UtcNow.Year) {
        throw "The House inventory year range is invalid."
    }

    $yearResults = [System.Collections.Generic.List[object]]::new()
    for ($year = $StartYear; $year -le $EndYear; $year++) {
        try {
            $index = Get-HouseAnnualDisclosureRows -Year $year
            $rows = @($index.Rows)
            $counts = [ordered]@{}
            foreach ($group in @($rows | Group-Object -Property FilingType | Sort-Object -Property Name)) {
                $counts[[string]$group.Name] = [int]$group.Count
            }
            $ptrCount = @($rows | Where-Object { $_.FilingType -eq "P" }).Count
            $yearResults.Add([pscustomobject]@{
                Year = $year
                Status = "index_read"
                IndexBytes = [int]$index.ArchiveBytes
                IndexedReports = $rows.Count
                PeriodicTransactionReports = $ptrCount
                FilingTypeCounts = $counts
            })
        }
        catch {
            $errorClass = $_.Exception.GetType().Name
            $yearResults.Add([pscustomobject]@{
                Year = $year
                Status = "error"
                ErrorClass = $errorClass
                IndexedReports = $null
                PeriodicTransactionReports = $null
                FilingTypeCounts = @{}
            })
        }

        if ($year -lt $EndYear -and $DelayMilliseconds -gt 0) {
            Start-Sleep -Milliseconds $DelayMilliseconds
        }
    }

    [pscustomobject]@{
        SourceId = "F05"
        Source = "U.S. House Clerk official annual index"
        ReportDocumentsDownloaded = 0
        PersonLevelRecordsPrinted = $false
        Years = @($yearResults)
    }
}

function Get-HousePtrPdfBytes {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][ValidateRange(2008, 2100)][int]$Year,
        [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_-]{1,64}$')][string]$DocumentId
    )

    $url = "$script:HouseDisclosurePtrBase/$Year/$DocumentId.pdf"
    $bytes = Get-HouseDisclosureHttpBytes -Url $url -MaximumBytes $script:HouseDisclosureMaxPdfBytes
    if ($bytes.Length -lt 5 -or [System.Text.Encoding]::ASCII.GetString($bytes, 0, 5) -cne "%PDF-") {
        [Array]::Clear($bytes, 0, $bytes.Length)
        throw "The official House report response did not have a PDF signature."
    }
    return ,$bytes
}

Export-ModuleMember -Function ConvertFrom-HouseDisclosureXmlText, ConvertFrom-HouseDisclosureIndexZipBytes, Get-HouseAnnualDisclosureRows, Get-HouseDisclosureInventory, Get-HousePtrPdfBytes
