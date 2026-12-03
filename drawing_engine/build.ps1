param(
    [string]$Compiler = 'D:\program\mingw\bin\g++.exe',
    [string]$OpenCV = 'D:\program\opencv490'
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$sourceRoot = Join-Path $projectRoot 'TEST3.16'
$outputDir = Join-Path $PSScriptRoot 'bin'
$sources = @('main.cpp', 'src\library.cpp', 'inc\library.hpp', 'config.ini')
$before = @{}
foreach ($source in $sources) { $before[$source] = (Get-FileHash -LiteralPath (Join-Path $sourceRoot $source)).Hash }
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null
& $Compiler '-std=c++17' '-O2' '-I' (Join-Path $sourceRoot 'inc') '-I' (Join-Path $OpenCV 'include') (Join-Path $sourceRoot 'main.cpp') (Join-Path $sourceRoot 'src\library.cpp') '-L' (Join-Path $OpenCV 'lib') '-lopencv_world490' '-o' (Join-Path $outputDir 'Review_System.exe')
if ($LASTEXITCODE -ne 0) { throw 'Algorithm build failed' }
Copy-Item -LiteralPath (Join-Path $OpenCV 'bin\libopencv_world490.dll') -Destination $outputDir
$compilerDir = Split-Path $Compiler -Parent
foreach ($dll in @('libgcc_s_seh-1.dll', 'libstdc++-6.dll', 'libwinpthread-1.dll')) {
    Copy-Item -LiteralPath (Join-Path $compilerDir $dll) -Destination $outputDir
}
foreach ($source in $sources) {
    if ((Get-FileHash -LiteralPath (Join-Path $sourceRoot $source)).Hash -ne $before[$source]) { throw "Source changed: $source" }
}
$before | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $PSScriptRoot 'source-hashes.json')
Write-Output 'Build completed; original sources and configuration unchanged.'
