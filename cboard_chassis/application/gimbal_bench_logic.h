/**
  ******************************************************************************
  * @file       gimbal_bench_logic.h
  * @brief      云台四电机台架的纯逻辑：一直转的目标、慢速电流环、pitch 缓动
  *
  *             单独放一份不依赖 HAL 的实现，主机 gcc 就能把"方向/限幅/单位"
  *             钉死（tests/test_gimbal_bench.c）；上板收发在 gimbal_bench.c。
  ******************************************************************************
  */

#ifndef GIMBAL_BENCH_LOGIC_H
#define GIMBAL_BENCH_LOGIC_H

#include "struct_typedef.h"

/* 按 KEY 之后三个大疆电机同时、一直转，直到再按一次 KEY。
   方向是现场试出来的：两个摩擦轮必须反向对转才出弹，1 号取负、2 号取正。 */
#define GIMBAL_BENCH_DJI_COUNT 3u

#define GIMBAL_BENCH_FRIC_RPM 3000   /* 摩擦轮转子目标（M3508 最高 9000+） */
#define GIMBAL_BENCH_TRIGGER_RPM 600 /* 拨弹盘转子目标 ≈ 盘轴 16.7 rpm */

#define GIMBAL_BENCH_FRIC1_SIGN (-1)
#define GIMBAL_BENCH_FRIC2_SIGN (+1)

/* pitch 缓动（只有 GIMBAL_BENCH_DM_ENABLE = 1 时才会用到）：
   8 s 一个来回，±0.15 rad，0.0375 rad/s */
#define GIMBAL_BENCH_PITCH_PERIOD_MS 8000u
#define GIMBAL_BENCH_PITCH_AMP 0.15f
#define GIMBAL_BENCH_PITCH_RATE 0.0375f

typedef struct
{
    int16_t target_rpm[GIMBAL_BENCH_DJI_COUNT]; /* 0/1 摩擦轮，2 拨弹盘（都是转子 rpm） */
} gimbal_bench_cmd_t;

/**
 * @brief  三个大疆电机"一直转"的目标转速（方向已在内部取好符号）
 */
void gimbal_bench_run_cmd(gimbal_bench_cmd_t *cmd);

/**
 * @brief  慢速电流环：纯 P，限幅。目标为 0 且转速很小时直接给 0，避免静止抖
 * @param  kp  电流单位/rpm
 */
int16_t gimbal_bench_current(int16_t target_rpm, int16_t measured_rpm,
                             fp32 kp, int16_t limit);

/**
 * @brief  pitch 相对起始位置的偏移（rad），已在 [0, AMP] 内
 */
fp32 gimbal_bench_pitch_offset(uint32_t t_ms);

#endif
