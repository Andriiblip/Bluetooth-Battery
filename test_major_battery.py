import subprocess

command = r"""
$device = Get-PnpDevice -Class System -PresentOnly |
    Where-Object { $_.FriendlyName -like '*MAJOR IV Hands-Free AG' }

if ($device) {
    Get-PnpDeviceProperty `
        -InstanceId $device.InstanceId `
        -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2' |
        Select-Object -ExpandProperty Data
}
"""

result = subprocess.run(
    ["powershell", "-NoProfile", "-Command", command],
    capture_output=True,
    text=True
)

print("BATTERY:", result.stdout.strip())
print("ERROR:", result.stderr.strip())