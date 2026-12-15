# run_gimbal_tests.ps1 —— 云台四电机台架纯逻辑自测（不需要板子、不需要 Keil，只要 gcc）
#
#   pwsh -File cboard_chassis\tests\run_gimbal_tests.ps1
#
# 被测文件：application/gimbal_bench_logic.c
# 覆盖：一轮动作表的阶段边界与取模、软启动、三路目标上限、慢速电流环限幅/刹车、
#       pitch 缓动范围。上板时序与 CAN 收发在 application/gimbal_bench.c。
#
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src  = Join-Path (Split-Path -Parent $here) 'application'
$build = Join-Path $here 'build'
$test = Join-Path $here 'test_gimbal_bench.c'

$gcc = (Get-Command gcc -ErrorAction SilentlyContinue)
if (-not $gcc) {
    Write-Host '  找不到 gcc，跳过云台台架纯逻辑自测' -ForegroundColor Yellow
    exit 2
}
$gcc = $gcc.Source

if (-not (Test-Path $build)) { New-Item -ItemType Directory -Force -Path $build | Out-Null }
$exe = Join-Path $build 'test_gimbal_bench.exe'

$gccArgs = @('-std=c99', '-Wall', '-Wextra', '-Werror', '-I', $src, $test,
             (Join-Path $src 'gimbal_bench_logic.c'), '-o', $exe, '-lm')

Write-Host '--- 编译云台台架逻辑测试' -ForegroundColor Cyan
& $gcc @gccArgs
if ($LASTEXITCODE -ne 0) {
    Write-Host '  编译失败' -ForegroundColor Red
    exit 1
}

& $exe
if ($LASTEXITCODE -ne 0) {
    Write-Host 'RESULT: FAIL' -ForegroundColor Red
    exit 1
}

Write-Host 'RESULT: PASS' -ForegroundColor Green
exit 0
