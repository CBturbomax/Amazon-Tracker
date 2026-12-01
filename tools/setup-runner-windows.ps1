# 회사 PC(윈도우)를 아마존 수집용 GitHub 러너로 등록한다. 관리자 PowerShell에서 한 번 실행.
# 토큰은 실행할 때 붙여넣는다(1시간 유효). 스크립트·저장소에는 저장하지 않는다.
$ErrorActionPreference = 'Stop'
$token = Read-Host 'GitHub 화면의 토큰을 붙여넣고 Enter'
$repo  = 'https://github.com/cbturbomax/Amazon-Tracker'
$dir   = 'C:\actions-runner'

# 1) Git(워크플로가 쓰는 bash 포함)
if (-not (Test-Path 'C:\Program Files\Git\bin\bash.exe')) {
  Write-Host 'Git 설치 중...'
  winget install --id Git.Git -e --silent --accept-package-agreements --accept-source-agreements
}
$machinePath = [Environment]::GetEnvironmentVariable('Path', 'Machine')
if ($machinePath -notlike '*Git\bin*') {
  [Environment]::SetEnvironmentVariable('Path', $machinePath + ';C:\Program Files\Git\bin', 'Machine')
}

# 2) GitHub 러너 내려받기
New-Item -ItemType Directory -Force $dir | Out-Null
Set-Location $dir
if (-not (Test-Path '.\config.cmd')) {
  Write-Host '러너 내려받는 중...'
  $rel = Invoke-RestMethod 'https://api.github.com/repos/actions/runner/releases/latest'
  $zip = $rel.assets | Where-Object { $_.name -like 'actions-runner-win-x64-*.zip' } | Select-Object -First 1
  Invoke-WebRequest $zip.browser_download_url -OutFile runner.zip
  Expand-Archive runner.zip -DestinationPath . -Force
  Remove-Item runner.zip
}

# 3) 등록 + 윈도우 서비스로 실행(PC 켜면 자동 시작)
.\config.cmd --unattended --url $repo --token $token --name amazon-pc --labels amazon-pc --runasservice --replace
Write-Host ''
Write-Host '완료. Claude에게 "러너 설치했어"라고 알려 주세요.'
