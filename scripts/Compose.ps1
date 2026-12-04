# Shared container-engine helpers.
#
# The stack must run under either Podman or Docker without editing every script.
# Dot-source this file and use Invoke-Compose / Invoke-Engine instead of calling
# `docker` or `podman` directly.
#
# Selection order:
#   1. $env:CAPITAL_OBSERVATORY_ENGINE when set (e.g. 'podman' or 'docker');
#   2. podman, but only when its host CLI is actually connected (`podman info`);
#   3. docker as the fallback.
#
# Preferring a *working* Podman avoids selecting it merely because the binary is
# installed while its machine is unreachable.

function Get-ContainerEngine {
    [CmdletBinding()]
    param()

    if ($env:CAPITAL_OBSERVATORY_ENGINE) {
        return $env:CAPITAL_OBSERVATORY_ENGINE
    }
    if (Get-Command podman -ErrorAction SilentlyContinue) {
        & podman info *> $null
        if ($LASTEXITCODE -eq 0) { return 'podman' }
    }
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        return 'docker'
    }
    throw 'No connected container engine found. Install/start Podman or Docker, or set CAPITAL_OBSERVATORY_ENGINE.'
}

function Invoke-Compose {
    [CmdletBinding()]
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)

    $engine = Get-ContainerEngine
    & $engine compose @Arguments
}

function Invoke-Engine {
    [CmdletBinding()]
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)

    $engine = Get-ContainerEngine
    & $engine @Arguments
}

function Get-ComposeContainerId {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$Service,
        [string[]]$ComposeArguments = @()
    )

    $engine = Get-ContainerEngine
    $all = @($ComposeArguments) + @('ps', '-q', $Service)
    $id = (& $engine compose @all | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($id)) {
        throw "Could not resolve the container id for service '$Service'."
    }
    return $id
}
