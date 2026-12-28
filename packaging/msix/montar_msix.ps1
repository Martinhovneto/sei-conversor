<#  Monta o MSIX SEM assinatura (é o que vai para o Partner Center; a Store reassina).
    Uso (raiz do repositório, depois do PyInstaller):
      powershell -NoProfile -ExecutionPolicy Bypass -File packaging\msix\montar_msix.ps1 -Versao 1.0.0
    Identidade: variáveis de ambiente MSIX_IDENTITY_NAME, MSIX_PUBLISHER, MSIX_PUBLISHER_DISPLAY_NAME,
    MSIX_DISPLAY_NAME (copiadas da página "Identidade do produto"). Sem elas, gera pacote de desenvolvimento. #>
param([Parameter(Mandatory)][string]$Versao, [string]$Dist = 'dist\SEI Conversor', [string]$Saida = 'dist\msix')
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location $raiz

# --- versão: X.Y.Z -> X.Y.Z.0 (4º campo reservado à Store; 1º > 0; todos <= 65535)
if ($Versao -notmatch '^(\d+)\.(\d+)\.(\d+)$') { throw "versão '$Versao' não é X.Y.Z" }
$c = 1..3 | ForEach-Object { [int]$Matches[$_] }
if ($c[0] -lt 1 -or ($c | Where-Object { $_ -gt 65535 })) { throw "versão '$Versao' fora das regras da Store" }
$versao4 = "$Versao.0"

# --- identidade
$nome  = $env:MSIX_IDENTITY_NAME
$pub   = $env:MSIX_PUBLISHER
$pubDN = $env:MSIX_PUBLISHER_DISPLAY_NAME
$exib  = if ($env:MSIX_DISPLAY_NAME) { $env:MSIX_DISPLAY_NAME } else { 'SEI Conversor' }
$loja  = [bool]($nome -and $pub -and $pubDN)
if (-not $loja) {
  Write-Warning 'MSIX_* não definidas: pacote de DESENVOLVIMENTO (não serve para a Store).'
  $nome = 'SEIConversor.Desenvolvimento'; $pub = 'CN=SEI Conversor Desenvolvimento'; $pubDN = 'SEI Conversor (desenvolvimento)'
}
if ($nome -notmatch '^[A-Za-z0-9.-]{3,50}$' -or $nome.EndsWith('.')) { throw "Identity Name inválido: '$nome'" }
if (-not $pub.StartsWith('CN=')) { throw "Publisher deve começar com CN=: '$pub'" }

# --- ferramentas do SDK (versão mais nova que tenha x64\makeappx.exe); plano B: NuGet BuildTools
function Find-SdkBin {
  $base = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
  $d = Get-ChildItem $base -Directory -ErrorAction SilentlyContinue |
       Where-Object { $_.Name -match '^10\.\d+\.\d+\.\d+$' -and (Test-Path (Join-Path $_.FullName 'x64\makeappx.exe')) } |
       Sort-Object { [version]$_.Name } -Descending | Select-Object -First 1
  if ($d) { return (Join-Path $d.FullName 'x64') }
  $v = '10.0.28000.2705'
  $tmp = Join-Path $env:RUNNER_TEMP "buildtools-$v"
  if (-not (Test-Path $tmp)) {
    $zip = "$tmp.zip"   # Expand-Archive do PowerShell 5.1 exige extensão .zip
    Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.buildtools/$v/microsoft.windows.sdk.buildtools.$v.nupkg" -OutFile $zip
    Expand-Archive $zip -DestinationPath $tmp
  }
  return (Join-Path $tmp 'bin\10.0.28000.0\x64')
}
$sdk = Find-SdkBin
$makeappx = Join-Path $sdk 'makeappx.exe'; $makepri = Join-Path $sdk 'makepri.exe'
foreach ($f in $makeappx, $makepri) { if (-not (Test-Path $f)) { throw "não achei $f" } }
Write-Host "SDK: $sdk"
New-Item -ItemType Directory (Join-Path $raiz 'build\msix') -Force | Out-Null
Set-Content (Join-Path $raiz 'build\msix\sdk.txt') $sdk   # testar_msix.ps1 usa o mesmo signtool

# --- layout do pacote
$stage = Join-Path $raiz 'build\msix\pacote'
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage | Out-Null
Copy-Item (Join-Path $Dist '*') $stage -Recurse
foreach ($exe in 'SEI Conversor.exe', 'sei-conversor.exe') { if (-not (Test-Path (Join-Path $stage $exe))) { throw "falta $exe" } }
$arquivos = Get-ChildItem $stage -Recurse -File
$ruins = $arquivos | Where-Object { $_.FullName -match '[^\x20-\x7E]' -or $_.Extension -in '.pfx', '.snk' }
if ($ruins) { $ruins.FullName; throw 'nomes não-ASCII ou chaves privadas no pacote' }

python packaging\msix\gerar_assets.py sei_conversor\recursos\icone.png (Join-Path $stage 'Assets') (Join-Path $Saida 'loja-imagens')
if ($LASTEXITCODE -ne 0) { throw 'gerar_assets.py falhou' }

# --- manifesto
$esc = { param($s) [System.Security.SecurityElement]::Escape($s) }
$xml = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'AppxManifest.xml.in'))
$trocas = @{ '@IDENTITY_NAME@' = $nome; '@PUBLISHER@' = $pub; '@VERSION@' = $versao4
             '@PUBLISHER_DISPLAY_NAME@' = $pubDN; '@DISPLAY_NAME@' = $exib }
foreach ($k in $trocas.Keys) { $xml = $xml.Replace($k, (& $esc $trocas[$k])) }
if ($xml -match '@[A-Z_]+@') { throw "placeholder sobrando: $($Matches[0])" }
$manifesto = Join-Path $stage 'AppxManifest.xml'
[IO.File]::WriteAllText($manifesto, $xml, (New-Object System.Text.UTF8Encoding $false))
[void][xml]$xml   # falha cedo se o XML estiver malformado

# --- resources.pri só com Assets (não indexa os ~400 arquivos de _internal)
$pri = Join-Path $raiz 'build\msix\pri'
if (Test-Path $pri) { Remove-Item $pri -Recurse -Force }
New-Item -ItemType Directory "$pri\raiz" | Out-Null
Copy-Item (Join-Path $stage 'Assets') "$pri\raiz\Assets" -Recurse
& $makepri createconfig /cf "$pri\priconfig.xml" /dq lang-pt-BR /pv 10.0.0 /o
if ($LASTEXITCODE -ne 0) { throw "makepri createconfig: $LASTEXITCODE" }
$cfg = [xml](Get-Content "$pri\priconfig.xml" -Raw)
$cfg.SelectNodes('//packaging') | ForEach-Object { [void]$_.ParentNode.RemoveChild($_) }  # sem PRIs de pacotes de recurso
$cfg.Save("$pri\priconfig.xml")
& $makepri new /pr "$pri\raiz" /cf "$pri\priconfig.xml" /mn $manifesto /of (Join-Path $stage 'resources.pri') /o
if ($LASTEXITCODE -ne 0) { throw "makepri new: $LASTEXITCODE" }
if (Get-ChildItem $stage -Filter '*.pri' | Where-Object Name -ne 'resources.pri') { throw 'makepri gerou PRIs extras' }
& $makepri dump /if (Join-Path $stage 'resources.pri') /of "$pri\dump.xml" /dt Detailed /o
if ((Get-Content "$pri\dump.xml" -Raw) -notmatch 'targetsize-256_altform-unplated') { throw 'resources.pri sem as variantes targetsize' }

# --- empacota (MakeAppx valida o manifesto contra o schema)
New-Item -ItemType Directory $Saida -Force | Out-Null
$sufixo = if ($loja) { 'Loja' } else { 'Desenvolvimento' }
$msix = Join-Path $Saida "SEI-Conversor-$Versao-Windows-x64-$sufixo.msix"
& $makeappx pack /d $stage /p $msix /h SHA256 /o
if ($LASTEXITCODE -ne 0) { throw "makeappx pack: $LASTEXITCODE" }
Write-Host ("MSIX: {0} ({1:N1} MB) sha256={2}" -f $msix, ((Get-Item $msix).Length / 1MB), (Get-FileHash $msix).Hash)
if ($env:GITHUB_OUTPUT) {
  "msix=$msix" | Out-File $env:GITHUB_OUTPUT -Append -Encoding utf8
  "loja=$($loja.ToString().ToLower())" | Out-File $env:GITHUB_OUTPUT -Append -Encoding utf8
}
