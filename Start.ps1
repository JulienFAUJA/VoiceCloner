param([switch]$Cuda, [switch]$InstallOnly, [switch]$Check)
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules;$env:PSModulePath"
if (-not $env:VC_HOME) { $env:VC_HOME = Join-Path $env:LOCALAPPDATA 'VoiceCloner' }
$base = if ($env:VC_RUNTIME) { $env:VC_RUNTIME } else { Join-Path $env:VC_HOME 'Runtime' }
$tools = Join-Path $base 'tools'
$env:PYTHONPATH = $null
$env:PYTHONHOME = $null
$env:PYTHONNOUSERSITE = '1'
$env:UV_CACHE_DIR = Join-Path $base 'cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $base 'python'
$env:UV_HTTP_TIMEOUT = '300'
$env:UV_LINK_MODE = 'copy'
$env:UV_NO_CONFIG = '1'
$env:PATH = "$tools;$env:PATH"
$variant = if ($Cuda) { 'cuda124' } else { 'cpu' }
$venv = Join-Path $base $variant
$python = Join-Path $venv 'Scripts\python.exe'
$uv = Join-Path $tools 'uv.exe'
$req = Join-Path $PSScriptRoot 'requirements.txt'
$stamp = Join-Path $venv ((Get-FileHash $req).Hash + '.ok')
$ProgressPreference = 'SilentlyContinue'
New-Item -ItemType Directory -Force $tools | Out-Null
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
function Get-VerifiedFile($Url, $Name, $Sha) {
    $file = Join-Path $tools $Name
    if (!(Test-Path $file) -or (Get-FileHash $file).Hash -ne $Sha) {
        Write-Host "Download / Telechargement  $Name"
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile "$file.part"
        if ((Get-FileHash "$file.part").Hash -ne $Sha) { throw "SHA-256 $Name" }
        Move-Item -LiteralPath "$file.part" -Destination $file -Force
    }
    return $file
}
function Invoke-UvChecked {
    & $uv @args
    if ($LASTEXITCODE) { throw 'uv installation failed' }
}
if (!(Test-Path $stamp) -or !(Test-Path $python)) {
    $zip = Get-VerifiedFile 'https://files.pythonhosted.org/packages/bf/58/06a44d31faa6c149eb8ff52b5f8788a1a7ab49a99600d648c49c96d0f53d/uv-0.14.0-py3-none-win_amd64.whl' 'uv.zip' 'bf2aa77b0798ddc74520593c4a89f37deca603761eec08a792587a934f42ecb3'
    Expand-Archive -LiteralPath $zip -DestinationPath "$base\bootstrap" -Force
    $binary = Get-ChildItem "$base\bootstrap" -Recurse -Filter uv.exe | Select-Object -First 1
    Copy-Item -LiteralPath $binary.FullName -Destination $uv -Force
    if (!(Test-Path $python)) {
        Invoke-UvChecked venv --managed-python --python 3.11.18 $venv
    }
    if ($Cuda) {
        Invoke-UvChecked pip install --python $python --index https://download.pytorch.org/whl/cu124 torch==2.6.0+cu124 torchaudio==2.6.0+cu124
    }
    Invoke-UvChecked pip install --python $python --only-binary :all: -r $req
    Invoke-UvChecked pip check --python $python
    Set-Content -Path $stamp -Value $variant
}
if (!(Test-Path "$tools\ffmpeg.exe") -or !(Test-Path "$tools\ffprobe.exe")) {
    $ff = Get-VerifiedFile 'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip' 'ffmpeg.zip' 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'
    Expand-Archive -LiteralPath $ff -DestinationPath "$base\ffmpeg" -Force
    foreach ($name in 'ffprobe.exe','ffmpeg.exe') {
        $binary = Get-ChildItem "$base\ffmpeg" -Recurse -Filter $name | Select-Object -First 1
        Copy-Item -LiteralPath $binary.FullName -Destination "$tools\$name" -Force
    }
}
if (!(Test-Path "$tools\node.exe")) {
    try {
        $null = Get-VerifiedFile 'https://nodejs.org/dist/v24.12.0/win-x64/node.exe' 'node.exe' '2ffe3acc0458fdde999f50d11809bbe7c9b7ef204dcf17094e325d26ace101d8'
    } catch { Write-Warning "YouTube / Node.js : $_" }
}
if ($Check) {
    '{"op":"audit"}' | & $python -I -X utf8 "$PSScriptRoot\main.py" --worker
    exit $LASTEXITCODE
} elseif (!$InstallOnly) {
    & $python -I -X utf8 "$PSScriptRoot\main.py"
    exit $LASTEXITCODE
}
