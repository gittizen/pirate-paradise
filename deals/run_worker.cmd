@echo off
cd /d "C:\Users\filip\Pirate Paradise"
"C:\Users\filip\Pirate Paradise\.venv\Scripts\pythonw.exe" -m deals.worker >> "C:\Users\filip\Pirate Paradise\data\deals_runner.log" 2>&1
