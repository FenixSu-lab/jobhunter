# 只关闭使用 _userdata（BOSS）的 Chrome 进程，不影响智联任务
# 用法：powershell -ExecutionPolicy Bypass -File tools\close_boss_chrome.ps1
$targets = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_userdata*' }

if (-not $targets) {
    Write-Output "no boss chrome running"
} else {
    $ids = $targets | Select-Object -ExpandProperty ProcessId
    Write-Output ("closing PIDs: " + ($ids -join ','))
    foreach ($id in $ids) {
        try { Stop-Process -Id $id -Force -ErrorAction Stop } catch { }
    }
}

Start-Sleep -Seconds 2
$left = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_userdata*' }
Write-Output ("remaining boss chrome: " + (@($left).Count))
$all = (Get-Process chrome -ErrorAction SilentlyContinue | Measure-Object).Count
Write-Output ("total chrome processes: " + $all)
