<#
Step 5b in one go: GitHub deploys wordbot from main, signed in to AWS through OIDC.

Run it from the repo root, on the deploy-pipeline branch, after unzipping the 5b zip:

    .\scripts\setup_5b.ps1

What it does, in order, stopping at the first thing that fails:
  1. Checks the tools, your sign-ins, the branch and the 5b files.
  2. Runs ruff and pytest, as CI will.
  3. Deploys the WordbotGithub stack (cdk asks you to approve the new IAM role: type y).
  4. Gives GitHub the four settings the deploy needs, as repository variables.
  5. Commits the 5b files, pushes, and opens the pull request.
  6. Waits for CI, asks you before merging, merges, and watches the first deploy.

It's safe to run again after fixing a problem: steps already done are skipped or redone
harmlessly. No secret is printed or sent to GitHub; the bot token stays in SSM.
#>

$ErrorActionPreference = "Continue"  # native commands are checked one by one below
$Branch = "deploy-pipeline"
$Files = @(
    ".github/workflows/deploy.yml",
    "infra/github_stack.py",
    "infra/app.py",
    "tests/infra/test_github_stack.py",
    "scripts/setup_5b.ps1"
)
$PrTitle = "Deploy from main through GitHub OIDC"
$PrBody = @"
## Summary
Merging to main now deploys the Wordbot stack. GitHub signs in to AWS through
OIDC with a role that trusts only this repo's main branch and can only assume
CDK's bootstrap roles, so no AWS keys are stored anywhere.

## Changes
- ``infra/github_stack.py``: WordbotGithub stack (OIDC provider and deploy role)
- ``infra/app.py``: adds WordbotGithub only when github_repo is given
- ``.github/workflows/deploy.yml``: test, then cdk deploy on push to main
- ``scripts/setup_5b.ps1``: runs every step 5b command

## Tests
All passing, including the role's trust and permissions. WordbotGithub deployed
from my laptop once; the deploy workflow ran after merging.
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

# --- 1. Checks -------------------------------------------------------------------------
Step "Checking tools, sign-ins, branch and files"

if (-not (Test-Path "infra\app.py")) { Fail "Run this from the repo root (the folder with infra\ and src\)." }
foreach ($tool in "git", "gh", "aws", "cdk", "python") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        if ($tool -eq "gh") { Fail "The GitHub CLI isn't installed: winget install --id GitHub.cli, then open a new PowerShell window." }
        Fail "$tool isn't installed or isn't on PATH."
    }
}
python -c "import wordbot" 2>$null
if ($LASTEXITCODE -ne 0) { Fail "The virtual environment isn't active: .venv\Scripts\Activate.ps1" }
foreach ($file in $Files + ".github/workflows/ci.yml") {
    if (-not (Test-Path $file)) { Fail "$file is missing. Merge step 5a, then unzip wordbot-phase-5b.zip with Expand-Archive -Force." }
}
$current = git branch --show-current
if ($current -ne $Branch) { Fail "You're on '$current'. Run: git switch $Branch" }
Ok "on $Branch, with the 5b files"

if (-not $env:AWS_PROFILE) { $env:AWS_PROFILE = "wordBot" }
$account = aws sts get-caller-identity --query Account --output text
if ($LASTEXITCODE -ne 0 -or -not $account) { Fail "AWS isn't signed in: aws sso login --profile wordBot" }
Ok "AWS account $account, profile $env:AWS_PROFILE"

gh auth status *> $null
if ($LASTEXITCODE -ne 0) { Fail "GitHub isn't signed in: gh auth login" }
$repo = gh repo view --json nameWithOwner -q .nameWithOwner
Check "Finding the GitHub repo"
Ok "GitHub repo $repo"

$publicKey = EnvValue "DISCORD_PUBLIC_KEY"
$wordleAppId = EnvValue "WORDLE_APP_ID"
if (-not $publicKey -or -not $wordleAppId) { Fail ".env needs DISCORD_PUBLIC_KEY and WORDLE_APP_ID." }
Ok ".env has DISCORD_PUBLIC_KEY and WORDLE_APP_ID"

# --- 2. Tests --------------------------------------------------------------------------
Step "Running ruff and pytest, as CI will"
ruff check .
Check "ruff check"
ruff format --check .
Check "ruff format --check (run: ruff format . and then this script again)"
pytest -q
Check "pytest"
Ok "lint, formatting and tests pass"

# --- 3. The GitHub role ----------------------------------------------------------------
Step "Deploying the WordbotGithub stack (type y when cdk asks about IAM changes)"
$existing = aws iam list-open-id-connect-providers --query "OpenIDConnectProviderList[?ends_with(Arn, '/token.actions.githubusercontent.com')].Arn" --output text
Check "Looking for an existing GitHub OIDC provider"
if ($existing -and $existing -ne "None") { Ok "reusing the account's GitHub OIDC provider" } else { $existing = "" }

if (Test-Path "infra\cdk.out") {
    Remove-Item -Recurse -Force "infra\cdk.out" -ErrorAction SilentlyContinue
    if (Test-Path "infra\cdk.out") { Fail "infra\cdk.out is in use. Close VS Code (and pause OneDrive if it syncs Documents), then run this again." }
}
Push-Location infra
try {
    if ($existing) {
        cdk deploy WordbotGithub --exclusively -c github_repo=$repo -c oidc_provider_arn=$existing
    } else {
        cdk deploy WordbotGithub --exclusively -c github_repo=$repo
    }
    $deployExit = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($deployExit -ne 0) { Fail "cdk deploy WordbotGithub failed (exit code $deployExit). The output above says why." }

$roleArn = aws cloudformation describe-stacks --stack-name WordbotGithub --query "Stacks[0].Outputs[?OutputKey=='DeployRoleArn'].OutputValue" --output text
Check "Reading the deploy role's ARN"
if (-not $roleArn -or $roleArn -eq "None") { Fail "WordbotGithub has no DeployRoleArn output." }
Ok "deploy role $roleArn"

# --- 4. GitHub's settings --------------------------------------------------------------
Step "Setting the repository variables the deploy needs"
gh variable set AWS_DEPLOY_ROLE_ARN --body $roleArn
Check "Setting AWS_DEPLOY_ROLE_ARN"
gh variable set DISCORD_PUBLIC_KEY --body $publicKey
Check "Setting DISCORD_PUBLIC_KEY"
gh variable set WORDLE_APP_ID --body $wordleAppId
Check "Setting WORDLE_APP_ID"
gh variable list
Ok "variables set"

# --- 5. Commit, push, pull request -----------------------------------------------------
Step "Committing, pushing and opening the pull request"
git add -- $Files
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -m "Deploy main to AWS through GitHub OIDC"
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

# --- 6. CI, merge, first deploy --------------------------------------------------------
Step "Waiting for CI on the pull request"
WaitForChecks $prNumber
gh pr checks $prNumber --watch --interval 10
Check "CI on the pull request (open it on GitHub to see which step failed)"
Ok "CI passed"

$answer = Read-Host "Merge pull request #$prNumber into main now? This starts the first automatic deploy (y/n)"
if ($answer -notmatch "^[Yy]") {
    Write-Host "Not merged. When you're ready: gh pr merge $prNumber --merge --delete-branch, then run this script again to watch the deploy."
    exit 0
}
gh pr merge $prNumber --merge --delete-branch
Check "Merging the pull request"
$sha = gh pr view $prNumber --json mergeCommit -q .mergeCommit.oid
Check "Reading the merge commit"
Ok "merged as $sha"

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

$updated = aws cloudformation describe-stacks --stack-name Wordbot --query "Stacks[0].LastUpdatedTime" --output text
Ok "Wordbot stack last updated $updated (UTC)"

git switch main *> $null
git pull --quiet
Write-Host ""
Write-Host "Step 5b is done. Run /wordbot ping in your test server to check wordbot still answers." -ForegroundColor Green
