@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    echo Install the project environment first. See backend\README.md.
    goto failed
)

rem Only use an unambiguous Wi-Fi adapter. Skip virtual Ethernet and tunnels.
set "LAN_IP="
set "MULTIPLE="
for /f "delims=" %%A in ('powershell.exe -NoProfile -NonInteractive -Command "foreach ($nic in [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) { if ($nic.OperationalStatus -eq 'Up' -and $nic.NetworkInterfaceType -eq 'Wireless80211') { foreach ($item in $nic.GetIPProperties().UnicastAddresses) { $ip=$item.Address.ToString(); if ($item.Address.AddressFamily -eq 'InterNetwork' -and $ip -match '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)') { $ip } } } }"') do (
    if defined LAN_IP set "MULTIPLE=1"
    set "LAN_IP=%%A"
)
if not defined LAN_IP goto noWifi
if defined MULTIPLE goto noWifi

echo Wi-Fi: %LAN_IP%    Database: campus_market_demo    HTTP: trusted networks only
if /i "%~1"=="--check" (
    echo Preview only. No server started. No database changes.
    echo http://%LAN_IP%:5000/?api_mode=live
    exit /b 0
)
if not "%~1"=="" (
    echo Usage: Start-LAN.cmd [--check]
    goto failed
)
".venv\Scripts\python.exe" -m backend --demo --enrich --lan "%LAN_IP%"
if errorlevel 1 goto failed
exit /b 0

:noWifi
echo Could not select a single private Wi-Fi IPv4 address.
echo Connect to a trusted Wi-Fi network or use --lan manually. See backend\README.md.
:failed
if /i not "%~1"=="--check" pause
exit /b 1
