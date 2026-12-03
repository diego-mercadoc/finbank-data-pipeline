# Provision only the development factory. SQL and ADLS must already exist.
[CmdletBinding()]
param(
    [string] $FactoryName = 'adf-finbank-dev-dmc2026',
    [string] $ResourceGroup = 'rg-finbank-dev',
    [string] $Location = 'centralus',
    [string] $AzPython,
    [switch] $Apply
)

$ErrorActionPreference = 'Stop'

function Invoke-AzureCli {
    if ($AzPython) {
        & $AzPython -IBm azure.cli @args
    } else {
        & az @args
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Azure CLI returned exit code $LASTEXITCODE."
    }
}

$definition = @{
    location = $Location
    identity = @{ type = 'SystemAssigned' }
    properties = @{}
    tags = @{ project = 'finbank'; environment = 'dev' }
} | ConvertTo-Json -Depth 5

if (-not $Apply) {
    [ordered]@{
        factory = $FactoryName
        resourceGroup = $ResourceGroup
        definition = $definition | ConvertFrom-Json
    } | ConvertTo-Json -Depth 6
    return
}

$subscription = Invoke-AzureCli account show --query id --output tsv --only-show-errors
$group = Invoke-AzureCli group show --name $ResourceGroup --query name --output tsv --only-show-errors
if ($group -ne $ResourceGroup) { throw "Expected existing group '$ResourceGroup'." }

$provider = Invoke-AzureCli provider show --namespace Microsoft.DataFactory --query registrationState --output tsv --only-show-errors
if ($provider -ne 'Registered') {
    Invoke-AzureCli provider register --namespace Microsoft.DataFactory --wait --output none --only-show-errors
}

$matches = Invoke-AzureCli resource list --resource-group $ResourceGroup --resource-type 'Microsoft.DataFactory/factories' --name $FactoryName --output json --only-show-errors
$existing = @($matches | ConvertFrom-Json)
$uri = "https://management.azure.com/subscriptions/$subscription/resourceGroups/$ResourceGroup/providers/Microsoft.DataFactory/factories/${FactoryName}?api-version=2018-06-01"
if ($existing.Count -eq 0) {
    $file = New-TemporaryFile
    try {
        [System.IO.File]::WriteAllText($file.FullName, $definition)
        Invoke-AzureCli rest --method put --uri $uri --body ("@" + $file.FullName) --output none --only-show-errors
    } finally {
        Remove-Item -LiteralPath $file.FullName
    }
}

for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $result = Invoke-AzureCli rest --method get --uri $uri --output json --only-show-errors | ConvertFrom-Json
    if ($result.location -ne $Location) { throw 'The existing factory is in another region.' }
    if ($result.properties.provisioningState -eq 'Succeeded' -and $result.identity.principalId) {
        [ordered]@{
            factory = $result.name
            resourceGroup = $ResourceGroup
            region = $result.location
            provisioningState = $result.properties.provisioningState
            managedIdentity = $result.identity.type
        } | ConvertTo-Json
        return
    }
    if ($result.properties.provisioningState -in @('Failed', 'Canceled')) {
        throw "Provisioning ended in $($result.properties.provisioningState)."
    }
    Start-Sleep -Seconds 4
}
throw 'Azure did not confirm provisioning and the managed identity within the polling window.'
