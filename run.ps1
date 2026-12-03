$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$bundled = "C:\Users\Mechrevo\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (Test-Path $bundled) {
    $python = $bundled
} else {
    $python = "python"
}
Write-Host "Using: $python"
& $python run.py
