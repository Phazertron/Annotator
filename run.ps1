param (
    [string]$Action = "start" # Default action is to start the program
)

$VenvPath = ".\venv"

if ($Action -eq "setup") {
    Write-Host "--- SETUP MODE ---" -ForegroundColor Cyan
    if (-not (Test-Path -Path $VenvPath)) {
        Write-Host "Creating Virtual Environment..."
        python -m venv venv
    }
    Write-Host "Installing requirements..."
    & "$VenvPath\Scripts\pip.exe" install -r requirements.txt
    Write-Host "Setup Complete!" -ForegroundColor Green
}
elseif ($Action -eq "start") {
    Write-Host "--- STARTING ANNOTATOR ---" -ForegroundColor Green
    if (-not (Test-Path -Path $VenvPath)) {
        Write-Host "Error: venv not found. Run '.\run.ps1 setup' first." -ForegroundColor Red
        return
    }
    # Collect all schema JSON files from schemas/ folder
    [string[]]$schemas = @(Get-ChildItem -Path ".\schemas" -Filter "*.json" | ForEach-Object { $_.FullName })
    if ($schemas.Count -eq 0) {
        Write-Host "Error: No schema files found in schemas/ folder." -ForegroundColor Red
        return
    }
    Write-Host "Loading schemas: $($schemas -join ', ')" -ForegroundColor Cyan
    & "$VenvPath\Scripts\python.exe" main.py --schema @schemas
}
else {
    Write-Host "Unknown command. Use 'setup' or 'start'." -ForegroundColor Yellow
}
