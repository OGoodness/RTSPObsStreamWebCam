Get-PnpDevice | Where-Object { $_.FriendlyName -match 'OBS|Virtual|Camera|cam' } | Select-Object FriendlyName, Status, Class | Format-Table -AutoSize
