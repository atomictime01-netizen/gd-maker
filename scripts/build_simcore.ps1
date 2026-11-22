# Build gd-levelgen's C++ simulator core with MSVC into %LOCALAPPDATA%\gdmaker\simcore\gdsim_<sha12>.dll.
#
# Why: gd-levelgen's own build step only knows g++, which this PC doesn't have. MSVC Build Tools 2022 are
# installed (not on PATH). The resulting unsigned DLL passes all 103 of gd-levelgen's C++-core tests, including
# the step-by-step identical-to-Python check. [VERIFIED 2026-11-22, docs/research/gd-levelgen.md section 2.3]
#
# Why %LOCALAPPDATA% and not the project folder: Smart App Control lets a DLL load when the MSVC linker wrote
# it outside OneDrive, but blocks one built inside the OneDrive-synced project folder, and any *copy* of a DLL
# (WinError 4551). [VERIFIED 2026-11-22; the mechanism is an ASSUMPTION] So: build straight into a local,
# non-synced folder and never copy the DLL.
#
# The output name carries the first 12 hex digits of gdsim.cpp's SHA-1, so gdmaker.sim only ever loads a DLL
# built from the exact source in external\gd-levelgen. Build output never goes into external\.
#
# Usage (from the gd-maker folder):   powershell -ExecutionPolicy Bypass -File scripts\build_simcore.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root "external\gd-levelgen\gdgen\sim\core\gdsim.cpp"
if (-not (Test-Path $src)) { throw "Missing $src. Run: .venv\Scripts\python.exe scripts\fetch_external.py" }

$vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
if (-not (Test-Path $vswhere)) { throw "vswhere.exe not found: are the Visual Studio Build Tools installed?" }
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw "No Visual Studio installation with the C++ x64 tools was found." }
$vcvars = Join-Path $vs "VC\Auxiliary\Build\vcvars64.bat"

$sha = (Get-FileHash -Algorithm SHA1 $src).Hash.ToLower().Substring(0, 12)
$outDir = if ($env:GDMAKER_SIMCORE_DIR) { $env:GDMAKER_SIMCORE_DIR } else { Join-Path $env:LOCALAPPDATA "gdmaker\simcore" }
$buildDir = Join-Path $outDir "build_$sha"
New-Item -ItemType Directory -Force $buildDir | Out-Null
$dll = Join-Path $outDir "gdsim_$sha.dll"

# The C functions gdgen/sim/fast.py calls (VERIFIED against its ctypes bindings). MSVC only exports
# extern "C" functions listed in a .def file (or marked __declspec(dllexport)).
$def = @"
LIBRARY gdsim_$sha
EXPORTS
    gd_abi_version
    gd_obj_rec_size
    gd_state_view_size
    gd_level_new
    gd_level_set_engine
    gd_level_free
    gd_initial
    gd_step
    gd_state_free
    gd_state_view
    gd_find_path
    gd_unsupported
"@
Set-Content -Path (Join-Path $buildDir "gdsim.def") -Value $def -Encoding ascii

# /fp:precise without /fp:contract keeps floating-point maths free of fused multiply-adds, matching gd-levelgen's
# g++ flags -ffp-contract=off -fno-fast-math, so results stay identical to the Python engine.
$cmd = "call `"$vcvars`" >nul 2>nul && cd /d `"$buildDir`" && cl /nologo /O2 /std:c++17 /EHsc /fp:precise /LD `"$src`" /Fe:`"$dll`" /link /DEF:gdsim.def"
cmd /c $cmd
if ($LASTEXITCODE -ne 0) { throw "cl failed with exit code $LASTEXITCODE" }
Write-Output "Built $dll"

# Check that the DLL loads. The first load of a freshly built DLL was refused by Smart App Control and a
# retry a few seconds later succeeded [VERIFIED 2026-11-22; why is an ASSUMPTION: SAC evaluates new files
# asynchronously], so try a few times before giving up.
$py = Join-Path $root ".venv\Scripts\python.exe"
for ($i = 1; $i -le 5; $i++) {
    & $py -c "import ctypes,sys; assert ctypes.CDLL(sys.argv[1]).gd_abi_version() == 2" $dll 2>$null
    if ($LASTEXITCODE -eq 0) { Write-Output "Load check OK (attempt $i)"; exit 0 }
    Start-Sleep -Seconds 3
}
throw "The DLL was built but does not load (Smart App Control?). gdmaker.sim will fall back to the slow Python engine."
