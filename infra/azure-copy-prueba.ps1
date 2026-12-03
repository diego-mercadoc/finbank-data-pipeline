# Publish a one-row SQL to Parquet probe using the existing development factory.
[CmdletBinding()]
param(
    [string] $AzPython,
    [string] $Group = 'rg-finbank-dev',
    [string] $Factory = 'adf-finbank-dev-dmc2026',
    [string] $SqlServer = 'finbank-dev-sql-dmc2026',
    [string] $Database = 'finbank-origen',
    [string] $Storage = 'stfinbankdevdmc2026',
    [string] $SqlEndpointName = 'origen-sql-dev',
    [switch] $GrantStorage,
    [switch] $Run
)
$ErrorActionPreference = 'Stop'
function Az {
    if ($AzPython) { & $AzPython -IBm azure.cli @args } else { & az.cmd @args }
    if ($LASTEXITCODE -ne 0) { throw "Azure CLI failed ($LASTEXITCODE)." }
}
function Set-FactoryResource($Path, $Definition) {
    $scratch = New-TemporaryFile
    try {
        [System.IO.File]::WriteAllText($scratch.FullName, ($Definition | ConvertTo-Json -Depth 20))
        Az rest --method put --uri "$arm/${Path}?api-version=2018-06-01" --body ("@" + $scratch.FullName) --output none --only-show-errors
    } finally {
        Remove-Item -LiteralPath $scratch.FullName
    }
}

$sub = Az account show --query id -o tsv --only-show-errors
$root = "/subscriptions/$sub/resourceGroups/$Group/providers"
$arm = "https://management.azure.com$root/Microsoft.DataFactory/factories/$Factory"
if ($GrantStorage) {
    $principal = Az rest --method get --uri "${arm}?api-version=2018-06-01" --query identity.principalId -o tsv --only-show-errors
    if (-not $principal) { throw 'Factory managed identity is missing.' }
    $scope = "$root/Microsoft.Storage/storageAccounts/$Storage/blobServices/default/containers/bronze"
    $count = Az role assignment list --scope $scope --assignee-object-id $principal --query "[?roleDefinitionName=='Storage Blob Data Contributor'] | length(@)" -o tsv --only-show-errors
    if ($count -eq '0') {
        Az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role 'Storage Blob Data Contributor' --scope $scope -o none --only-show-errors
    }
}
$runtime = @{ type = 'IntegrationRuntimeReference'; referenceName = 'PrivateCentralUS' }
$endpoint = "managedVirtualNetworks/default/managedPrivateEndpoints/$SqlEndpointName"
$pipeline = 'CopiarPruebaConexion'
if (-not $Run) {
    Set-FactoryResource 'managedVirtualNetworks/default' @{ properties = @{} }
    Set-FactoryResource 'integrationRuntimes/PrivateCentralUS' @{
        properties = @{
            type = 'Managed'
            managedVirtualNetwork = @{ type = 'ManagedVirtualNetworkReference'; referenceName = 'default' }
            typeProperties = @{ computeProperties = @{ location = 'Central US' } }
        }
    }
    Set-FactoryResource $endpoint @{
        properties = @{
            privateLinkResourceId = "$root/Microsoft.Sql/servers/$SqlServer"
            groupId = 'sqlServer'
            fqdns = @("$SqlServer.database.windows.net")
        }
    }
    Set-FactoryResource 'linkedservices/OrigenSqlPrueba' @{
        properties = @{
            type = 'AzureSqlDatabase'; connectVia = $runtime
            typeProperties = @{
                server = "$SqlServer.database.windows.net"; database = $Database
                authenticationType = 'SystemAssignedManagedIdentity'; encrypt = 'mandatory'
                trustServerCertificate = $false
            }
        }
    }
    Set-FactoryResource 'linkedservices/AdlsBronzePrueba' @{
        properties = @{
            type = 'AzureBlobFS'; connectVia = $runtime
            typeProperties = @{ url = "https://$Storage.dfs.core.windows.net" }
        }
    }
    Set-FactoryResource 'datasets/PruebaConexionSql' @{
        properties = @{
            type = 'AzureSqlTable'; linkedServiceName = @{ type = 'LinkedServiceReference'; referenceName = 'OrigenSqlPrueba' }
            typeProperties = @{ schema = 'origen'; table = 'PRUEBA_CONEXION' }
        }
    }
    Set-FactoryResource 'datasets/PruebaConexionParquet' @{
        properties = @{
            type = 'Parquet'; linkedServiceName = @{ type = 'LinkedServiceReference'; referenceName = 'AdlsBronzePrueba' }
            typeProperties = @{ location = @{
                type = 'AzureBlobFSLocation'; fileSystem = 'bronze'; folderPath = 'pruebas'; fileName = 'prueba_conexion.parquet'
            }; compressionCodec = 'snappy' }
        }
    }
    Set-FactoryResource "pipelines/$pipeline" @{
        properties = @{ activities = @(@{
            name = 'CopiarUnaFila'; type = 'Copy'
            policy = @{ timeout = '0.00:10:00'; retry = 0 }
            inputs = @(@{ type = 'DatasetReference'; referenceName = 'PruebaConexionSql' })
            outputs = @(@{ type = 'DatasetReference'; referenceName = 'PruebaConexionParquet' })
            typeProperties = @{
                source = @{ type = 'AzureSqlSource' }
                sink = @{ type = 'ParquetSink'; storeSettings = @{ type = 'AzureBlobFSWriteSettings' } }
                translator = @{ type = 'TabularTranslator'; typeConversion = $true }
            }
        }) }
    }
}
$status = Az rest --method get --uri "$arm/${endpoint}?api-version=2018-06-01" --query '{connection:properties.connectionState.status,provisioning:properties.provisioningState}' -o json --only-show-errors | ConvertFrom-Json
$state = $status.connection
if (-not $Run) {
    @{ pipeline = $pipeline; privateEndpoint = $state; endpointProvisioning = $status.provisioning; target = 'bronze/pruebas/prueba_conexion.parquet' } | ConvertTo-Json
    return
}
if ($state -ne 'Approved') { throw "SQL private endpoint is not approved. Provisioning: $($status.provisioning). Connection: $state." }
$runId = Az rest --method post --uri "$arm/pipelines/$pipeline/createRun?api-version=2018-06-01" --query runId -o tsv --only-show-errors
$deadline = (Get-Date).AddMinutes(12)
do {
    $runState = Az rest --method get --uri "$arm/pipelineruns/${runId}?api-version=2018-06-01" --query status -o tsv --only-show-errors
    if ($runState -in @('Failed','Succeeded','Cancelled')) { break }
    Start-Sleep -Seconds 5
} while ((Get-Date) -lt $deadline)
$interval = @{ lastUpdatedAfter = (Get-Date).ToUniversalTime().AddHours(-1).ToString('o'); lastUpdatedBefore = (Get-Date).ToUniversalTime().AddHours(1).ToString('o') } | ConvertTo-Json -Compress
$requestFile = New-TemporaryFile
try {
    [System.IO.File]::WriteAllText($requestFile.FullName, $interval)
    $counts = Az rest --method post --uri "$arm/pipelineruns/$runId/queryActivityruns?api-version=2018-06-01" --body ("@" + $requestFile.FullName) --query "value[].{activity:activityName,status:status,rowsRead:output.rowsRead,rowsCopied:output.rowsCopied,filesWritten:output.filesWritten,dataWritten:output.dataWritten,errorCode:error.errorCode}" --only-show-errors | ConvertFrom-Json
} finally { Remove-Item -LiteralPath $requestFile.FullName }
@{ runId = $runId; status = $runState; results = @($counts) } | ConvertTo-Json -Depth 6
