@echo off
rem Headless run for the EX MCU image (Cortex-M4): SeedPre.java -> auto-analysis -> Z50FullExport.java (local variant).
rem Z50_GHIDRA_HOME holds jdk\, ghidra\, proj\, out\ and the image; Ghidra scripts are taken from this folder.
rem Usage: run.bat [image] [threads]   (defaults: <Z50_GHIDRA_HOME>\ex1630.bi, 6)
if "%Z50_GHIDRA_HOME%"=="" set Z50_GHIDRA_HOME=%USERPROFILE%\z50-ghidra
set IMG=%~1
if "%IMG%"=="" set IMG=%Z50_GHIDRA_HOME%\ex1630.bi
set N=%~2
if "%N%"=="" set N=6
set SDP=%~dp0
set SDP=%SDP:~0,-1%
set JAVA_HOME=%Z50_GHIDRA_HOME%\jdk
set PATH=%JAVA_HOME%\bin;%PATH%
rem analyzeHeadless does not create the project folder itself
if not exist "%Z50_GHIDRA_HOME%\proj" mkdir "%Z50_GHIDRA_HOME%\proj"
call "%Z50_GHIDRA_HOME%\ghidra\support\analyzeHeadless.bat" "%Z50_GHIDRA_HOME%\proj" exm -import "%IMG%" -loader BinaryLoader -loader-baseAddr 0x08000000 -processor ARM:LE:32:Cortex -analysisTimeoutPerFile 1800 -scriptPath "%SDP%" -preScript SeedPre.java -postScript Z50FullExport.java "%Z50_GHIDRA_HOME%\out" %N%
echo GHIDRA_EXIT %ERRORLEVEL%
