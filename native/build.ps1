# Build in a private staging directory. No downloads or global installation.
param(
    [string]$OutputDirectory = (Join-Path (Split-Path $PSScriptRoot) 'voicecloner/_native'),
    [string]$Python,
    [string]$OnnxInclude
)
$ErrorActionPreference = 'Stop'
$compiler = (Get-Command gcc.exe -CommandType Application | Select-Object -First 1).Source
if ((& $compiler -dumpmachine) -notmatch '^x86_64-w64-mingw32') {
    throw 'VoiceCloner requires a MinGW-w64 x86_64 compiler.'
}
if ([bool]$Python -ne [bool]$OnnxInclude) { throw 'Supply both -Python and -OnnxInclude to build both DLLs.' }
if ($OnnxInclude) {
    $OnnxInclude = (Resolve-Path -LiteralPath $OnnxInclude).Path
    $header = Join-Path $OnnxInclude 'onnxruntime_c_api.h'
    if ((Get-FileHash -LiteralPath $header).Hash -ne '1E12CA259F96F6311BC7A4F66D8C61A7C158EEB1C341DD39BE9DD1EBF1EF5B75') {
        throw 'Unexpected ONNX Runtime C header. Use the original v1.18.1 header.'
    }
    $packages = & $Python -B -I -c "import sysconfig;print(sysconfig.get_path('platlib'))"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot locate the Python packages.' }
    $sherpa = Join-Path $packages 'sherpa_onnx/include'
    $header = Join-Path $sherpa 'sherpa-onnx/c-api/c-api.h'
    if ((Get-FileHash -LiteralPath $header).Hash -ne 'EB381CAE3813F7EED54FEF71F853EACAF214B84682E445519F3853500747BB6D') {
        throw 'Expected the sherpa-onnx 2.0.3 C API from the Windows wheel.'
    }
}
$folder = (New-Item -ItemType Directory -Force -Path $OutputDirectory).FullName

function Build-VoiceClonerDll([string]$Name, [string[]]$Flags) {
    $file = "voicecloner_$Name.dll"
    $target = Join-Path $folder $file
    $staging = Join-Path $folder ([guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $staging | Out-Null
    $pending = Join-Path $staging $file
    try {
        # MinGW derives the export name and default preferred image base from -o.
        Push-Location -LiteralPath $staging
        try {
            & $compiler @Flags -O3 -Wall -Wextra -Werror -fno-fast-math -msse2 -shared -static-libgcc `
                '-Wl,--no-insert-timestamp' -s (Join-Path $PSScriptRoot "$Name.c") -o $file
            if ($LASTEXITCODE -ne 0) { throw "$file compilation failed." }
        } finally {
            Pop-Location
        }
        if (Test-Path -LiteralPath $target) {
            if ((Get-FileHash -LiteralPath $target).Hash -ne (Get-FileHash -LiteralPath $pending).Hash) {
                $backup = "$target.$([guid]::NewGuid().ToString('N')).bak"
                [System.IO.File]::Replace($pending, $target, $backup)
                Write-Host "Previous DLL saved to $backup"
            }
        } else {
            [System.IO.File]::Move($pending, $target)
        }
        Get-FileHash -LiteralPath $target -Algorithm SHA256
    } finally {
        if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
        [System.IO.Directory]::Delete($staging)
    }
}

Build-VoiceClonerDll 'audio' @('-std=c11', '-Wl,--dynamicbase,--nxcompat')
if ($OnnxInclude) {
    Build-VoiceClonerDll 'turns' @('-std=gnu11', '-ffp-contract=off',
        '-Wl,--dynamicbase,--nxcompat,--image-base,0x320b50000', "-I$OnnxInclude", "-I$sherpa")
}
