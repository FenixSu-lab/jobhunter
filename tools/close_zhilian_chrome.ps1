# 只关闭使用 _profile_zhilian 的 Chrome 进程，不影响 BOSS 批量任务
$targets = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_profile_zhilian*' }

if (-not $targets) {
    Write-Output "no zhilian chrome running"
} else {
    $ids = $targets | Select-Object -ExpandProperty ProcessId
    Write-Output ("closing PIDs: " + ($ids -join ','))
    foreach ($id in $ids) {
        try { Stop-Process -Id $id -Force -ErrorAction Stop } catch { }
    }
}

Start-Sleep -Seconds 2
$left = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_profile_zhilian*' }
Write-Output ("remaining zhilian chrome: " + (@($left).Count))
$all = (Get-Process chrome -ErrorAction SilentlyContinue | Measure-Object).Count
Write-Output ("total chrome processes: " + $all)
