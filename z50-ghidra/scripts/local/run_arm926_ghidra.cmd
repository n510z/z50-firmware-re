rem Sample run (2026-11-09, run v8 = current tree): language ARM v7
rem (v5t cannot decode the Thumb-2 BCM43455 payload). Inputs in the work dir: arm926.bin, arm.txt,
rem thumb.txt, varargs.tsv from prep_arm926.py in this folder (thumb.txt includes
rem symbols/arm926-extra-entries.txt - IPCU table handlers).
rem Before running set: Z50_GHIDRA_DIR (folder with support\analyzeHeadless.bat), Z50_JDK_DIR,
rem Z50_ARM926_WORK (inputs and outputs; default %USERPROFILE%\z50-ghidra\arm926v8).
@echo off
if "%Z50_GHIDRA_DIR%"=="" echo set Z50_GHIDRA_DIR to the Ghidra folder & exit /b 2
if "%Z50_JDK_DIR%"=="" echo set Z50_JDK_DIR to the JDK folder & exit /b 2
set JAVA_HOME=%Z50_JDK_DIR%
set PATH=%Z50_JDK_DIR%\bin;%PATH%
set A=%Z50_ARM926_WORK%
if "%A%"=="" set A=%USERPROFILE%\z50-ghidra\arm926v8
set SDP=%~dp0
set SDP=%SDP:~0,-1%
set TEMP=%A%\tmp
set TMP=%A%\tmp
set GHIDRA_HEADLESS_MAXMEM=12G
set GHIDRA_HEADLESS_JAVA_OPTIONS=-XX:ParallelGCThreads=6 -Dapplication.cachedir=%A%\cache -Dapplication.settingsdir=%A%\settings -Djava.io.tmpdir=%A%\tmp
rem analyzeHeadless does not create the project folder itself
if not exist "%A%\project-v8" mkdir "%A%\project-v8"
if not exist "%A%\tmp" mkdir "%A%\tmp"
call "%Z50_GHIDRA_DIR%\support\analyzeHeadless.bat" "%A%\project-v8" z50arm926v8 -import "%A%\arm926.bin" -processor ARM:LE:32:v7 -cspec default -loader BinaryLoader -loader-baseAddr 0xc1000000 -scriptPath "%SDP%" -preScript Z50Arm926Seed.java "%A%" "%A%\thumb.txt" "%A%\arm.txt" -preScript Z50ParamIdOn.java -postScript Z50VarArgs.java "%A%\varargs.tsv" -postScript Z50FullExport.java "%A%\export-v8" 8 -log "%A%\headless-v8.log" -scriptlog "%A%\script-v8.log" > "%A%\console-v8.log" 2>&1 < nul
echo EXIT=%ERRORLEVEL% >> "%A%\console-v8.log"
