param(
    [string]$DownloadsRoot = (Join-Path (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent) 'SCED-downloads')
)
$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path -LiteralPath $DownloadsRoot).Path
$gitRoot = (& git -C $repoRoot rev-parse --show-toplevel)
if ($LASTEXITCODE -ne 0 -or [IO.Path]::GetFullPath($gitRoot) -ne $repoRoot) {
    throw 'DownloadsRoot must be the root of the SCED-downloads checkout.'
}
$relative = 'decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/AGENTS.md'
$target = Join-Path $repoRoot $relative
$canonical = Join-Path $PSScriptRoot 'instructions/russian-fan-campaigns.AGENTS.md'
$gitDirectory = (& git -C $repoRoot rev-parse --absolute-git-dir)
$statePath = Join-Path $gitDirectory 'sced-translation-setup.json'
$canonicalHash = (Get-FileHash -LiteralPath $canonical -Algorithm SHA256).Hash
$state = if (Test-Path -LiteralPath $statePath) { Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json } else { $null }
$tracked = (& git -C $repoRoot ls-files -- $relative)
if ($tracked) { throw 'AGENTS.md is tracked in the content repository. Resolve its tracking before installing.' }
if (Test-Path -LiteralPath $target) {
    $currentHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
    if ($currentHash -ne $canonicalHash -and (!$state -or $currentHash -ne $state.installedHash)) {
        & git diff --no-index -- $canonical $target
        throw 'Local AGENTS.md has edits. Merge them into the canonical file first; nothing was overwritten.'
    }
}
$excludePath = (& git -C $repoRoot rev-parse --path-format=absolute --git-path info/exclude)
$entries = @(
    ('/' + $relative),
    '/decomposed/language-pack/Russian - Fan Campaigns/Translation Scripts/',
    '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/AliceinWonderland_match/',
    '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/HeartofDarkness_match/',
    '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/alice/',
    '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/hod/',
    '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/!прониг/'
)
foreach ($name in @('match_images_alice.py','apply_matches_alice.py','match_images_hod.py','apply_matches_hod.py')) {
    $entries += '/decomposed/language-pack/Russian - Fan Campaigns/Russian-FanCampaigns.RussianFC/' + $name
}
$utf8 = [Text.UTF8Encoding]::new($false)
$existing = if (Test-Path -LiteralPath $excludePath) { [IO.File]::ReadAllText($excludePath) } else { '' }
$existingLines = $existing -split '?
'
$missing = @($entries | Where-Object { $_ -notin $existingLines })
if ($missing.Count) {
    [IO.Directory]::CreateDirectory((Split-Path $excludePath -Parent)) | Out-Null
    [IO.File]::WriteAllText($excludePath, $existing.TrimEnd() + "`n" + ($missing -join "`n") + "`n", $utf8)
}
[IO.Directory]::CreateDirectory((Split-Path $target -Parent)) | Out-Null
Copy-Item -LiteralPath $canonical -Destination $target -Force
[IO.File]::WriteAllText($statePath, (@{ installedHash = $canonicalHash } | ConvertTo-Json) + "`n", $utf8)
Write-Output "Installed local instructions: $target"
Write-Output "Updated checkout-local exclusions: $excludePath"
