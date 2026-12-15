/**
  ******************************************************************************
  * @file       gimbal_bench.h
  * @brief      云台四电机"能动就行"台架 —— 对外接口（模式 7）
  *
  *             三个大疆电机（摩擦轮 ID1/2、拨弹盘 ID3）走 0x200 电流帧慢速
  *             转；pitch 的达妙电机自动发现 ESC_ID，用 MIT 位置模式在起始
  *             位置附近 ±0.15 rad 缓动。按 KEY 起停，不动底盘解算。
  *
  *             接线、操作、失败码见 cboard_chassis/README.md「云台四电机台架」。
  ******************************************************************************
  */

#ifndef GIMBAL_BENCH_H
#define GIMBAL_BENCH_H

#include "struct_typedef.h"
#include "can.h"
#include "chassis_task.h"

/* 台架状态 */
#define GIMBAL_BENCH_ST_SETUP 0u
#define GIMBAL_BENCH_ST_WAIT_KEY 1u
#define GIMBAL_BENCH_ST_RUN 2u

/* 失败码（蜂鸣器短响次数；局部失败不阻止另一组电机动作） */
#define GIMBAL_BENCH_FAIL_NO_DJI 1u      /* 选定的 CAN 口收不到 ID1/2/3 的反馈 */
#define GIMBAL_BENCH_FAIL_NO_DM 2u       /* 没发现达妙电机（0..15 发失能帧无人回） */
#define GIMBAL_BENCH_FAIL_DM_ENABLE 3u   /* 发现了但使能超时 */
#define GIMBAL_BENCH_FAIL_DM_FAULT 4u    /* 运行中达妙故障 / 反馈掉线，已失能 */
#define GIMBAL_BENCH_FAIL_DJI_OTHER_BUS 5u /* 反馈在另一个 CAN 口，选定口没有 */
#define GIMBAL_BENCH_FAIL_DM_MODE 6u     /* 达妙不是 MIT 模式、改写失败（不敢使能） */
#define GIMBAL_BENCH_FAIL_DJI_ID 7u      /* 总线有帧，但没有 0x201..0x203（ID 不是 1/2/3） */
#define GIMBAL_BENCH_FAIL_NO_ACK 8u      /* 两路 CAN 都没有节点 ACK（物理层/线/电阻） */
#define GIMBAL_BENCH_FAIL_RX_DEAD 9u     /* 有人 ACK（发得出去），但我们一帧都收不到 */

/* 台架关键数值：Keil Watch 里加 gimbal_bench_diag */
typedef struct
{
    volatile uint32_t state;       /* GIMBAL_BENCH_ST_* */
    volatile uint32_t fail_code;   /* 0 = 没失败 */
    volatile uint32_t cycle_ms;    /* 一轮内的时间 */
    volatile uint8_t phase;        /* GIMBAL_BENCH_PHASE_* */
    volatile uint8_t dji_mask;     /* bit0/1/2 = 收到 ID1/2/3 反馈 */
    volatile uint8_t dji_other_mask; /* 另一路 CAN 上收到的反馈掩码 */
    volatile uint8_t dji_bus;      /* 1 = CAN1，2 = CAN2 */
    volatile uint32_t rx_any_can1; /* CAN1 收到的任意帧数（判断"有没有帧"） */
    volatile uint32_t rx_any_can2; /* CAN2 同上 */
    volatile uint32_t recover_count; /* bus-off 自愈次数 */
    volatile uint8_t ack_mask;     /* bit0 = CAN1 有人 ACK，bit1 = CAN2 */
    volatile uint32_t tec_can1;    /* 发送错误计数，0 = 帧被 ACK */
    volatile uint32_t tec_can2;
    volatile uint8_t dm_ok;        /* 1 = 已使能 */
    volatile uint8_t dm_id;        /* 扫描到的 ESC_ID */
    volatile uint8_t dm_status;    /* 反馈状态：0 失能 / 1 使能 / 8..E 故障 */
    volatile int16_t target_rpm[3];
    volatile int16_t rpm[3];
    volatile int16_t current[3];   /* 实际发出的 0x200 电流 */
    volatile int16_t pitch_mrad;   /* 实测位置，毫弧度 */
    volatile int16_t pitch_target_mrad; /* 位置指令，毫弧度 */
} gimbal_bench_diag_t;

extern volatile gimbal_bench_diag_t gimbal_bench_diag;

/**
 * @brief 台架主循环，不返回（由 chassis_task 在 BRINGUP_MODE_GIMBAL_BENCH 下调用）
 */
void gimbal_bench_loop(chassis_move_t *chassis);

/**
 * @brief CAN 接收钩子（中断上下文）：记录大疆反馈所在 CAN 口 + 达妙反馈
 * @note  由 CAN_receive.c 调用；只在模式 7 的构建里注册
 */
void gimbal_bench_can_rx(const uint8_t *data, uint32_t std_id, CAN_HandleTypeDef *bus);

#endif
