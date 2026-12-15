/**
  ******************************************************************************
  * @file       gimbal_bench.c
  * @brief      云台四电机"能动就行"台架（模式 7）
  *
  *             目的：在 C 板上一次把云台的四个电机都慢慢动一遍，验证接线与
  *             控制链路，不跑任何闭环/解算。
  *
  *             三个大疆电机：CAN 0x200 电流帧
  *               ID1、ID2 = 摩擦轮（M3508 + C620），目标 60 rpm
  *               ID3     = 拨弹盘（M2006 + C610），目标转子 300 rpm
  *             每个电机只在自己那段动作时间里转，按 KEY 起停，一轮 15 s。
  *
  *             达妙 pitch：自动扫 ESC_ID（0..15 发失能帧），使能后用 MIT 位置
  *             模式在起始位置附近 ±0.15 rad、0.075 rad/s 缓动（2 s 走完）。
  *
  *             安全：没有对应反馈的电机不发指令；反馈掉线立即零电流；达妙
  *             故障/掉线立即失能。详见 README「云台四电机台架」。
  ******************************************************************************
  */

#include "gimbal_bench.h"

#include "FreeRTOS.h"
#include "task.h"
#include "cmsis_os.h"

#include "main.h"
#include "can.h"

#include "CAN_receive.h"
#include "chassis_bringup.h"
#include "bsp_buzzer.h"
#include "bsp_led.h"

#include "dm_proto.h"
#include "gimbal_bench_logic.h"

extern osThreadId led_RGB_flow_handle;

/* ==========================================================================
 *  参数
 * ========================================================================== */

/* 大疆电机默认发在 C 板的哪个 CAN 口：1 = CAN2（GIMBAL_CAN，官方云台口），
   0 = CAN1（CHASSIS_CAN）。接在另一个口上时只改这一处。

   另外有一条自动切换：如果默认口一个反馈都没有，而达妙电机是在另一个口
   发现的，且那个口有大疆反馈，就跟着达妙走 —— 达妙不会出现在底盘总线上，
   所以这条不会把底盘电机误当成云台电机。 */
#ifndef GIMBAL_BENCH_DEFAULT_CAN2
#define GIMBAL_BENCH_DEFAULT_CAN2 1
#endif

/* 慢速电流环：电流 = kp ×（目标 - 实测），单位是 C620/C610 的电流计数 */
#define GIMBAL_BENCH_FRIC_KP 20.0f
#define GIMBAL_BENCH_TRIGGER_KP 10.0f
/* 3000 rpm 下带摩擦轮/拨弹盘负载要留电流余量：6000 ≈ 7.3 A（C620 上限 20 A） */
#define GIMBAL_BENCH_CURRENT_LIMIT 6000

/* 反馈超过这个时间没更新就零电流（C620 反馈 1 kHz，100 ms 已经很多帧） */
#define GIMBAL_BENCH_FB_STALE_MS 100u

/* 某个口连续发帧没人 ACK 时 TEC 每帧 +8，到 256 就 bus-off（之后连收都收不到）。
   dm_bench 用的也是 100：到 error-passive 就停，留着接收能力。 */
#define GIMBAL_BENCH_TEC_LIMIT 100u

/* 上电探一次"发出去的帧有没有被 ACK"：ACK 是链路层行为，任何波特率匹配、
   上电的节点都会给每一帧回 ACK，所以它只跟物理层有关，与帧内容/ID 无关。 */
#define GIMBAL_BENCH_PROBE_FRAMES 2u

/* 达妙使能等待 / 上电发现时长 / 失败重试间隔与次数 */
#define GIMBAL_BENCH_DM_LISTEN_MS 1000u
#define GIMBAL_BENCH_DM_ENABLE_MS 600u
#define GIMBAL_BENCH_DM_RETRY_MS 5000u
#define GIMBAL_BENCH_DM_TRIES 3u

/* 达妙 pitch 的位置环增益：只求慢而稳，不追求跟踪精度 */
#define GIMBAL_BENCH_PITCH_KP 30.0f
#define GIMBAL_BENCH_PITCH_KD 1.0f

/* 调试帧 0x1F5，100 ms 一帧 */
#define GIMBAL_BENCH_DEBUG_ID 0x1F5u
#define GIMBAL_BENCH_DEBUG_PERIOD_MS 100u

/* 蜂鸣器参数与其它台架一致 */
#define GB_BEEP_PSC 1u
#define GB_BEEP_PWM 30000u
/* 慢到能数清：一声 260 ms、间隔 420 ms；"这一路正常"用一声 800 ms 长音区分。
   报完一组停 6 s 再报，两组之间不会再混在一起。 */
#define GB_BEEP_ON_MS 260u
#define GB_BEEP_OFF_MS 420u
#define GB_BEEP_LONG_MS 800u
#define GB_BEEP_CYCLE_MS 6000u

/* 0 = 完全不碰达妙：不发现、不使能、不发帧、不报它的故障。
   现场这台 pitch 电机不动，按需求先只测三个大疆电机。 */
#ifndef GIMBAL_BENCH_DM_ENABLE
#define GIMBAL_BENCH_DM_ENABLE 0
#endif

/* RGB：0xaaRRGGBB */
#define GB_LED_SETUP 0xFF0000FFu
#define GB_LED_READY 0xFF00FF00u
#define GB_LED_NO_DJI 0xFFFF0000u
#define GB_LED_NO_DM 0xFFFFFF00u
#define GB_LED_FAULT 0xFFFF00FFu

/* ==========================================================================
 *  状态
 * ========================================================================== */

volatile gimbal_bench_diag_t gimbal_bench_diag;

static volatile uint32_t s_now_ms;

/* 大疆反馈：两路各自的掩码、每个 ID 的最近反馈时间
   转速按"路"各存一份：底盘 3508 若也挂在另一个口上、ID 又是 1..4，
   共用的 motor_chassis[] 会被两边互相覆盖，台架就按错的转速给电流。
   这里自己存，保证用的就是所选那一路的反馈。 */
static volatile uint8_t s_dji_mask_can1;
static volatile uint8_t s_dji_mask_can2;
static volatile uint32_t s_dji_fb_ms[GIMBAL_BENCH_DJI_COUNT];
static volatile int16_t s_dji_rpm[2][GIMBAL_BENCH_DJI_COUNT];
static volatile uint32_t s_rx_any_can1;
static volatile uint32_t s_rx_any_can2;
static volatile uint32_t s_recover_count;
static uint8_t s_ack_mask;

/* 达妙反馈 */
static dm_limits_t s_dm_lim;
static volatile uint32_t s_dm_fb_count;
static volatile uint32_t s_dm_fb_ms;
static volatile uint8_t s_dm_id;
static volatile uint8_t s_dm_status;
static volatile fp32 s_dm_pos;
static volatile fp32 s_dm_vel;
static CAN_HandleTypeDef *volatile s_dm_bus;
static uint8_t s_dm_id_known;

/* 寄存器读应答（0xFF = 没在等） */
static volatile uint8_t s_reg_pending_rid;
static volatile uint32_t s_reg_data;

/* 台架状态 */
static uint8_t s_state;
static uint8_t s_running;
static uint8_t s_dji_fail;
static uint8_t s_dm_fail;
static CAN_HandleTypeDef *s_dji_bus;
static uint32_t s_cycle_t0;
static fp32 s_pitch_start;
static uint8_t s_dm_ok;
static uint8_t s_dm_tries;
static uint32_t s_dm_retry_ms;

/* KEY */
static uint8_t s_key_last;
static uint8_t s_key_stable;
static uint32_t s_key_change_ms;
static uint8_t s_key_event;

/* 蜂鸣器 */
static uint8_t s_beep_toggles_left;
static uint8_t s_beep_is_on;
static uint16_t s_beep_on_ms;
static uint16_t s_beep_off_ms;
static uint32_t s_beep_next_ms;

/* 状态广播 */
static uint32_t s_report_ms;

/* ==========================================================================
 *  小工具
 * ========================================================================== */

static uint32_t gb_ms_since(TickType_t start)
{
    TickType_t ticks = xTaskGetTickCount() - start;

    return (uint32_t)(((uint64_t)ticks * 1000u) / (uint32_t)configTICK_RATE_HZ);
}

static CAN_HandleTypeDef *gb_default_bus(void)
{
    return (GIMBAL_BENCH_DEFAULT_CAN2 != 0) ? &GIMBAL_CAN : &CHASSIS_CAN;
}

static uint8_t gb_mask_on(CAN_HandleTypeDef *bus)
{
    return (bus == &CHASSIS_CAN) ? s_dji_mask_can1 : s_dji_mask_can2;
}

static int16_t gb_rpm_on(CAN_HandleTypeDef *bus, uint8_t idx)
{
    return s_dji_rpm[(bus == &CHASSIS_CAN) ? 0 : 1][idx];
}

static uint32_t gb_can_tec(CAN_HandleTypeDef *bus)
{
    return (bus->Instance->ESR & CAN_ESR_TEC_Msk) >> CAN_ESR_TEC_Pos;
}

/* bus-off 自愈：先上电 C 板、后上电电机时，总线上没人 ACK，口会被打到 bus-off，
   之后即使线完全正确也收不到任何帧，直到复位。Stop→Start 会清掉 bus-off
   （进初始化模式即退出 bus-off），滤波器不用重配，通知要重新打开。 */
static void gb_can_recover(CAN_HandleTypeDef *bus)
{
    (void)HAL_CAN_Stop(bus);
    (void)HAL_CAN_Start(bus);
    (void)HAL_CAN_ActivateNotification(bus, CAN_IT_RX_FIFO0_MSG_PENDING);
    s_recover_count++;
}

static void gb_probe_bus(CAN_HandleTypeDef *bus, uint8_t bit)
{
    CAN_TxHeaderTypeDef tx;
    uint8_t data[8] = {0, 0, 0, 0, 0, 0, 0, 0};
    uint32_t mailbox = 0;
    uint32_t tec_before;
    uint8_t i;

    tx.StdId = 0x7EFu; /* 随便一个 ID：只关心有没有 ACK，不关心内容 */
    tx.ExtId = 0;
    tx.IDE = CAN_ID_STD;
    tx.RTR = CAN_RTR_DATA;
    tx.DLC = 8u;

    tec_before = gb_can_tec(bus);

    for (i = 0u; i < GIMBAL_BENCH_PROBE_FRAMES; i++)
    {
        (void)HAL_CAN_AddTxMessage(bus, &tx, data, &mailbox);
        vTaskDelay(pdMS_TO_TICKS(2));
    }

    /* 有节点 ACK：TEC 不涨（成功发送还会让它减 1）；没人 ACK：每帧 +8 */
    if ((gb_can_tec(bus) == 0u) || (gb_can_tec(bus) < tec_before))
    {
        s_ack_mask |= bit;
    }
}

static void gb_probe_all(void)
{
    s_ack_mask = 0u;
    gb_probe_bus(&CHASSIS_CAN, 0x01u);
    gb_probe_bus(&GIMBAL_CAN, 0x02u);
}

/* 选发大疆电流的那一路：
   - 默认口有反馈 → 就用默认口；
   - 默认口什么都没有、另一口有 ID1/2/3 且**没有 ID4** → 用另一口
     （4 个轮子的底盘总线一定会有 ID4，看到 ID4 就当它是底盘，不抢）；
   - 否则留在默认口（后面报"反馈在另一路"）。 */
static CAN_HandleTypeDef *gb_pick_dji_bus(void)
{
    CAN_HandleTypeDef *def = gb_default_bus();
    CAN_HandleTypeDef *other =
        (def == &CHASSIS_CAN) ? &GIMBAL_CAN : &CHASSIS_CAN;
    uint8_t m_def = gb_mask_on(def);
    uint8_t m_oth = gb_mask_on(other);

    if (m_def != 0u)
    {
        return def;
    }
    if ((m_oth != 0u) && ((m_oth & 0x08u) == 0u))
    {
        return other;
    }

    return def;
}

static void gb_send_frame(CAN_HandleTypeDef *bus, uint32_t std_id,
                          const uint8_t data[8])
{
    CAN_TxHeaderTypeDef tx;
    uint32_t mailbox = 0;

    tx.StdId = std_id;
    tx.ExtId = 0;
    tx.IDE = CAN_ID_STD;
    tx.RTR = CAN_RTR_DATA;
    tx.DLC = 8u;

    (void)HAL_CAN_AddTxMessage(bus, &tx, (uint8_t *)data, &mailbox);
}

/* ==========================================================================
 *  RGB：接管 led_flow_task 的灯做状态显示
 * ========================================================================== */

static void gb_led_lock(void)
{
    if (led_RGB_flow_handle != NULL)
    {
        osThreadTerminate(led_RGB_flow_handle);
    }
}

/* ==========================================================================
 *  蜂鸣器
 * ========================================================================== */

static void gb_beep_request(uint8_t times, uint16_t on_ms, uint16_t off_ms,
                            uint32_t now)
{
    if (times == 0u)
    {
        return;
    }

    s_beep_toggles_left = (uint8_t)(times * 2u);
    s_beep_is_on = 1u;
    s_beep_on_ms = on_ms;
    s_beep_off_ms = off_ms;
    buzzer_on(GB_BEEP_PSC, GB_BEEP_PWM);
    s_beep_next_ms = now + on_ms;
}

static void gb_beep_tick(uint32_t now)
{
    if (s_beep_toggles_left == 0u)
    {
        return;
    }
    if ((int32_t)(now - s_beep_next_ms) < 0)
    {
        return;
    }

    s_beep_toggles_left--;
    if (s_beep_toggles_left == 0u)
    {
        buzzer_off();
        s_beep_is_on = 0u;
        return;
    }

    s_beep_is_on = (uint8_t)(!s_beep_is_on);
    if (s_beep_is_on)
    {
        buzzer_on(GB_BEEP_PSC, GB_BEEP_PWM);
        s_beep_next_ms = now + s_beep_on_ms;
    }
    else
    {
        buzzer_off();
        s_beep_next_ms = now + s_beep_off_ms;
    }
}

/* 报码：慢速、可数。N 声，每声 220 ms、间隔 380 ms */
static void gb_beep_code(uint8_t code, uint32_t now)
{
    gb_beep_request(code, GB_BEEP_ON_MS, GB_BEEP_OFF_MS, now);
}

/* "这一路正常" = 一声长音（700 ms），不会和数数混 */
static void gb_beep_ok(uint32_t now)
{
    gb_beep_request(1u, GB_BEEP_LONG_MS, 0u, now);
}

/* ==========================================================================
 *  KEY（PA0，内部上拉，按下为低）
 * ========================================================================== */

static void gb_key_init(void)
{
    GPIO_InitTypeDef gpio;

    __HAL_RCC_GPIOA_CLK_ENABLE();

    gpio.Pin = CHASSIS_KEY_PIN;
    gpio.Mode = GPIO_MODE_INPUT;
    gpio.Pull = GPIO_PULLUP;
    gpio.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(CHASSIS_KEY_PORT, &gpio);
}

static uint8_t gb_key_raw_pressed(void)
{
    return (uint8_t)((HAL_GPIO_ReadPin(CHASSIS_KEY_PORT, CHASSIS_KEY_PIN) ==
                      GPIO_PIN_RESET)
                         ? 1u
                         : 0u);
}

/* 20 ms 去抖；只在"稳定按下"的那一刻产生一次事件 */
static void gb_key_tick(uint32_t now)
{
    uint8_t raw = gb_key_raw_pressed();

    if (raw != s_key_last)
    {
        s_key_last = raw;
        s_key_change_ms = now;
    }

    if ((uint32_t)(now - s_key_change_ms) >= CHASSIS_KEY_DEBOUNCE_MS)
    {
        if (raw != s_key_stable)
        {
            s_key_stable = raw;
            if (raw != 0u)
            {
                s_key_event = 1u;
            }
        }
    }
}

/* ==========================================================================
 *  CAN 接收（中断上下文）：只记录，不判断
 * ========================================================================== */

void gimbal_bench_can_rx(const uint8_t *data, uint32_t std_id,
                         CAN_HandleTypeDef *bus)
{
    uint8_t idx;
    uint8_t rid;
    uint32_t value;
    dm_feedback_t fb;

    if (bus == &CHASSIS_CAN)
    {
        s_rx_any_can1++;
    }
    else
    {
        s_rx_any_can2++;
    }

    /* 大疆反馈 0x201..0x203：记下是哪一路、最近什么时候更新 */
    if ((std_id >= 0x201u) && (std_id <= 0x203u))
    {
        idx = (uint8_t)(std_id - 0x201u);
        if (bus == &CHASSIS_CAN)
        {
            s_dji_mask_can1 |= (uint8_t)(1u << idx);
            s_dji_rpm[0][idx] = (int16_t)((uint16_t)((data[2] << 8) | data[3]));
        }
        else
        {
            s_dji_mask_can2 |= (uint8_t)(1u << idx);
            s_dji_rpm[1][idx] = (int16_t)((uint16_t)((data[2] << 8) | data[3]));
        }
        s_dji_fb_ms[idx] = s_now_ms;
        return;
    }

    /* 达妙反馈帧 ID = MST_ID（出厂 0），寄存器应答也在低 ID 段 */
    if (std_id > 0x1Fu)
    {
        return;
    }

    /* 先认寄存器应答（D[2]=0x33），否则它会被当成反馈帧解出一堆假数值 */
    if ((s_reg_pending_rid != 0xFFu) && (data[1] == 0u) &&
        dm_parse_reg_reply(data, &rid, &value) && (rid == s_reg_pending_rid))
    {
        s_reg_data = value;
        s_reg_pending_rid = 0xFFu;
        return;
    }

    dm_parse_feedback(data, &s_dm_lim, &fb);

    if (s_dm_id_known && (fb.id != s_dm_id))
    {
        return;
    }

    s_dm_id = fb.id;
    s_dm_status = fb.status;
    s_dm_pos = fb.pos;
    s_dm_vel = fb.vel;
    s_dm_fb_ms = s_now_ms;
    s_dm_fb_count++;
    s_dm_bus = bus;
}

/* ==========================================================================
 *  达妙：发现 -> 使能
 * ========================================================================== */

static uint8_t gb_dm_discover(void)
{
    uint8_t data[8];
    uint8_t id;
    uint32_t start_count = s_dm_fb_count;
    TickType_t t0 = xTaskGetTickCount();
    uint8_t tx_can1 = 1u;
    uint8_t tx_can2 = 1u;

    dm_build_system_cmd(DM_CMD_DISABLE, data);

    while (gb_ms_since(t0) < GIMBAL_BENCH_DM_LISTEN_MS)
    {
        for (id = 0u; id < 16u; id++)
        {
            /* 没人 ACK 的口继续发会把 TEC 推到 256 → bus-off，之后连收都收不到，
               所以到 error-passive 就停（dm_bench 的熔断，2026-11-29 踩过）。 */
            if ((tx_can1 != 0u) &&
                (gb_can_tec(&CHASSIS_CAN) > GIMBAL_BENCH_TEC_LIMIT))
            {
                tx_can1 = 0u;
            }
            if ((tx_can2 != 0u) &&
                (gb_can_tec(&GIMBAL_CAN) > GIMBAL_BENCH_TEC_LIMIT))
            {
                tx_can2 = 0u;
            }

            if (tx_can1 != 0u)
            {
                gb_send_frame(&CHASSIS_CAN, (uint32_t)id, data);
            }
            if (tx_can2 != 0u)
            {
                gb_send_frame(&GIMBAL_CAN, (uint32_t)id, data);
            }
            vTaskDelay(pdMS_TO_TICKS(2));

            if (s_dm_fb_count != start_count)
            {
                s_dm_id_known = 1u;
                return 1u;
            }
        }

        if ((tx_can1 == 0u) && (tx_can2 == 0u))
        {
            return 0u;
        }
    }

    return 0u;
}

static uint8_t gb_dm_enable(void)
{
    uint8_t data[8];
    uint32_t waited = 0u;

    dm_build_system_cmd(DM_CMD_CLEAR_ERROR, data);
    gb_send_frame(s_dm_bus, (uint32_t)s_dm_id, data);
    vTaskDelay(pdMS_TO_TICKS(10));

    dm_build_system_cmd(DM_CMD_ENABLE, data);

    while (waited < GIMBAL_BENCH_DM_ENABLE_MS)
    {
        gb_send_frame(s_dm_bus, (uint32_t)s_dm_id, data);
        vTaskDelay(pdMS_TO_TICKS(20));
        waited += 20u;

        if (s_dm_status == DM_ST_ENABLED)
        {
            return 1u;
        }
    }

    return 0u;
}

/* 读一个寄存器；老固件不支持寄存器协议时返回 0，由调用方决定怎么办 */
static uint8_t gb_dm_reg_read(uint8_t rid, uint32_t *out)
{
    uint8_t frame[8];
    uint8_t attempt;
    uint32_t wait;

    for (attempt = 0u; attempt < 2u; attempt++)
    {
        s_reg_pending_rid = rid;
        dm_build_reg_read(s_dm_id, rid, frame);
        gb_send_frame(s_dm_bus, DM_REG_CAN_ID, frame);

        for (wait = 0u; wait < 30u; wait++)
        {
            vTaskDelay(pdMS_TO_TICKS(2));
            if (s_reg_pending_rid == 0xFFu)
            {
                *out = s_reg_data;
                return 1u;
            }
        }
    }

    s_reg_pending_rid = 0xFFu;
    return 0u;
}

/* 使能前必须确认是 MIT 模式：模式 2（位置速度）收到 MIT 的 8 字节会被当成
   float 位置，可能直接甩到 +/-PMAX。读不到寄存器（老固件）就按出厂 MIT 继续。 */
static uint8_t gb_dm_ensure_mit(void)
{
    uint8_t frame[8];
    uint32_t raw;
    uint8_t i;

    if (!gb_dm_reg_read(DM_REG_CTRL_MODE, &raw))
    {
        return 1u;
    }
    if (raw == DM_MODE_MIT)
    {
        return 1u;
    }

    for (i = 0u; i < 3u; i++)
    {
        dm_build_reg_write_u32(s_dm_id, DM_REG_CTRL_MODE, DM_MODE_MIT, frame);
        gb_send_frame(s_dm_bus, DM_REG_CAN_ID, frame);
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    return (uint8_t)((gb_dm_reg_read(DM_REG_CTRL_MODE, &raw) &&
                      (raw == DM_MODE_MIT))
                         ? 1u
                         : 0u);
}

/* 映射范围以电机寄存器为准：MIT 帧里的位置/速度/扭矩是"按 PMAX/VMAX/TMAX 线性映射"
   的整数。用错范围（比如按 4310 的 12.5 rad 去驱动别的型号）位置就会差一个比例。
   读不到就用手册默认值，读到的值不合理也忽略。 */
static void gb_dm_read_limits(void)
{
    uint32_t raw;
    fp32 f;

    if (gb_dm_reg_read(DM_REG_PMAX, &raw))
    {
        f = dm_bits_float(raw);
        if ((f > 0.5f) && (f < 100.0f))
        {
            s_dm_lim.pmax = f;
        }
    }
    if (gb_dm_reg_read(DM_REG_VMAX, &raw))
    {
        f = dm_bits_float(raw);
        if ((f > 0.5f) && (f < 500.0f))
        {
            s_dm_lim.vmax = f;
        }
    }
    if (gb_dm_reg_read(DM_REG_TMAX, &raw))
    {
        f = dm_bits_float(raw);
        if ((f > 0.1f) && (f < 500.0f))
        {
            s_dm_lim.tmax = f;
        }
    }
}

static void gb_dm_send_hold(void)
{
    uint8_t data[8];
    fp32 p = 0.0f;
    fp32 target = (s_pitch_start + 0.0f);

    if (!s_dm_ok)
    {
        return;
    }

    (void)dm_clamp_target(target, s_dm_lim.pmax, &p);
    dm_build_mit(p, 0.0f, GIMBAL_BENCH_PITCH_KP, GIMBAL_BENCH_PITCH_KD, 0.0f,
                 &s_dm_lim, data);
    gb_send_frame(s_dm_bus, (uint32_t)s_dm_id, data);
}

static void gb_dm_disable(void)
{
    uint8_t data[8];
    uint8_t i;

    if (s_dm_bus == NULL)
    {
        return;
    }

    dm_build_system_cmd(DM_CMD_DISABLE, data);
    for (i = 0u; i < 3u; i++)
    {
        gb_send_frame(s_dm_bus, (uint32_t)s_dm_id, data);
    }
}

/* 一次完整的上电尝试：发现 + 使能。失败只记码，不影响大疆电机。 */
static void gb_dm_setup(uint32_t now)
{
    s_dm_tries++;
    s_dm_retry_ms = now + GIMBAL_BENCH_DM_RETRY_MS;

    if (!gb_dm_discover())
    {
        s_dm_fail = GIMBAL_BENCH_FAIL_NO_DM;
        return;
    }

    if (!gb_dm_ensure_mit())
    {
        gb_dm_disable();
        s_dm_fail = GIMBAL_BENCH_FAIL_DM_MODE;
        return;
    }

    gb_dm_read_limits();

    if (!gb_dm_enable())
    {
        gb_dm_disable();
        s_dm_fail = GIMBAL_BENCH_FAIL_DM_ENABLE;
        return;
    }

    s_dm_ok = 1u;
    s_dm_fail = 0u;
    s_pitch_start = s_dm_pos;
    gb_dm_send_hold();
}

/* ==========================================================================
 *  调试帧 / 数值快照
 * ========================================================================== */

static void gb_send_debug(CAN_HandleTypeDef *bus)
{
    uint8_t data[8];
    int32_t mrad = (int32_t)(s_dm_pos * 1000.0f);
    int32_t tgt = (int32_t)(s_pitch_start * 1000.0f);
    uint8_t fail = (s_dji_fail != 0u) ? s_dji_fail : s_dm_fail;

    if (mrad > 32767)
    {
        mrad = 32767;
    }
    if (mrad < -32767)
    {
        mrad = -32767;
    }
    if (tgt > 32767)
    {
        tgt = 32767;
    }
    if (tgt < -32767)
    {
        tgt = -32767;
    }

    data[0] = s_state;
    data[1] = (bus == NULL) ? 0u : ((bus == &CHASSIS_CAN) ? 1u : 2u);
    data[2] = gb_mask_on((bus == NULL) ? gb_default_bus() : bus);
    data[3] = s_dm_id;
    data[4] = (uint8_t)(((uint16_t)(int16_t)mrad) >> 8);
    data[5] = (uint8_t)(((uint16_t)(int16_t)mrad) & 0xFFu);
    data[6] = s_dm_status;
    data[7] = fail;

    gb_send_frame((bus == NULL) ? gb_default_bus() : bus,
                  GIMBAL_BENCH_DEBUG_ID, data);
}

static void gb_diag_update(uint32_t cycle_ms, const gimbal_bench_cmd_t *cmd,
                           const int16_t current[GIMBAL_BENCH_DJI_COUNT])
{
    uint8_t i;

    gimbal_bench_diag.state = s_state;
    gimbal_bench_diag.fail_code =
        (s_dji_fail != 0u) ? s_dji_fail : s_dm_fail;
    gimbal_bench_diag.cycle_ms = cycle_ms;
    gimbal_bench_diag.phase = (uint8_t)((s_running != 0u) ? 1u : 0u);
    gimbal_bench_diag.dji_mask = gb_mask_on(s_dji_bus);
    gimbal_bench_diag.dji_other_mask =
        gb_mask_on((s_dji_bus == &CHASSIS_CAN) ? &GIMBAL_CAN : &CHASSIS_CAN);
    gimbal_bench_diag.dji_bus = (s_dji_bus == &CHASSIS_CAN) ? 1u : 2u;
    gimbal_bench_diag.dm_ok = s_dm_ok;
    gimbal_bench_diag.dm_id = s_dm_id;
    gimbal_bench_diag.dm_status = s_dm_status;
    gimbal_bench_diag.rx_any_can1 = s_rx_any_can1;
    gimbal_bench_diag.rx_any_can2 = s_rx_any_can2;
    gimbal_bench_diag.recover_count = s_recover_count;
    gimbal_bench_diag.ack_mask = s_ack_mask;
    gimbal_bench_diag.tec_can1 = gb_can_tec(&CHASSIS_CAN);
    gimbal_bench_diag.tec_can2 = gb_can_tec(&GIMBAL_CAN);
    gimbal_bench_diag.pitch_mrad = (int16_t)(s_dm_pos * 1000.0f);
    gimbal_bench_diag.pitch_target_mrad = (int16_t)(s_pitch_start * 1000.0f);

    for (i = 0u; i < GIMBAL_BENCH_DJI_COUNT; i++)
    {
        gimbal_bench_diag.target_rpm[i] = cmd->target_rpm[i];
        gimbal_bench_diag.rpm[i] = gb_rpm_on(s_dji_bus, i);
        gimbal_bench_diag.current[i] = current[i];
    }
}

/* ==========================================================================
 *  主循环
 * ========================================================================== */

void gimbal_bench_loop(chassis_move_t *chassis)
{
    TickType_t t0;
    uint32_t now;
    uint32_t last_debug_ms = 0u;
    gimbal_bench_cmd_t cmd;
    int16_t current[GIMBAL_BENCH_DJI_COUNT];
    uint8_t i;

    (void)chassis;

    dm_limits_default(&s_dm_lim);
    s_state = GIMBAL_BENCH_ST_SETUP;
    s_dji_bus = gb_default_bus();
    s_cycle_t0 = 0u;
    s_pitch_start = 0.0f;
    s_dm_ok = 0u;
    s_dm_tries = 0u;
    s_dm_retry_ms = 0u;
    s_reg_pending_rid = 0xFFu;
    s_key_stable = 0u;
    s_key_last = 0u;
    for (i = 0u; i < GIMBAL_BENCH_DJI_COUNT; i++)
    {
        cmd.target_rpm[i] = 0;
        current[i] = 0;
    }

    gb_key_init();
    buzzer_off();
    gb_led_lock();
    aRGB_led_show(GB_LED_SETUP);

    t0 = xTaskGetTickCount();
    s_now_ms = 0u;

    /* 先探一次物理层：两路各发 2 帧看有没有节点 ACK（与 dm_bench 同一判据） */
    gb_probe_all();

    /* 达妙默认不碰（GIMBAL_BENCH_DM_ENABLE = 0），要恢复把它改成 1 */
    if (GIMBAL_BENCH_DM_ENABLE != 0)
    {
        gb_dm_setup(0u);
    }
    now = gb_ms_since(t0);
    s_now_ms = now;
    s_dm_fb_ms = now; /* 使能握手期间刚收到过反馈；失败时用不到 */
    s_state = GIMBAL_BENCH_ST_WAIT_KEY;
    s_report_ms = now + 2000u;

    for (;;)
    {
        now = gb_ms_since(t0);
        s_now_ms = now;

        /* ---------- bus-off 自愈（电机后上电 / 上电瞬间没节点都会踩到） ---------- */
        if ((CHASSIS_CAN.Instance->ESR & CAN_ESR_BOFF) != 0u)
        {
            gb_can_recover(&CHASSIS_CAN);
        }
        if ((GIMBAL_CAN.Instance->ESR & CAN_ESR_BOFF) != 0u)
        {
            gb_can_recover(&GIMBAL_CAN);
        }

        gb_key_tick(now);

        /* ---------- KEY：按一次开始一轮，再按一次停 ---------- */
        if (s_key_event != 0u)
        {
            s_key_event = 0u;
            if (s_running == 0u)
            {
                s_running = 1u;
                s_cycle_t0 = now;
                if (s_dm_ok != 0u)
                {
                    s_pitch_start = s_dm_pos;
                }
                s_state = GIMBAL_BENCH_ST_RUN;
            }
            else
            {
                /* 停的时候把当前位置当成保持点，避免 pitch 目标突然弹回起点 */
                if (s_dm_ok != 0u)
                {
                    s_pitch_start = s_dm_pos;
                }
                s_running = 0u;
                s_state = GIMBAL_BENCH_ST_WAIT_KEY;
                s_report_ms = now + 1500u; /* 停下来 1.5 s 就报一次状态 */
            }
            gb_beep_request(1u, 60u, 0u, now);
        }

        /* ---------- 大疆：选口、判反馈、算电流 ---------- */
        s_dji_bus = gb_pick_dji_bus();
        if (gb_mask_on(s_dji_bus) == 0u)
        {
            CAN_HandleTypeDef *other =
                (s_dji_bus == &CHASSIS_CAN) ? &GIMBAL_CAN : &CHASSIS_CAN;

            if (gb_mask_on(other) != 0u)
            {
                s_dji_fail = GIMBAL_BENCH_FAIL_DJI_OTHER_BUS;
            }
            else if ((s_rx_any_can1 != 0u) || (s_rx_any_can2 != 0u))
            {
                /* 总线上有帧但根本没有 0x201..0x203：多半是电调 ID 不是 1/2/3 */
                s_dji_fail = GIMBAL_BENCH_FAIL_DJI_ID;
            }
            else if (s_ack_mask == 0u)
            {
                /* 发出去的帧没人 ACK、也收不到帧：物理层（线/针/终端电阻/共地） */
                s_dji_fail = GIMBAL_BENCH_FAIL_NO_ACK;
            }
            else
            {
                /* 有人 ACK（线是通的、对面听得见我们），却一帧都收不到 */
                s_dji_fail = GIMBAL_BENCH_FAIL_RX_DEAD;
            }
        }
        else
        {
            s_dji_fail = 0u;
        }

        if (s_running != 0u)
        {
            /* 按 KEY 后三个大疆电机一直转，直到再按一次 */
            gimbal_bench_run_cmd(&cmd);
        }
        else
        {
            cmd.target_rpm[0] = 0;
            cmd.target_rpm[1] = 0;
            cmd.target_rpm[2] = 0;
        }

        for (i = 0u; i < GIMBAL_BENCH_DJI_COUNT; i++)
        {
            uint8_t seen = (uint8_t)((gb_mask_on(s_dji_bus) >> i) & 0x01u);
            uint8_t stale =
                (uint8_t)(((uint32_t)(now - s_dji_fb_ms[i]) >
                           GIMBAL_BENCH_FB_STALE_MS)
                              ? 1u
                              : 0u);
            fp32 kp = (i == 2u) ? GIMBAL_BENCH_TRIGGER_KP
                                : GIMBAL_BENCH_FRIC_KP;

            if ((seen == 0u) || (stale != 0u))
            {
                current[i] = 0;
                cmd.target_rpm[i] = 0;
            }
            else
            {
                current[i] = gimbal_bench_current(cmd.target_rpm[i],
                                                  gb_rpm_on(s_dji_bus, i), kp,
                                                  GIMBAL_BENCH_CURRENT_LIMIT);
            }
        }

        if (gb_mask_on(s_dji_bus) != 0u)
        {
            uint8_t data[8];

            data[0] = (uint8_t)((uint16_t)current[0] >> 8);
            data[1] = (uint8_t)((uint16_t)current[0] & 0xFFu);
            data[2] = (uint8_t)((uint16_t)current[1] >> 8);
            data[3] = (uint8_t)((uint16_t)current[1] & 0xFFu);
            data[4] = (uint8_t)((uint16_t)current[2] >> 8);
            data[5] = (uint8_t)((uint16_t)current[2] & 0xFFu);
            data[6] = 0u;
            data[7] = 0u;
            gb_send_frame(s_dji_bus, CAN_CHASSIS_ALL_ID, data);
        }

        /* ---------- 达妙：故障/掉线保护（默认整段关掉） ---------- */
        if (GIMBAL_BENCH_DM_ENABLE == 0)
        {
            /* 不碰达妙：不发帧、不重试、不报它的故障 */
        }
        else if (s_dm_ok != 0u)
        {
            if ((uint32_t)(now - s_dm_fb_ms) > GIMBAL_BENCH_FB_STALE_MS)
            {
                gb_dm_disable();
                s_dm_ok = 0u;
                s_dm_fail = GIMBAL_BENCH_FAIL_DM_FAULT;
            }
            else if ((s_dm_status >= DM_ST_OVER_VOLTAGE) &&
                     (s_dm_status <= DM_ST_OVERLOAD))
            {
                gb_dm_disable();
                s_dm_ok = 0u;
                s_dm_fail = GIMBAL_BENCH_FAIL_DM_FAULT;
            }
            else
            {
                uint8_t data[8];
                fp32 want;
                fp32 p = 0.0f;

                want = (s_running != 0u)
                           ? (s_pitch_start +
                              gimbal_bench_pitch_offset(now - s_cycle_t0))
                           : s_pitch_start;

                (void)dm_clamp_target(want, s_dm_lim.pmax, &p);
                dm_build_mit(p, 0.0f, GIMBAL_BENCH_PITCH_KP,
                             GIMBAL_BENCH_PITCH_KD, 0.0f, &s_dm_lim, data);
                gb_send_frame(s_dm_bus, (uint32_t)s_dm_id, data);
            }
        }
        else if ((s_running == 0u) &&
                 (s_dm_tries < GIMBAL_BENCH_DM_TRIES) &&
                 ((int32_t)(now - s_dm_retry_ms) >= 0))
        {
            /* 没接上就每 5 s 再试一次；只在停着的时候试，避免打断动作 */
            gb_dm_setup(now);
            now = gb_ms_since(t0);
            s_now_ms = now;
            s_dm_fb_ms = now;
        }

        /* ---------- LED / 调试帧 ---------- */

        if (s_state == GIMBAL_BENCH_ST_SETUP)
        {
            aRGB_led_show(GB_LED_SETUP);
        }
        else if ((s_dji_fail == GIMBAL_BENCH_FAIL_NO_DJI) ||
                 (s_dji_fail == GIMBAL_BENCH_FAIL_NO_ACK) ||
                 (s_dji_fail == GIMBAL_BENCH_FAIL_RX_DEAD))
        {
            aRGB_led_show(GB_LED_NO_DJI);
        }
        else if ((s_dji_fail == GIMBAL_BENCH_FAIL_DJI_OTHER_BUS) ||
                 (s_dji_fail == GIMBAL_BENCH_FAIL_DJI_ID) ||
                 (s_dm_fail != 0u))
        {
            aRGB_led_show((s_dm_fail == GIMBAL_BENCH_FAIL_DM_FAULT)
                              ? GB_LED_FAULT
                              : GB_LED_NO_DM);
        }
        else
        {
            aRGB_led_show(GB_LED_READY);
        }

        /* 停着的时候慢速报一次码：有故障报 N 声，没故障一声长音，每 6 s 一轮。
           跑起来就不报了，免得盖住电机声。 */
        if ((s_running == 0u) && (s_beep_toggles_left == 0u) &&
            ((int32_t)(now - s_report_ms) >= 0))
        {
            if (s_dji_fail != 0u)
            {
                gb_beep_code(s_dji_fail, now);
                s_report_ms = now + GB_BEEP_CYCLE_MS +
                              (uint32_t)s_dji_fail *
                                  (GB_BEEP_ON_MS + GB_BEEP_OFF_MS);
            }
            else
            {
                gb_beep_ok(now);
                s_report_ms = now + GB_BEEP_CYCLE_MS + GB_BEEP_LONG_MS;
            }
        }
        else if (s_running != 0u)
        {
            s_report_ms = now + GB_BEEP_CYCLE_MS;
        }

        gb_diag_update((s_running != 0u) ? (now - s_cycle_t0) : 0u, &cmd,
                       current);

        if ((uint32_t)(now - last_debug_ms) >= GIMBAL_BENCH_DEBUG_PERIOD_MS)
        {
            last_debug_ms = now;
            gb_send_debug(s_dji_bus);
        }

        gb_beep_tick(now);

        vTaskDelay(pdMS_TO_TICKS(CHASSIS_CONTROL_TIME_MS));
    }
}
