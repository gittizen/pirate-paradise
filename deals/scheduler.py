from __future__ import annotations

import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
TASK_NAME = "PirateParadiseDeals"
OLD_TASK = "FreeGamesNotifierMorning"


def _python() -> str:
    return sys.executable


def _worker_cmd() -> str:
    worker = APP_DIR / "deals" / "worker.py"
    return f'"{_python()}" "{worker}"'


def unregister_old() -> None:
    subprocess.run(
        ["schtasks", "/Delete", "/TN", OLD_TASK, "/F"],
        check=False,
        capture_output=True,
    )


def apply_schedule(times_per_day: int, notify_hour: int = 8) -> None:
    """Register Task Scheduler triggers. 0 = disable. 1 = daily at hour. N = every 24/N hours starting at notify_hour."""
    unregister_old()
    subprocess.run(
        ["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
        check=False,
        capture_output=True,
    )
    times = max(0, min(24, int(times_per_day)))
    hour = max(0, min(23, int(notify_hour)))
    if times <= 0:
        return

    # Build a small .cmd launcher for schtasks
    cmd_path = APP_DIR / "deals" / "run_worker.cmd"
    cmd_path.write_text(
        f'@echo off\r\ncd /d "{APP_DIR}"\r\n"{_python()}" -m deals.worker >> "{APP_DIR}\\data\\deals_runner.log" 2>&1\r\n',
        encoding="utf-8",
    )

    if times == 1:
        # Daily at notify_hour
        time_str = f"{hour:02d}:00"
        subprocess.run(
            [
                "schtasks",
                "/Create",
                "/TN",
                TASK_NAME,
                "/TR",
                str(cmd_path),
                "/SC",
                "DAILY",
                "/ST",
                time_str,
                "/F",
            ],
            check=False,
            capture_output=True,
        )
        return

    # Multiple daily hours evenly spaced from notify_hour
    step = max(1, 24 // times)
    hours = []
    for i in range(times):
        hours.append((hour + i * step) % 24)
    hours = sorted(set(hours))
    # schtasks one task with multiple /ST is awkward — create one task per hour via PowerShell
    ps = f"""
$action = New-ScheduledTaskAction -Execute '{cmd_path}' -WorkingDirectory '{APP_DIR}'
$triggers = @()
"""
    for h in hours:
        ps += f"$triggers += New-ScheduledTaskTrigger -Daily -At ([datetime]::Today.AddHours({h}))\n"
    ps += f"""
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RunOnlyIfNetworkAvailable
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $triggers -Settings $settings -Principal $principal -Description 'Pirate Paradise Hry ve sleve' -Force | Out-Null
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=False,
        capture_output=True,
    )
