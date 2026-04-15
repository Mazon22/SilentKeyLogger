# Custom EXE Installer

This project now uses a fully custom installer built as a standalone `.exe`.

## Files

- `installer/custom_installer.py` - the installer application UI and install logic
- `installer/KeyTrackerApp.spec` - builds the app payload
- `installer/CustomInstaller.spec` - builds the final installer exe
- `build_custom_installer.ps1` - builds everything end to end

## What it does

1. Builds the main app into `dist/KeyTracker`
2. Packs that app into `build/payload.zip`
3. Bundles the payload into a custom installer exe

## Build

```powershell
.\build_custom_installer.ps1
```

Custom version label:

```powershell
.\build_custom_installer.ps1 -Version 1.0.0
```

## Output

- Main installer: `installer-dist\KeyTrackerInstaller.exe`
- Versioned copy: `installer-dist\KeyTrackerInstaller-<version>.exe`

## Install path rule

The installer always creates a `Key Tracker` subfolder inside the folder chosen by the user, unless the selected folder already ends with `Key Tracker`.
