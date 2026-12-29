param(
    [ValidateSet("sqlite", "docker")]
    [string]$Mode = "sqlite",
    [string]$BackupRoot = ".\backups",
    [ValidateRange(0, 3650)]
    [int]$RetentionDays = 30
)

# Windows counterpart of scripts/backup.sh with the same safety properties:
# - Fails (throws) if the database or uploads source is missing, or if an
#   artifact ends up missing/empty. It never reports success for a partial
#   or empty backup.
# - Writes a .sha256 checksum sidecar next to every artifact.
# - Retention pruning only deletes portfolio-*/uploads-* files (including
#   sidecars) inside the backup folder, never unrelated files.
# Differences from backup.sh: no BACKUP_PASSPHRASE encryption/.hmac sidecar
# here, and sqlite-mode uploads are a .zip of the uploads contents (not the
# uploads/*.tar.gz that scripts/restore.sh expects). Use backup.sh for
# encrypted backups that restore.sh can consume directly.

$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$Timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$Destination = Join-Path $ProjectRoot $BackupRoot
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$Artifacts = @()

function Assert-NonEmptyArtifact([string]$Path) {
    if (-not (Test-Path $Path) -or (Get-Item $Path).Length -eq 0) {
        if (Test-Path $Path) { Remove-Item $Path -Force }
        throw "Backup artifact missing or empty: $Path"
    }
}

if ($Mode -eq "sqlite") {
    $Database = Join-Path $ProjectRoot "backend\portfolio.db"
    if (-not (Test-Path $Database)) {
        throw "No local SQLite database found at backend\portfolio.db (nothing was backed up)."
    }
    $Uploads = Join-Path $ProjectRoot "backend\uploads"
    if (-not (Test-Path $Uploads)) {
        throw "No local uploads folder found at backend\uploads (nothing was backed up)."
    }

    $BackupDatabase = Join-Path $Destination "portfolio-$Timestamp.sqlite3"
    $PythonCode = "import sqlite3; src=sqlite3.connect(r'$Database'); dst=sqlite3.connect(r'$BackupDatabase'); src.backup(dst); dst.close(); src.close()"
    python -c $PythonCode
    if ($LASTEXITCODE -ne 0) { throw "SQLite backup failed." }
    Assert-NonEmptyArtifact $BackupDatabase
    $Artifacts += $BackupDatabase
    Write-Host "Database backup: $BackupDatabase" -ForegroundColor Green

    $Archive = Join-Path $Destination "uploads-$Timestamp.zip"
    Compress-Archive -Path (Join-Path $Uploads "*") -DestinationPath $Archive -Force
    Assert-NonEmptyArtifact $Archive
    $Artifacts += $Archive
    Write-Host "Uploads backup: $Archive" -ForegroundColor Green
} else {
    $DbTemp = "/tmp/portfolio-$Timestamp.dump"
    $UploadsTemp = "/tmp/uploads-$Timestamp.tar.gz"
    $DbArtifact = Join-Path $Destination "portfolio-$Timestamp.dump"
    $UploadsArtifact = Join-Path $Destination "uploads-$Timestamp.tar.gz"

    docker compose exec -T db pg_dump -U portfolio -d portfolio -Fc -f $DbTemp
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL backup failed. Is Docker Compose running?" }
    docker compose cp "db:$DbTemp" $DbArtifact
    if ($LASTEXITCODE -ne 0) { throw "Could not copy PostgreSQL backup from the container." }
    Assert-NonEmptyArtifact $DbArtifact
    $Artifacts += $DbArtifact

    docker compose exec -T backend tar -czf $UploadsTemp -C /app uploads
    if ($LASTEXITCODE -ne 0) { throw "Uploads backup failed." }
    docker compose cp "backend:$UploadsTemp" $UploadsArtifact
    if ($LASTEXITCODE -ne 0) { throw "Could not copy uploads backup from the container." }
    Assert-NonEmptyArtifact $UploadsArtifact
    $Artifacts += $UploadsArtifact

    docker compose exec -T db rm -f $DbTemp
    docker compose exec -T backend rm -f $UploadsTemp
    Write-Host "Docker database and uploads backups saved in $Destination" -ForegroundColor Green
}

if ($Artifacts.Count -eq 0) {
    throw "No backup artifacts were created."
}
foreach ($Artifact in $Artifacts) {
    $Hash = (Get-FileHash -Algorithm SHA256 $Artifact).Hash.ToLowerInvariant()
    $ChecksumLine = "$Hash  $(Split-Path $Artifact -Leaf)"
    Set-Content -Path "$Artifact.sha256" -Value $ChecksumLine -Encoding ascii
    Write-Host "Checksum: $Artifact.sha256"
}

# Retention: only this tool's own artifacts and sidecars, only in $Destination.
$Cutoff = (Get-Date).AddDays(-$RetentionDays)
Get-ChildItem -Path $Destination -File |
    Where-Object {
        ($_.Name -like "portfolio-*" -or $_.Name -like "uploads-*") -and
        $_.LastWriteTime -lt $Cutoff
    } |
    Remove-Item -Force

Write-Host "Backup complete in $Destination (retention ${RetentionDays}d). Copy it off-device."
