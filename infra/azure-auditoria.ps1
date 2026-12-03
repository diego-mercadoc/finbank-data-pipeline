# Deploy the budget-limited diagnostics workspace and connect ADF and SQL.
[CmdletBinding()]
param(
    [string] $AzPython,
    [string] $Group = 'rg-finbank-dev',
    [string] $Factory = 'adf-finbank-dev-dmc2026',
    [string] $SqlServer = 'finbank-dev-sql-dmc2026',
    [string] $Database = 'finbank-origen',
    [string] $Workspace = 'log-finbank-dev-dmc2026',
    [string] $Vault = 'kv-finbank-dev-dmc2026',
    [string] $Region = 'centralus'
)
$ErrorActionPreference = 'Stop'
function Az {
    if ($AzPython) { & $AzPython -IBm azure.cli @args } else { & az.cmd @args }
    if ($LASTEXITCODE -ne 0) { throw "Azure CLI failed ($LASTEXITCODE)." }
}
foreach ($namespace in 'Microsoft.OperationalInsights','Microsoft.Insights','Microsoft.KeyVault') {
    $state = Az provider show --namespace $namespace --query registrationState -o tsv --only-show-errors
    if ($state -ne 'Registered') {
        Az provider register --namespace $namespace -o none --only-show-errors
    }
}
foreach ($namespace in 'Microsoft.OperationalInsights','Microsoft.Insights','Microsoft.KeyVault') {
    if ((Az provider show --namespace $namespace --query registrationState -o tsv --only-show-errors) -ne 'Registered') {
        Az provider register --namespace $namespace --wait -o none --only-show-errors
    }
}
$subscription = Az account show --query id -o tsv --only-show-errors
$arm = "/subscriptions/$subscription/resourceGroups/$Group/providers"
$factoryId = "$arm/Microsoft.DataFactory/factories/$Factory"
$sqlId = "$arm/Microsoft.Sql/servers/$SqlServer/databases/$Database"
$logId = Az monitor log-analytics workspace create -g $Group -n $Workspace -l $Region --sku PerGB2018 --retention-time 30 --quota 0.1 --query id -o tsv --only-show-errors
if (-not $logId) { throw 'Log Analytics workspace ID missing.' }
$enabledLogs = '[{"category":"PipelineRuns","enabled":true},{"category":"ActivityRuns","enabled":true},{"category":"TriggerRuns","enabled":true}]'
$logFile = New-TemporaryFile
try {
    [System.IO.File]::WriteAllText($logFile.FullName, $enabledLogs)
    Az monitor diagnostic-settings create --name finbank-adf --resource $factoryId --workspace $logId --logs ("@" + $logFile.FullName) --export-to-resource-specific true -o none --only-show-errors
} finally { Remove-Item -LiteralPath $logFile.FullName }
Az sql db audit-policy update -g $Group -s $SqlServer -n $Database --state Enabled --lats Enabled --lawri $logId --actions BATCH_COMPLETED_GROUP SUCCESSFUL_DATABASE_AUTHENTICATION_GROUP FAILED_DATABASE_AUTHENTICATION_GROUP -o none --only-show-errors
Az keyvault create -g $Group -n $Vault -l $Region --sku standard --enable-rbac-authorization true -o none --only-show-errors
[ordered]@{
    region = $Region
    workspace = $Workspace
    workspaceSku = 'PerGB2018'
    workspaceDailyQuotaGb = 0.1
    factoryDiagnostics = @('PipelineRuns','ActivityRuns','TriggerRuns')
    sqlDatabase = $Database
    sqlAudit = 'Enabled'
    vault = $Vault
} | ConvertTo-Json -Depth 4
