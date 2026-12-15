/**
  ******************************************************************************
  * @file       gimbal_bench_logic.c
  * @brief      云台四电机台架纯逻辑实现（无 HAL / 无 FreeRTOS，可在主机上测）
  ******************************************************************************
  */

#include "gimbal_bench_logic.h"

void gimbal_bench_run_cmd(gimbal_bench_cmd_t *cmd)
{
    cmd->target_rpm[0] = (int16_t)(GIMBAL_BENCH_FRIC1_SIGN * GIMBAL_BENCH_FRIC_RPM);
    cmd->target_rpm[1] = (int16_t)(GIMBAL_BENCH_FRIC2_SIGN * GIMBAL_BENCH_FRIC_RPM);
    cmd->target_rpm[2] = GIMBAL_BENCH_TRIGGER_RPM;
}

int16_t gimbal_bench_current(int16_t target_rpm, int16_t measured_rpm,
                             fp32 kp, int16_t limit)
{
    int32_t diff = (int32_t)target_rpm - (int32_t)measured_rpm;
    int32_t cur;
    int32_t meas = (int32_t)measured_rpm;

    if ((target_rpm == 0) && (meas > -15) && (meas < 15))
    {
        return 0;
    }

    cur = (int32_t)(kp * (fp32)diff);

    if (cur > (int32_t)limit)
    {
        cur = (int32_t)limit;
    }
    if (cur < -(int32_t)limit)
    {
        cur = -(int32_t)limit;
    }

    return (int16_t)cur;
}

fp32 gimbal_bench_pitch_offset(uint32_t t_ms)
{
    uint32_t half = GIMBAL_BENCH_PITCH_PERIOD_MS / 2u;
    fp32 off;

    t_ms %= GIMBAL_BENCH_PITCH_PERIOD_MS;

    if (t_ms < half)
    {
        off = GIMBAL_BENCH_PITCH_RATE * (fp32)t_ms / 1000.0f;
    }
    else
    {
        off = GIMBAL_BENCH_PITCH_AMP -
              GIMBAL_BENCH_PITCH_RATE * (fp32)(t_ms - half) / 1000.0f;
    }

    if (off > GIMBAL_BENCH_PITCH_AMP)
    {
        off = GIMBAL_BENCH_PITCH_AMP;
    }
    if (off < 0.0f)
    {
        off = 0.0f;
    }

    return off;
}
