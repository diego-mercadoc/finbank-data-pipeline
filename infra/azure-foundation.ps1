# Plan or provision the Azure SQL and ADLS foundation for a FinBank environment.
[CmdletBinding()]
param(
    [ValidateSet('dev', 'prod')] [string] $Environment = 'dev',
    [string] $Group = 'rg-finbank-dev',
    [string] $SqlServer = 'finbank-dev-sql-dmc2026',
    [string] $Storage = 'stfinbankdevdmc2026',
    [string] $Database = 'finbank-origen',
    [string] $Region = 'centralus',
    [ValidateSet('Standard_LRS','Standard_ZRS')] [string] $StorageSku = 'Standard_ZRS',
    [string] $AdminName,
    [guid] $AdminObjectId,
    [string] $AzPython,
    [switch] $Apply
)
$ErrorActionPreference = 'Stop'
if ($Environment -eq 'prod' -and (
    $Group -eq 'rg-finbank-dev' -or $SqlServer -eq 'finbank-dev-sql-dmc2026' -or $Storage -eq 'stfinbankdevdmc2026')) {
    throw 'Specify distinct resource group, SQL server and storage names for prod.'
}
$plan = [ordered]@{
    environment = $Environment; region = $Region; group = $Group
    sqlServer = $SqlServer; database = $Database; freeLimit = $true; freeLimitExhaustion = 'AutoPause'
    storage = $Storage; storageSku = $StorageSku; hierarchicalNamespace = $true
    anonymousBlobAccess = $false; containers = @('bronze', 'silver', 'gold')
}
if (!$Apply) { $plan | ConvertTo-Json; return }
if (!$AdminName -or $AdminObjectId -eq [guid]::Empty) { throw 'Provide the Microsoft Entra SQL admin name and object ID.' }
function Az {
    if ($AzPython) { & $AzPython -IBm azure.cli @args } else { & az.cmd @args }
    if ($LASTEXITCODE -ne 0) { throw "Azure CLI failed ($LASTEXITCODE)." }
}
Az group create -n $Group -l $Region -o none --only-show-errors
$servers = Az sql server list -g $Group --query "[?name=='$SqlServer'].name | [0]" -o tsv --only-show-errors
if (!$servers) {
    Az sql server create -g $Group -n $SqlServer -l $Region --enable-ad-only-auth --external-admin-principal-type User --external-admin-name $AdminName --external-admin-sid $AdminObjectId --minimal-tls-version 1.2 -o none --only-show-errors
}
$db = Az sql db list -g $Group -s $SqlServer --query "[?name=='$Database'].name | [0]" -o tsv --only-show-errors
if (!$db) {
    Az sql db create -g $Group -s $SqlServer -n $Database --edition GeneralPurpose --family Gen5 --capacity 2 --compute-model Serverless --use-free-limit --free-limit-exhaustion-behavior AutoPause -o none --only-show-errors
}
$policy = Az sql db show -g $Group -s $SqlServer -n $Database --query '{free:useFreeLimit,exhaustion:freeLimitExhaustionBehavior}' -o json --only-show-errors | ConvertFrom-Json
if (!$policy.free -or $policy.exhaustion -ne 'AutoPause') { throw 'Existing SQL database does not meet the cost policy.' }
$accounts = Az storage account list -g $Group --query "[?name=='$Storage'].name | [0]" -o tsv --only-show-errors
if (!$accounts) {
    Az storage account create -g $Group -n $Storage -l $Region --sku $StorageSku --kind StorageV2 --access-tier Hot --enable-hierarchical-namespace true --allow-blob-public-access false --min-tls-version TLS1_2 --https-only true -o none --only-show-errors
}
$account = Az storage account show -g $Group -n $Storage --query '{hns:isHnsEnabled,anonymous:allowBlobPublicAccess,sku:sku.name}' -o json --only-show-errors | ConvertFrom-Json
if (!$account.hns -or $account.anonymous -or $account.sku -ne $StorageSku) { throw 'Existing storage does not meet the plan.' }
foreach ($layer in $plan.containers) {
    Az storage container-rm create -g $Group --storage-account $Storage --name $layer --public-access off -o none --only-show-errors
}
$plan | ConvertTo-Json
