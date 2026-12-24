<#
Step 5c in one go: an email when anything in wordbot breaks.

Run it from the repo root once step 5b is merged, with wordbot-phase-5c.zip in your
Downloads folder:

    .\scripts\setup_5c.ps1

What it does, in order, stopping at the first thing that fails:
  1. Checks the tools and sign-ins, makes the error-alarm branch and unzips the 5c code.
  2. Adds ALERT_EMAIL to .env if it isn't there (it asks for the address).
  3. Runs ruff and pytest, as CI will.
  4. Gives GitHub ALERT_EMAIL, commits, pushes and opens the pull request.
  5. Waits for CI, asks you before merging, merges, and watches the deploy.
  6. Waits for you to confirm AWS's subscription email, then sends a test alert.

It's safe to run again after fixing a problem.
#>

$ErrorActionPreference = "Continue"  # native commands are checked one by one below
$Branch = "error-alarm"
$Zip = Join-Path $HOME "Downloads\wordbot-phase-5c.zip"
$AlarmName = "wordbot-errors"
$Files = @(
    ".github/workflows/deploy.yml",
    "infra/app.py",
    "infra/wordbot_stack.py",
    "src/wordbot/envcheck.py",
    "tests/infra/test_stack.py",
    "tests/test_envcheck.py",
    "scripts/setup_5c.ps1"
)
$PrTitle = "Email alert on Lambda errors"
$PrBody = @"
## Summary
One CloudWatch alarm emails me through SNS when any Lambda fails or logs an
error line, so a broken parse or collector run doesn't go unnoticed. It emails
again when the alarm clears.

## Changes
- ``infra/wordbot_stack.py``: SNS topic and email subscription, error-line metric
  filters, and the wordbot-errors alarm
- ``infra/app.py``, ``src/wordbot/envcheck.py``, ``deploy.yml``: ALERT_EMAIL
- ``scripts/setup_5c.ps1``: runs every step 5c command

## Tests
All passing. Deployed by the pipeline; the test alarm email arrived.
"@

function Step([string]$Text) { Write-Host ""; Write-Host "== $Text" -ForegroundColor Cyan }
function Ok([string]$Text) { Write-Host "   OK: $Text" -ForegroundColor Green }
function Fail([string]$Text) {
    Write-Host ""
    Write-Host "STOPPED: $Text" -ForegroundColor Red
    exit 1
}
function Check([string]$What) {
    if ($LASTEXITCODE -ne 0) { Fail "$What failed (exit code $LASTEXITCODE). The output above says why." }
}
function WaitForChecks([string]$Pr) {
    # gh pr checks --watch stops with an error if no check has started yet, so wait for one
    for ($i = 0; $i -lt 24; $i++) {
        Start-Sleep -Seconds 5
        $count = gh pr view $Pr --json statusCheckRollup -q '.statusCheckRollup | length'
        if ($LASTEXITCODE -eq 0 -and [int]$count -gt 0) { return }
    }
    Fail "No CI check started on pull request #$Pr after 2 minutes. Open it on GitHub."
}
function EnvValue([string]$Name) {
    $line = Get-Content .env | Where-Object { $_ -like "$Name=*" } | Select-Object -First 1
    if (-not $line) { return "" }
    return ($line -replace "^$Name=", "").Trim().Trim('"').Trim("'")
}

# --- 1. Checks, branch, code -----------------------------------------------------------
Step "Checking tools and sign-ins"
if (-not (Test-Path "infra\app.py")) { Fail "Run this from the repo root (the folder with infra\ and src\)." }
foreach ($tool in "git", "gh", "aws", "python") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Fail "$tool isn't installed or isn't on PATH." }
}
python -c "import wordbot" 2>$null
if ($LASTEXITCODE -ne 0) { Fail "The virtual environment isn't active: .venv\Scripts\Activate.ps1" }
if (-not $env:AWS_PROFILE) { $env:AWS_PROFILE = "wordBot" }
aws sts get-caller-identity --query Account --output text *> $null
if ($LASTEXITCODE -ne 0) { Fail "AWS isn't signed in: aws sso login --profile wordBot" }
gh auth status *> $null
if ($LASTEXITCODE -ne 0) { Fail "GitHub isn't signed in: gh auth login" }
Ok "git, gh, aws and the venv are ready"

Step "Making the $Branch branch and adding the 5c code"
$current = git branch --show-current
if ($current -ne $Branch) {
    if (git status --porcelain --untracked-files=no) { Fail "You have uncommitted changes on '$current'. Commit or stash them first." }
    git switch main
    Check "git switch main"
    git pull
    Check "git pull"
    if (-not (Test-Path "infra\github_stack.py")) { Fail "main doesn't have step 5b yet. Merge it first (scripts\setup_5b.ps1)." }
    git switch $Branch 2>$null
    if ($LASTEXITCODE -ne 0) {
        git switch -c $Branch
        Check "git switch -c $Branch"
    }
}
if (-not (Select-String -Path "infra\wordbot_stack.py" -Pattern "ErrorAlarm" -Quiet)) {
    if (-not (Test-Path $Zip)) { Fail "$Zip isn't there. Download wordbot-phase-5c.zip from chat into Downloads." }
    Expand-Archive -Force $Zip .
    Ok "unzipped wordbot-phase-5c.zip"
}
git status --short
if (git status --porcelain | Select-String "^ ?D ") { Fail "git status shows deleted files. Restore them (git restore .) and unzip again." }
Ok "on $Branch, with the 5c code"

# --- 2. ALERT_EMAIL --------------------------------------------------------------------
Step "Checking ALERT_EMAIL in .env"
$email = EnvValue "ALERT_EMAIL"
if (-not $email) {
    $email = (Read-Host "Email address for wordbot's error alerts").Trim()
    $raw = Get-Content .env -Raw
    if ($raw -and -not $raw.EndsWith("`n")) { Add-Content -Path .env -Value "" }
    Add-Content -Path .env -Value "ALERT_EMAIL=$email"
}
python -c "from wordbot.envcheck import load_dotenv, require; load_dotenv('.env'); require('ALERT_EMAIL')"
Check "Checking ALERT_EMAIL (fix the ALERT_EMAIL line in .env)"
Ok "alerts will go to $email"

# --- 3. Tests --------------------------------------------------------------------------
Step "Running ruff and pytest, as CI will"
ruff check .
Check "ruff check"
ruff format --check .
Check "ruff format --check (run: ruff format . and then this script again)"
pytest -q
Check "pytest"
Ok "lint, formatting and tests pass"

# --- 4. GitHub variable, commit, push, pull request ------------------------------------
Step "Giving GitHub ALERT_EMAIL, committing and opening the pull request"
gh variable set ALERT_EMAIL --body $email
Check "Setting ALERT_EMAIL"
git add -- $Files
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -m "Email an alert when any Lambda fails or logs an error"
    Check "git commit"
} else {
    Ok "nothing new to commit"
}
git push -u origin $Branch
Check "git push"

$prNumber = gh pr view $Branch --json number -q .number 2>$null
if ($LASTEXITCODE -ne 0 -or -not $prNumber) {
    $bodyFile = New-TemporaryFile
    Set-Content -Path $bodyFile -Value $PrBody -Encoding UTF8
    gh pr create --base main --head $Branch --title $PrTitle --body-file $bodyFile
    $createExit = $LASTEXITCODE
    Remove-Item $bodyFile
    if ($createExit -ne 0) { Fail "gh pr create failed (exit code $createExit)." }
    $prNumber = gh pr view $Branch --json number -q .number
}
Ok "pull request #$prNumber"

# --- 5. CI, merge, deploy --------------------------------------------------------------
Step "Waiting for CI on the pull request"
WaitForChecks $prNumber
gh pr checks $prNumber --watch --interval 10
Check "CI on the pull request (open it on GitHub to see which step failed)"
Ok "CI passed"

$answer = Read-Host "Merge pull request #$prNumber into main now? This deploys the alarm (y/n)"
if ($answer -notmatch "^[Yy]") {
    Write-Host "Not merged. When you're ready: gh pr merge $prNumber --merge --delete-branch, then run this script again."
    exit 0
}
gh pr merge $prNumber --merge --delete-branch
Check "Merging the pull request"
$sha = gh pr view $prNumber --json mergeCommit -q .mergeCommit.oid
Check "Reading the merge commit"

Step "Watching the deploy workflow"
$run = $null
for ($i = 0; $i -lt 24 -and -not $run; $i++) {
    Start-Sleep -Seconds 5
    $runs = gh run list --workflow deploy.yml --limit 10 --json databaseId,headSha | ConvertFrom-Json
    $run = $runs | Where-Object { $_.headSha -eq $sha } | Select-Object -First 1
}
if (-not $run) { Fail "No deploy run started for the merge. Open the repo's Actions tab on GitHub." }
gh run watch $run.databaseId --exit-status
Check "The deploy workflow (gh run view $($run.databaseId) --log-failed shows why)"
Ok "deployed"

# --- 6. Confirm the email, test the alarm ----------------------------------------------
Step "Confirming the alert email"
Write-Host "   AWS has emailed $email : 'AWS Notification - Subscription Confirmation'."
Write-Host "   Open it and click 'Confirm subscription' (check spam if it isn't there)."
$confirmed = $false
for ($i = 0; $i -lt 10 -and -not $confirmed; $i++) {
    $null = Read-Host "   Press Enter once you've clicked it"
    $subs = aws sns list-subscriptions --output json | ConvertFrom-Json
    $mine = $subs.Subscriptions | Where-Object { $_.Endpoint -eq $email -and $_.TopicArn -like "*Alerts*" }
    $confirmed = [bool]($mine | Where-Object { $_.SubscriptionArn -like "arn:*" })
    if (-not $confirmed) { Write-Host "   Not confirmed yet. AWS can take a minute to notice; try again." -ForegroundColor Yellow }
}
if (-not $confirmed) { Fail "The subscription still isn't confirmed. Click the link in the email, then run this script again." }
Ok "subscription confirmed"

Step "Sending a test alert"
aws cloudwatch set-alarm-state --alarm-name $AlarmName --state-value ALARM --state-reason "Testing the alert email"
Check "Setting the alarm to ALARM"
Ok "an 'ALARM: wordbot-errors' email should arrive within a minute"
Write-Host "   The alarm goes back to OK at its next check, and you'll get an 'OK' email too."

git switch main *> $null
git pull --quiet
Write-Host ""
Write-Host "Step 5c is done once the ALARM email arrives." -ForegroundColor Green
