<#  Testa o MSIX no runner: assina uma CÓPIA com certificado descartável, instala, converte pelo alias,
    abre a janela pelo menu Iniciar (AUMID), roda o WACK (opcional) e desinstala.
    Uso: powershell -NoProfile -ExecutionPolicy Bypass -File packaging\msix\testar_msix.ps1 -Msix <arquivo> [-Wack] #>
param([Parameter(Mandatory)][string]$Msix, [string]$Saida = 'dist\msix\teste', [switch]$Wack)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $raiz
New-Item -ItemType Directory $Saida -Force | Out-Null

$man = [xml](Get-Content 'build\msix\pacote\AppxManifest.xml' -Raw)
$nome = $man.Package.Identity.Name; $pub = $man.Package.Identity.Publisher
$sdk = (Get-Content 'build\msix\sdk.txt' -Raw).Trim()   # gravado por montar_msix.ps1

# 1) cópia assinada (o .msix original continua SEM assinatura, para a Store)
$teste = Join-Path $Saida ((Split-Path $Msix -Leaf) -replace '-(Loja|Desenvolvimento)\.msix$', '-Teste-assinado.msix')
Copy-Item $Msix $teste -Force
$cert = New-SelfSignedCertificate -Type Custom -Subject $pub -KeyUsage DigitalSignature -FriendlyName 'SEI Conversor CI' `
          -CertStoreLocation 'Cert:\CurrentUser\My' -TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.3', '2.5.29.19={text}')
& (Join-Path $sdk 'signtool.exe') sign /fd SHA256 /sha1 $cert.Thumbprint $teste
if ($LASTEXITCODE -ne 0) { throw "signtool: $LASTEXITCODE" }
$cer = Join-Path $Saida 'SEI-Conversor-teste.cer'          # só a chave pública; nenhum .pfx sai do runner
Export-Certificate -Cert $cert -FilePath $cer | Out-Null
Import-Certificate -FilePath $cer -CertStoreLocation 'Cert:\LocalMachine\TrustedPeople' | Out-Null
reg add 'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock' /t REG_DWORD /f /v AllowAllTrustedApps /d 1 | Out-Null

try {
  # 2) instala
  Add-AppxPackage -Path $teste
  $pkg = Get-AppxPackage -Name $nome
  if (-not $pkg) { throw 'pacote não registrado' }
  Write-Host "instalado: $($pkg.PackageFullName) em $($pkg.InstallLocation)"

  # 3) linha de comando pelo ALIAS (caminho completo: o PATH do passo pode não ter WindowsApps)
  $alias = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\sei-conversor.exe'
  for ($i = 0; $i -lt 30 -and -not (Test-Path $alias); $i++) { Start-Sleep 1 }
  if (-not (Test-Path $alias)) { throw "alias não criado: $alias" }
  & $alias --versao
  if ($LASTEXITCODE -ne 0) { throw "--versao pelo alias: $LASTEXITCODE" }
  & $alias amostras_ci -o saida_msix -f json -q          # caminhos RELATIVOS: prova que o cwd do terminal é herdado
  if ($LASTEXITCODE -ne 0) { throw "conversão pelo alias: $LASTEXITCODE" }
  $d = Get-Content saida_msix\processo_pdf.json -Raw -Encoding utf8 | ConvertFrom-Json
  if ($d.documentos.Count -ne 3 -or $d.documentos[2].paginas_com_ocr[0] -ne 4) { throw 'saída do MSIX incorreta (OCR?)' }
  Write-Host "alias OK: $($d.documentos.Count) documentos, OCR na página $($d.documentos[2].paginas_com_ocr[0])"

  # 3b) "ao lado do arquivo" numa pasta comum (fora de AppData): tem de aparecer para quem está FORA do pacote
  $comum = Join-Path $env:RUNNER_TEMP 'msix_ao_lado'; New-Item -ItemType Directory $comum -Force | Out-Null
  Copy-Item amostras_ci\processo.pdf $comum
  & $alias (Join-Path $comum 'processo.pdf') -f json -q
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $comum 'processo.json'))) { throw 'saída ao lado do PDF não ficou visível' }

  # 3c) INFORMATIVO: PDF dentro de %TEMP% (AppData\Local) — a saída fica visível fora do pacote?
  $tmp = Join-Path $env:TEMP 'sei_msix_appdata'; New-Item -ItemType Directory $tmp -Force | Out-Null
  Copy-Item amostras_ci\processo.pdf $tmp
  & $alias (Join-Path $tmp 'processo.pdf') -f json -q
  $privado = Join-Path $env:LOCALAPPDATA "Packages\$($pkg.PackageFamilyName)\LocalCache\Local\Temp\sei_msix_appdata\processo.json"
  Write-Host ("AppData: visível fora do pacote = {0}; no LocalCache privado = {1}" -f (Test-Path (Join-Path $tmp 'processo.json')), (Test-Path $privado))

  # 4) janela pelo AUMID (mesmo caminho do menu Iniciar). Variáveis de ambiente NÃO chegam por aqui.
  Start-Process "shell:AppsFolder\$($pkg.PackageFamilyName)!SEIConversor"
  $p = $null
  for ($i = 0; $i -lt 60 -and -not $p; $i++) { Start-Sleep 1; $p = Get-Process -Name 'SEI Conversor' -ErrorAction SilentlyContinue | Select-Object -First 1 }
  if (-not $p) { throw 'a janela não iniciou' }
  Start-Sleep 8; $p.Refresh()
  if ($p.HasExited) { throw "a janela fechou sozinha (código $($p.ExitCode))" }
  if (-not $p.Path.StartsWith($pkg.InstallLocation, [StringComparison]::OrdinalIgnoreCase)) { throw "processo fora do pacote: $($p.Path)" }
  Write-Host "janela OK: '$($p.MainWindowTitle)' ($($p.Path))"
  Stop-Process -Id $p.Id -Force
}
finally {
  Get-AppxPackage -Name $nome | Remove-AppxPackage
}

# 5) WACK (opcional; instala/desinstala sozinho; precisa do certificado ainda confiável)
if ($Wack) {
  $appcert = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\App Certification Kit\appcert.exe'
  if (-not (Test-Path $appcert)) { Write-Warning "WACK ausente: $appcert" }
  else {
    $rel = Join-Path (Resolve-Path $Saida).Path 'wack.xml'
    & $appcert reset
    & $appcert test -appxpackagepath (Resolve-Path $teste).Path -reportoutputpath $rel
    Write-Host "appcert saiu com $LASTEXITCODE; relatório: $rel"
  }
}
Get-ChildItem 'Cert:\LocalMachine\TrustedPeople', 'Cert:\CurrentUser\My' | Where-Object Thumbprint -eq $cert.Thumbprint | Remove-Item
