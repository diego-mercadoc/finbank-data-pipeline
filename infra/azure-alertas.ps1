# Configure Azure Monitor email for the FinBank development Data Factory.
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Email,
    [string] $AzPython,
    [string] $Group = 'rg-finbank-dev',
    [string] $Factory = 'adf-finbank-dev-dmc2026'
)
$ErrorActionPreference = 'Stop'
function Az {
    if ($AzPython) { & $AzPython -IBm azure.cli @args } else { & az.cmd @args }
    if ($LASTEXITCODE -ne 0) { throw "Azure CLI failed ($LASTEXITCODE)." }
}
$groupName = 'finbank-monitor-dev'
$sub = Az account show --query id -o tsv --only-show-errors
$factoryId = "/subscriptions/$sub/resourceGroups/$Group/providers/Microsoft.DataFactory/factories/$Factory"
$groupId = Az monitor action-group create -g $Group -n $groupName --short-name FinBankDev --action email Responsable $Email usecommonalertschema --query id -o tsv --only-show-errors
$rules = @(
    @{ Name = 'FinBank-dev-fallo'; Metric = 'PipelineFailedRuns'; Pipeline = 'FinBankMedallonDev FinBankVerificarAccesoAdls'; Severity = 2 },
    @{ Name = 'FinBank-dev-exito'; Metric = 'PipelineSucceededRuns'; Pipeline = 'FinBankMedallonDev'; Severity = 4 },
    @{ Name = 'FinBank-dev-volumen'; Metric = 'PipelineSucceededRuns'; Pipeline = 'FinBankAvisoVolumen'; Severity = 3 }
)
foreach ($rule in $rules) {
    $condition = "total $($rule.Metric) > 0 where Name includes $($rule.Pipeline)"
    Az monitor metrics alert create -g $Group -n $rule.Name --scopes $factoryId --condition $condition --severity $rule.Severity --window-size 15m --evaluation-frequency 1m --action $groupId --description "FinBank lab. See ADF Monitor for activities and details." -o none --only-show-errors
}
[ordered]@{ actionGroup = $groupName; receiverType = 'Email'; rules = $rules } | ConvertTo-Json -Depth 4
