"""纯函数：健康等级判定（不依赖 ROS，便于单测）。"""


def level_for(value, warn, error):
    """value >= error -> 2 (ERROR)，>= warn -> 1 (WARN)，否则 0 (OK)。"""
    if value >= error:
        return 2
    if value >= warn:
        return 1
    return 0
