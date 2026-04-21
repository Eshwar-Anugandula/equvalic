# Rebuild Docker image without cache to fix Debian Buster EOL issue
# PowerShell script for Windows

# Get the script directory (where Dockerfile is located)
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# Change to the script directory
Push-Location $ScriptDir

Write-Host "Rebuilding tree-sitter-cobol-parser Docker image without cache..." -ForegroundColor Cyan
Write-Host "Working directory: $ScriptDir" -ForegroundColor Gray
Write-Host "This will fix the Debian Buster repository 404 errors" -ForegroundColor Yellow
Write-Host ""

# Verify Dockerfile exists
if (-not (Test-Path "Dockerfile")) {
    Write-Host "ERROR: Dockerfile not found in $ScriptDir" -ForegroundColor Red
    Pop-Location
    exit 1
}

Write-Host "Found Dockerfile, starting build..." -ForegroundColor Green
Write-Host ""

docker build --no-cache -t tree-sitter-cobol-parser .

$BuildExitCode = $LASTEXITCODE

# Restore original directory
Pop-Location

if ($BuildExitCode -eq 0) {
    Write-Host ""
    Write-Host "✓ Docker image built successfully!" -ForegroundColor Green
    Write-Host ""
    Write-Host "Verify with:" -ForegroundColor Cyan
    Write-Host "  docker images tree-sitter-cobol-parser"
    Write-Host ""
    Write-Host "Test with:" -ForegroundColor Cyan
    Write-Host "  docker run --rm tree-sitter-cobol-parser --help"
} else {
    Write-Host ""
    Write-Host "✗ Docker build failed. Check the error messages above." -ForegroundColor Red
    exit 1
}

