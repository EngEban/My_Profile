param(
    [ValidateSet("sqlite", "docker")]
    [string]$Mode = "sqlite",
    [string]$BackupRoot = ".\backups"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Destination = Join-Path $ProjectRoot $BackupRoot
New-Item -ItemType Directory -Force -Path $Destination | Out-Null

if ($Mode -eq "sqlite") {
    $Database = Join-Path $ProjectRoot "backend\portfolio.db"
    if (Test-Path $Database) {
        $BackupDatabase = Join-Path $Destination "portfolio-$Timestamp.sqlite3"
        $PythonCode = "import sqlite3; src=sqlite3.connect(r'$Database'); dst=sqlite3.connect(r'$BackupDatabase'); src.backup(dst); dst.close(); src.close()"
        python -c $PythonCode
        if ($LASTEXITCODE -ne 0) { throw "SQLite backup failed." }
        Write-Host "Database backup: $BackupDatabase" -ForegroundColor Green
    } else {
        Write-Warning "No local SQLite database found at backend\portfolio.db."
    }

    $Uploads = Join-Path $ProjectRoot "backend\uploads"
    if (Test-Path $Uploads) {
        $Archive = Join-Path $Destination "uploads-$Timestamp.zip"
        Compress-Archive -Path (Join-Path $Uploads "*") -DestinationPath $Archive -Force
        Write-Host "Uploads backup: $Archive" -ForegroundColor Green
    } else {
        Write-Warning "No local uploads folder found at backend\uploads."
    }
} else {
    $DbTemp = "/tmp/portfolio-$Timestamp.dump"
    $UploadsTemp = "/tmp/uploads-$Timestamp.tar.gz"
    docker compose exec -T db pg_dump -U portfolio -d portfolio -Fc -f $DbTemp
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL backup failed. Is Docker Compose running?" }
    docker compose cp "db:$DbTemp" (Join-Path $Destination "portfolio-$Timestamp.dump")
    if ($LASTEXITCODE -ne 0) { throw "Could not copy PostgreSQL backup from the container." }

    docker compose exec -T backend tar -czf $UploadsTemp -C /app uploads
    if ($LASTEXITCODE -ne 0) { throw "Uploads backup failed." }
    docker compose cp "backend:$UploadsTemp" (Join-Path $Destination "uploads-$Timestamp.tar.gz")
    if ($LASTEXITCODE -ne 0) { throw "Could not copy uploads backup from the container." }

    docker compose exec -T db rm -f $DbTemp
    docker compose exec -T backend rm -f $UploadsTemp
    Write-Host "Docker database and uploads backups saved in $Destination" -ForegroundColor Green
}
