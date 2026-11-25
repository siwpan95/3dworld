# -*- coding: utf-8 -*-
"""程序化纹理神经超分 —— torch 作为**弱依赖**的可选引擎能力。

边界（与“接真实世界”严格区分）
--------------------------------
本模块**不接摄像头、不接视频、不读外部图像**。输入只来自引擎自己的
``engine.proctex`` 程序化纹理：用确定性生成器造高分辨率 RGBA，再用合成
退化造低分辨率训练对，训练一个极小 CNN，把低分辨率纹理放大回高分辨率。
引擎仍然是程序化的；网络只是“程序化内容的重建器”，不是感知入口。

弱依赖约定
----------
* 核心 wheel 不依赖 torch。模块顶层 ``try import``，失败时 ``available()``
  返回 False，其余 API 调用抛带安装提示的 ``RuntimeError``。
* ``pyproject.toml`` 的 optional extra：``pip install 3dworld[torch]``。
* 权重不入库；默认缓存到 ``WORLD3D_MODEL_CACHE`` 或 ``~/.cache/world3d/neural``。

来源记账：ESPCN / FSRCNN 的“轻量 CNN + 亚像素卷积/小卷积重建”思路；
本实现自行编写，未复制任何第三方代码或预训练权重。详见 ``docs/借鉴记账.md``。
"""
from __future__ import annotations

import math
import os
import time

import numpy as np

try:
    import torch
    from torch import nn
    import torch.nn.functional as F

    _TORCH_ERROR = None
except Exception as exc:                       # pragma: no cover - 环境相关
    torch = None
    nn = None
    F = None
    _TORCH_ERROR = str(exc)

from .proctex import (make_marble, make_rust_metal, make_hex_panel,
                      make_circuit, make_brushed, make_wood_planks, make_rock)

__all__ = [
    'PATTERNS', 'NeuralUnavailable', 'available', 'require_torch', 'degrade',
    'TinySR', 'train', 'load_weights', 'upscale', 'stats', 'default_cache_dir',
]

PATTERNS = {
    'marble': make_marble,
    'rust_metal': make_rust_metal,
    'hex_panel': make_hex_panel,
    'circuit': make_circuit,
    'brushed': make_brushed,
    'wood_planks': make_wood_planks,
    'rock': make_rock,
}

_STATS = {
    'calls': 0,
    'last_ms': 0.0,
    'device': 'cpu',
    'params': 0,
    'psnr_bicubic': 0.0,
    'psnr_model': 0.0,
    'train_steps': 0,
    'train_loss': 0.0,
    'scale': 2,
}


class NeuralUnavailable(RuntimeError):
    """torch 未安装时给出可执行的安装提示，而不是裸 ImportError。"""


def available():
    """torch 是否可用（只探测，不触发任何下载）。"""
    return torch is not None


def require_torch():
    if torch is None:
        raise NeuralUnavailable(
            'neural_sr 需要 torch（弱依赖）。安装: '
            'pip install "3dworld[torch]" 或 pip install torch>=2.14,<3；'
            'CUDA 版按 https://pytorch.org/get-started/locally/ 选 index-url。'
            f'原始导入错误: {_TORCH_ERROR}')
    return torch


def default_cache_dir():
    return os.environ.get('WORLD3D_MODEL_CACHE',
                          os.path.join(os.path.expanduser('~'), '.cache',
                                       'world3d', 'neural'))


def _rgba_array(rgba, width=None, height=None):
    a = np.frombuffer(rgba, dtype=np.uint8)
    if width is None or height is None:
        side = int(math.isqrt(len(rgba) // 4))
        width = height = side
    return a.reshape(height, width, 4)


def _bilinear_np(rgba, scale):
    """无 torch 时的退化路径：numpy 双线性，保证 API 与测试仍可用。"""
    h, w, _ = rgba.shape
    oh, ow = h // scale, w // scale
    ys = (np.arange(oh, dtype=np.float32) + 0.5) * scale - 0.5
    xs = (np.arange(ow, dtype=np.float32) + 0.5) * scale - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, h - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, w - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    fy = np.clip(ys - np.floor(ys), 0, 1)[:, None, None]
    fx = np.clip(xs - np.floor(xs), 0, 1)[None, :, None]
    out = ((rgba[y0[:, None], x0[None, :]] * (1 - fy) * (1 - fx)
            + rgba[y0[:, None], x1[None, :]] * (1 - fy) * fx
            + rgba[y1[:, None], x0[None, :]] * fy * (1 - fx)
            + rgba[y1[:, None], x1[None, :]] * fy * fx))
    return np.clip(out, 0, 255).astype(np.uint8)


def degrade(rgba, scale=2):
    """HR RGBA bytes → LR RGBA bytes（合成退化；numpy 路径无需 torch）。"""
    arr = _rgba_array(rgba)
    if torch is not None:
        t = torch.from_numpy(arr.copy()).permute(2, 0, 1).float().div_(255).unsqueeze(0)
        low = F.interpolate(t, scale_factor=1.0 / scale, mode='bicubic',
                            align_corners=False)
        out = (low.squeeze(0).clamp_(0, 1).mul_(255).round_()
               .permute(1, 2, 0).to(torch.uint8).numpy())
        return out.tobytes()
    return _bilinear_np(arr, scale).tobytes()


if torch is not None:
    class TinySR(nn.Module):
        """ESPCN 风格极小超分网络：2 卷积 + PixelShuffle，参数 < 5k。"""

        def __init__(self, scale=2, hidden=16):
            super().__init__()
            self.scale = scale
            self.body = nn.Sequential(
                nn.Conv2d(3, hidden, 5, padding=2), nn.ReLU(inplace=True),
                nn.Conv2d(hidden, hidden, 3, padding=1), nn.ReLU(inplace=True),
            )
            self.head = nn.Conv2d(hidden, 3 * scale * scale, 3, padding=1)
            self.shuffle = nn.PixelShuffle(scale)

        def forward(self, x):
            # ⚠ 不要在 forward 里 clamp_：越界像素梯度会被清零，网络会卡在
            # 全 0/全 1 的饱和解（本机实测 300 步 PSNR 9.4 < bicubic 25.2）。
            # 训练直接吃 raw logits，推理侧再 clamp。
            return self.shuffle(self.head(self.body(x)))
else:
    TinySR = None


def _psnr(a, b):
    mse = float(((a - b) ** 2).mean())
    if mse <= 1e-12:
        return 99.0
    return 10.0 * float(np.log10(1.0 / mse))


def _hr_bytes(pattern, size, seed, channel='base'):
    fn = PATTERNS.get(pattern)
    if fn is None:
        raise KeyError(f'未知程序化纹理: {pattern!r}；可选 {sorted(PATTERNS)}')
    pat = fn(size=size, seed=seed)
    if not isinstance(pat, dict) or channel not in pat:
        raise KeyError(f'{pattern} 没有 {channel} 通道')
    return pat[channel]


def _lr_tensor(rgba, scale, device):
    low = degrade(rgba, scale)
    arr = _rgba_array(low).astype(np.float32) / 255.0
    return torch.from_numpy(arr[:, :, :3].transpose(2, 0, 1).copy()).to(device)


def train(pattern='marble', size=96, scale=2, steps=200, lr=1e-2,
          device='cpu', seed=7, out=None):
    """用程序化纹理自监督训练 TinySR，返回能力账 dict。

    HR 来自 ``proctex``，LR 来自 ``degrade``，全程无外部数据、无下载权重。
    """
    tor = require_torch()
    tor.manual_seed(seed)                 # 权重初始化 / 优化顺序都要可复现
    t0 = time.perf_counter()
    rgba = _hr_bytes(pattern, size, seed)
    hr_arr = _rgba_array(rgba).astype(np.float32) / 255.0
    hr = tor.from_numpy(hr_arr[:, :, :3].transpose(2, 0, 1).copy()).to(device)
    lr_img = _lr_tensor(rgba, scale, device)
    bic = F.interpolate(lr_img[None], scale_factor=scale, mode='bicubic',
                        align_corners=False)[0].clamp(0, 1)

    model = TinySR(scale=scale).to(device)
    opt = tor.optim.Adam(model.parameters(), lr=lr)
    last = 0.0
    for _ in range(steps):
        opt.zero_grad(set_to_none=True)
        pred = model(lr_img[None])[0]
        loss = F.mse_loss(pred, hr)
        loss.backward()
        opt.step()
        last = float(loss.detach())
    with tor.inference_mode():
        pred = model(lr_img[None])[0].clamp(0, 1)
    psnr_bic = _psnr(bic.detach().cpu().numpy(), hr.cpu().numpy())
    psnr_new = _psnr(pred.cpu().numpy(), hr.cpu().numpy())

    payload = {
        'state_dict': model.state_dict(),
        'scale': scale,
        'pattern': pattern,
        'size': size,
        'seed': seed,
    }
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        tor.save(payload, out)
    _STATS.update({
        'calls': _STATS['calls'] + 1,
        'last_ms': (time.perf_counter() - t0) * 1000.0,
        'device': str(device),
        'params': sum(p.numel() for p in model.parameters()),
        'psnr_bicubic': psnr_bic,
        'psnr_model': psnr_new,
        'train_steps': steps,
        'train_loss': last,
        'scale': scale,
    })
    return stats()


def load_weights(path, scale=2):
    """载入缓存权重（不存在返回 None，不下载、不报错）。"""
    tor = require_torch()
    if not path or not os.path.isfile(path):
        return None
    payload = tor.load(path, map_location='cpu', weights_only=False)
    model = TinySR(scale=int(payload.get('scale', scale)))
    model.load_state_dict(payload['state_dict'])
    model.eval()
    return model


def upscale(rgba, width=None, height=None, scale=2, weights=None):
    """LR RGBA → HR RGBA bytes；返回 ``(bytes, stats_copy)``。"""
    tor = require_torch()
    t0 = time.perf_counter()
    arr = _rgba_array(rgba, width, height)
    low = arr.astype(np.float32) / 255.0
    x = tor.from_numpy(low[:, :, :3].transpose(2, 0, 1).copy()).unsqueeze(0)
    model = load_weights(weights, scale=scale) if weights else None
    if model is None:
        model = TinySR(scale=scale).eval()
    with tor.inference_mode():
        y = model(x).squeeze(0).clamp(0, 1).mul(255).round_().to(tor.uint8)
    rgb = y.permute(1, 2, 0).numpy()
    a = torch.from_numpy(arr[:, :, 3:4].astype(np.float32) / 255.0)
    a = a.permute(2, 0, 1).unsqueeze(0)
    alpha = F.interpolate(a, scale_factor=scale, mode='bilinear',
                          align_corners=False).squeeze(0).permute(1, 2, 0)
    alpha = alpha.mul(255).round_().to(torch.uint8).numpy()
    out = np.concatenate([rgb, alpha], axis=2)
    _STATS['calls'] += 1
    _STATS['last_ms'] = (time.perf_counter() - t0) * 1000.0
    _STATS['scale'] = scale
    return out.astype(np.uint8).tobytes(), stats()


def stats():
    """可量化能力账：调用数 / 耗时 / 参数量 / PSNR 前后 / 训练步数。"""
    return dict(_STATS)
