$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$bundled = "C:\Users\Mechrevo\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (Test-Path $bundled) {
    $python = $bundled
} else {
    $python = "python"
}
& $python scripts\smoke.py
