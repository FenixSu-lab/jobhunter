# 只清理使用 _profile_liepin 的 Chrome，仅用于启动失败后的残留清理。
$targets = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_profile_liepin*' }

if (-not $targets) {
    Write-Output "no liepin chrome running"
} else {
    $ids = $targets | Select-Object -ExpandProperty ProcessId
    Write-Output ("closing PIDs: " + ($ids -join ','))
    foreach ($id in $ids) {
        try { Stop-Process -Id $id -Force -ErrorAction Stop } catch { }
    }
}

Start-Sleep -Seconds 2
$left = Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -and $_.CommandLine -like '*_profile_liepin*' }
Write-Output ("remaining liepin chrome: " + (@($left).Count))
