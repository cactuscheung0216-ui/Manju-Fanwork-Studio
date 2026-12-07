@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Manju Fanwork Studio - 0基础同人漫剧一键工作台

:MENU
cls
echo ============================================================
echo    Manju Fanwork Studio (SFW 同人漫剧一键工作台)
echo ============================================================
echo  [1] 环境与模型一键体检 (自动补建 Anima 硬链接)
echo  [2] 编译 my_story.toml 并跑防呆静态审计
echo  [3] Stage 1: 生成全部角色/场景参考图 (含挑图总览页)
echo  [4] Stage 3: 启动全镜自动拍片 (支持断点续跑)
echo  [5] 单镜返工: 指定镜号换种子重渲 (如 shot_04)
echo  [6] Stage 4: 拼装 1080p 成片 + 抽检联系表
echo  [0] 退出
echo ============================================================
set /p choice=请输入数字并回车: 

if "%choice%"=="1" goto DOCTOR
if "%choice%"=="2" goto COMPILE
if "%choice%"=="3" goto STAGE1
if "%choice%"=="4" goto STAGE3
if "%choice%"=="5" goto REROLL
if "%choice%"=="6" goto STAGE4
if "%choice%"=="0" goto END
goto MENU

:DOCTOR
python engine\doctor.py --fix-hardlink
pause
goto MENU

:COMPILE
python engine\compiler.py
pause
goto MENU

:STAGE1
python engine\compiler.py
if errorlevel 1 (
    echo [错误] 剧本编译或静态审计未通过，请先修正 my_story.toml！
    pause
    goto MENU
)
python engine\runner_stage1.py
pause
goto MENU

:STAGE3
python engine\runner_stage3.py
pause
goto MENU

:REROLL
set /p shotid=请输入要重渲的镜号 (例如 shot_04): 
set /p newseed=请输入新随机种子 (留空使用原种子+100): 
if "%newseed%"=="" (
    python engine\runner_stage3.py --only %shotid% --force
) else (
    python engine\runner_stage3.py --only %shotid% --seed %newseed% --force
)
pause
goto MENU

:STAGE4
python engine\runner_stage4.py
pause
goto MENU

:END
exit /b 0
