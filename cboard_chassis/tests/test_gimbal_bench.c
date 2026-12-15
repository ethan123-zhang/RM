/* 云台四电机台架纯逻辑断言：三个"一直转"目标的方向与上限、慢速电流环限幅、pitch 缓动。
   运行：pwsh -File cboard_chassis/tests/run_gimbal_tests.ps1
   上板收发在 application/gimbal_bench.c，这里只钉住方向、单位和限幅。 */

#include <assert.h>
#include <math.h>
#include <stdio.h>

#include "gimbal_bench_logic.h"

static void test_run_cmd(void)
{
    gimbal_bench_cmd_t c;

    gimbal_bench_run_cmd(&c);

    /* 一号摩擦轮负向、二号正向：现场试出来的一对反向，正转磨不到弹丸 */
    assert(c.target_rpm[0] == -GIMBAL_BENCH_FRIC_RPM);
    assert(c.target_rpm[1] == GIMBAL_BENCH_FRIC_RPM);
    assert(c.target_rpm[0] < 0);
    assert(c.target_rpm[1] > 0);
    assert(c.target_rpm[2] == GIMBAL_BENCH_TRIGGER_RPM);

    /* 量级：拨弹盘必须明显低于摩擦轮，否则送弹过快 */
    assert(c.target_rpm[2] > 0);
    assert(c.target_rpm[2] < GIMBAL_BENCH_FRIC_RPM);
}

static void test_current(void)
{
    assert(gimbal_bench_current(3000, 0, 20.0f, 6000) == 6000);
    assert(gimbal_bench_current(3000, 2900, 20.0f, 6000) == 2000);
    assert(gimbal_bench_current(-3000, -2900, 20.0f, 6000) == -2000);

    /* 限幅 */
    assert(gimbal_bench_current(3000, 0, 1000.0f, 6000) == 6000);
    assert(gimbal_bench_current(-3000, 0, 1000.0f, 6000) == -6000);

    /* 停转死区：目标 0 且几乎不动时不抖 */
    assert(gimbal_bench_current(0, 0, 20.0f, 6000) == 0);
    assert(gimbal_bench_current(0, 14, 20.0f, 6000) == 0);
    assert(gimbal_bench_current(0, -14, 20.0f, 6000) == 0);

    /* 还有残速就刹车（符号与转速相反） */
    assert(gimbal_bench_current(0, 100, 20.0f, 6000) == -2000);
    assert(gimbal_bench_current(0, -100, 20.0f, 6000) == 2000);
}

static void test_pitch(void)
{
    fp32 a;
    uint32_t t;

    assert(fabsf(gimbal_bench_pitch_offset(0u)) < 1e-6f);

    /* 4 s 走满 0.15 rad */
    a = gimbal_bench_pitch_offset(2000u);
    assert(fabsf(a - 0.075f) < 1e-5f);
    a = gimbal_bench_pitch_offset(4000u);
    assert(fabsf(a - GIMBAL_BENCH_PITCH_AMP) < 1e-5f);
    a = gimbal_bench_pitch_offset(6000u);
    assert(fabsf(a - 0.075f) < 1e-5f);
    assert(fabsf(gimbal_bench_pitch_offset(8000u)) < 1e-6f);

    /* 任何时刻都在 [0, AMP] */
    for (t = 0u; t < 20000u; t += 100u)
    {
        a = gimbal_bench_pitch_offset(t);
        assert(a >= 0.0f);
        assert(a <= GIMBAL_BENCH_PITCH_AMP + 1e-6f);
    }
}

int main(void)
{
    test_run_cmd();
    test_current();
    test_pitch();
    printf("gimbal_bench tests passed\n");
    return 0;
}
