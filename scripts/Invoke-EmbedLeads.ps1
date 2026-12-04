param([string]$Model = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$envPath = Join-Path $root '.env'
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Run Initialize-Local.ps1 first.' }
. (Join-Path $PSScriptRoot 'Compose.ps1')
# The collector image installs the optional 'embeddings' extra (fastembed). The
# model is downloaded on first use into a writable cache inside the container.
# Call the engine directly: `-e` would be parsed as an ambiguous helper parameter.
$engine = Get-ContainerEngine
& $engine compose --env-file $envPath -f (Join-Path $root 'infra/compose.yaml') `
    exec -T `
    -e "OBSERVATORY_EMBEDDING_MODEL=$Model" `
    -e "HF_HOME=/tmp/hf" `
    -e "FASTEMBED_CACHE_PATH=/tmp/fastembed" `
    -e "HOME=/tmp" `
    collector python -m observatory.cli embed-leads --execute
