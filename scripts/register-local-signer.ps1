param(
    [Parameter(Mandatory=$true)][string]$KeyPath,
    [string]$Branch = 'feature/g3-sense-hd-20261201'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$key = (Resolve-Path -LiteralPath $KeyPath).Path
$python = (Get-Command py.exe -ErrorAction Stop).Source
$signer = Join-Path $PSScriptRoot 'sign_dev_local.py'
if ($key.Contains('"') -or $signer.Contains('"') -or $Branch -notmatch '^[A-Za-z0-9._/-]+$') { throw 'Invalid path or branch' }
& gh auth status
if ($LASTEXITCODE -ne 0) { throw 'Authenticate locally with gh auth login first.' }
& $python -m pip install -r (Join-Path $root 'requirements-signing.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& $python $signer --key $key --branch $Branch --check
if ($LASTEXITCODE -ne 0) { throw 'Signing preflight failed. Task not registered.' }
$action = New-ScheduledTaskAction -Execute $python -Argument ('"{0}" --key "{1}" --branch "{2}"' -f $signer,$key,$Branch) -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 15) -RepetitionDuration (New-TimeSpan -Days 3650)
$principal = New-ScheduledTaskPrincipal -UserId ([System.Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 12)
Register-ScheduledTask -TaskName 'G3 Dev local signing' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Locally sign verified G3 Dev firmware. Private key never uploaded.' -Force | Out-Null
Write-Host 'Registered G3 Dev local signing. Runs while this user is logged in.'
