@echo off
rem Double-click: shows every table of the GuardianX database in table windows (read-only). See read_sealed_epochs.ps1.
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0read_sealed_epochs.ps1" %*
