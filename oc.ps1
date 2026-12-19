function oc {
  param([string]$Cmd = "short", [string]$Repo = "islamify-ai")
  $owners = @{
    "islamify-reflections" = "adnaanshah"
    "islamify-ai"          = "adnaanzshah"
    "omnicore"             = "adnaanzshah"
  }
  if ($Repo -like "*/*") {
    $fullRepo = $Repo
    $targetUser = ($Repo -split "/", 2)[0]
  } else {
    $targetUser = if ($owners.ContainsKey($Repo)) { $owners[$Repo] } else { "adnaanzshah" }
    $fullRepo = "$targetUser/$Repo"
  }

  $prevUser = (gh api user -q ".login" 2>$null).Trim()
  $switched = $false
  if ($prevUser -and ($prevUser.ToLower() -ne $targetUser.ToLower())) {
    gh auth switch --user $targetUser | Out-Null
    if ($LASTEXITCODE -eq 0) { $switched = $true }
  }

  try {
    $omniPy = "C:\SandBox\Projects\omnicore\.venv\Scripts\python.exe"
    $py = if (Test-Path $omniPy) { $omniPy } else { "python" }
    $mgr = "C:\SandBox\Projects\omnicreator-manager\manager_cli.py"
    switch ($Cmd) {
      "short" { & $py $mgr --repo $fullRepo --workflow run.yml --type short --mode custom --count 1 --force --logs }
      "video" { & $py $mgr --repo $fullRepo --workflow run.yml --type video --mode custom --count 1 --force --logs }
      "sync"  { & $py $mgr --repo $fullRepo --workflow run.yml --type short --mode custom --count 1 --force --reset --logs }
      default { gh run list --repo $fullRepo --limit 5 }
    }
  } finally {
    if ($switched -and $prevUser) {
      gh auth switch --user $prevUser | Out-Null
    }
  }
}
