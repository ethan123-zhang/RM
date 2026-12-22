"""纯函数：图像统计（不依赖 ROS，便于单测）。"""

import cv2
import numpy as np


def compute_stats(gray, canny_low=60, canny_high=160, downscale=2):
    """返回 (mean, std, edge_ratio)，gray 为 HxW uint8。"""
    if downscale > 1:
        gray = cv2.resize(
            gray, (gray.shape[1] // downscale, gray.shape[0] // downscale),
            interpolation=cv2.INTER_AREA)
    edges = cv2.Canny(gray, canny_low, canny_high)
    return (
        float(np.mean(gray)),
        float(np.std(gray)),
        float(np.count_nonzero(edges)) / float(edges.size),
    )
