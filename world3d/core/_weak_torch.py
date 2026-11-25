# -*- coding: utf-8 -*-
"""torch 弱依赖共享层 —— 所有可选神经能力共用的入口与能力账底座。

核心 wheel 不装 torch；本模块顶层惰性探测，失败时只把 ``torch/nn/F`` 置为
None，不抛异常。各能力模块从此处 import 后自行决定是否 ``require_torch()``。

共用约定：
* 安装提示统一为 ``pip install "3dworld[torch]"``；CUDA 版自行选官方 index-url。
* 权重缓存统一走 ``WORLD3D_MODEL_CACHE``，默认 ``~/.cache/world3d/neural``。
* 能力账统一字段：calls / last_ms / device / params / train_steps / train_loss。
"""
from __future__ import annotations

import os
import time

try:
    import torch
    from torch import nn
    import torch.nn.functional as F

    TORCH_ERROR = None
except Exception as exc:                       # pragma: no cover - 环境相关
    torch = None
    nn = None
    F = None
    TORCH_ERROR = str(exc)

__all__ = [
    'torch', 'nn', 'F', 'TORCH_ERROR', 'NeuralUnavailable', 'available',
    'require_torch', 'default_cache_dir', 'fresh_ledger', 'bump', 'now_ms',
]


class NeuralUnavailable(RuntimeError):
    """torch 未安装时给出可执行安装提示，而不是裸 ImportError。"""


def available():
    return torch is not None


def require_torch():
    if torch is None:
        raise NeuralUnavailable(
            '该能力需要 torch（弱依赖）。安装: '
            'pip install "3dworld[torch]" 或 pip install torch>=2.14,<3；'
            'CUDA 版按 https://pytorch.org/get-started/locally/ 选 index-url。'
            f'原始导入错误: {TORCH_ERROR}')
    return torch


def default_cache_dir():
    return os.environ.get('WORLD3D_MODEL_CACHE',
                          os.path.join(os.path.expanduser('~'), '.cache',
                                       'world3d', 'neural'))


def fresh_ledger(**extra):
    """新建一份能力账 dict；extra 可补能力专属字段（如 PSNR）。"""
    ledger = {
        'calls': 0,
        'last_ms': 0.0,
        'device': 'cpu',
        'params': 0,
        'train_steps': 0,
        'train_loss': 0.0,
    }
    ledger.update(extra)
    return ledger


def now_ms(t0):
    return (time.perf_counter() - t0) * 1000.0


def bump(ledger, t0):
    """记录一次调用：calls +1，last_ms 更新，返回副本。"""
    ledger['calls'] += 1
    ledger['last_ms'] = now_ms(t0)
    return dict(ledger)
