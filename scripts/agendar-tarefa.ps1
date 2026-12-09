# Cria (ou recria) a tarefa diária no Agendador de Tarefas do Windows.
# Uso, no PowerShell, na pasta do projeto:
#   powershell -ExecutionPolicy Bypass -File .\scripts\agendar-tarefa.ps1            (horário padrão 07:00)
#   powershell -ExecutionPolicy Bypass -File .\scripts\agendar-tarefa.ps1 -Hora 08:30
#
# - Dispara todo dia no horário escolhido E também ao entrar no Windows, ao acordar da suspensão e
#   ao desbloquear a tela (2 minutos depois, para dar tempo da internet conectar).
# - Quem decide se roda é src\rotina_se_pendente.py: só roda a rotina se ela ainda não foi concluída
#   hoje (no máximo uma rotina com sucesso por dia; se falhar, tenta de novo depois de 3 horas).
# - Só com o seu usuário logado (o token do Google é do seu usuário).
# - Usa pythonw.exe: não abre janela. Os logs ficam em data\logs\daily\ (gatilhos.log mostra cada disparo).
param([string]$Hora = "07:00")

$ErrorActionPreference = "Stop"
$Projeto = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Python = Join-Path $Projeto ".venv\Scripts\pythonw.exe"
$Script = Join-Path $Projeto "src\rotina_se_pendente.py"
$Nome = "Dashboard Clientes - rotina diaria"
$Usuario = "$env:USERDOMAIN\$env:USERNAME"
$Ns = "Root/Microsoft/Windows/TaskScheduler"

if (-not (Test-Path $Python)) { throw "Não encontrei $Python. Crie o ambiente virtual primeiro (README, Instalação)." }

$acao = New-ScheduledTaskAction -Execute $Python -Argument "`"$Script`"" -WorkingDirectory $Projeto

# 1) todo dia no horário
$diario = New-ScheduledTaskTrigger -Daily -At $Hora
# 2) ao entrar no Windows (ligar ou reiniciar o PC)
$logon = New-ScheduledTaskTrigger -AtLogOn -User $Usuario
$logon.Delay = "PT2M"
# 3) ao acordar da suspensão (evento 1 do Power-Troubleshooter no log Sistema)
$evento = New-CimInstance -CimClass (Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace $Ns) -ClientOnly
$evento.Subscription = "<QueryList><Query Id='0' Path='System'><Select Path='System'>*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]</Select></Query></QueryList>"
$evento.Delay = "PT2M"
$evento.Enabled = $true
# 4) ao desbloquear a tela (StateChange 8 = SessionUnlock)
$desbloqueio = New-CimInstance -CimClass (Get-CimClass -ClassName MSFT_TaskSessionStateChangeTrigger -Namespace $Ns) -ClientOnly
$desbloqueio.StateChange = 8
$desbloqueio.UserId = $Usuario
$desbloqueio.Delay = "PT2M"
$desbloqueio.Enabled = $true

$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId $Usuario -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $Nome -Action $acao -Trigger @($diario, $logon, $evento, $desbloqueio) -Settings $config `
    -Principal $principal -Description "Backup semanal, coleta GA4/GSC de 7 dias, alertas e retenção do dashboard de clientes. Roda no máximo uma vez por dia com sucesso: às $Hora, ao entrar no Windows, ao acordar ou ao desbloquear, se ainda não rodou." -Force | Out-Null

$t = Get-ScheduledTask -TaskName $Nome
Write-Output "Tarefa '$Nome' criada (estado: $($t.State)): às $Hora, ao entrar no Windows, ao acordar e ao desbloquear; roda só se ainda não rodou hoje."
