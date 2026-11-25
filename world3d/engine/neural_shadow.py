# -*- coding: utf-8 -*-
"""神经阴影降噪 —— 程序化地形自造“低采样噪声 → 干净软阴影”训练对。

闭环边界：地形高度来自 ``logic.terrain.height_at``，太阳方向与采样抖动由本模块
固定/合成；**不读外部阴影图、不接真实场景**。干净目标是多射线软阴影，噪声输入
是单射线硬阴影；CNN 学的是“用空间先验把采样噪声抹平”，属于渲染加速能力，
不是感知入口。

复用 ``engine/neural_denoise.TinyDnCNN``（channels=1）与 ``core/_weak_torch``；
torch 缺席时模块可 import，训练/推理才抛 ``NeuralUnavailable``。
"""
from __future__ import annotations

import math
import os
import random
import time

import numpy as np

from world3d.core._weak_torch import (torch, F, NeuralUnavailable, available,
                                      require_torch, default_cache_dir,
                                      fresh_ledger, bump)
from world3d.logic.terrain import height_at

__all__ = [
    'NeuralUnavailable', 'available', 'require_torch', 'default_cache_dir',
    'height_grid', 'shadow_pair', 'make_pairs', 'train', 'load_weights',
    'denoise_shadow', 'stats',
]

SUN = (0.42, 0.78, 0.30)
_STATS = fresh_ledger(psnr_noisy=0.0, psnr_denoised=0.0, iou_noisy=0.0,
                      iou_denoised=0.0, maps=0)


def _unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


def height_grid(size=48, seed=1, extent=64.0):
    """程序化地形高度网格（确定性，供射线步进双线性采样）。"""
    hs = np.empty((size, size), dtype=np.float32)
    for y in range(size):
        wz = (y / max(1, size - 1) - 0.5) * extent
        for x in range(size):
            wx = (x / max(1, size - 1) - 0.5) * extent
            hs[y, x] = height_at(wx, wz, seed)
    return hs


def _sample(hs, u, v):
    """hs 的双线性采样；u/v 为 [0, size-1] 的连续格坐标。"""
    h, w = hs.shape
    u = min(max(u, 0.0), w - 1.0)
    v = min(max(v, 0.0), h - 1.0)
    x0, y0 = min(int(u), w - 2), min(int(v), h - 2)
    fx, fy = u - x0, v - y0
    return (hs[y0, x0] * (1 - fx) * (1 - fy)
            + hs[y0, x0 + 1] * fx * (1 - fy)
            + hs[y0 + 1, x0] * (1 - fx) * fy
            + hs[y0 + 1, x0 + 1] * fx * fy)


def shadow_pair(size=48, seed=1, extent=64.0, rays=6, steps=28,
                max_dist=36.0, sun=SUN):
    """返回 ``(clean_soft, noisy_hard)`` 两张 float32 [size,size] 阴影图。"""
    hs = height_grid(size, seed, extent)
    sx, sy, sz = _unit(sun)
    clean = np.zeros((size, size), dtype=np.float32)
    noisy = np.zeros((size, size), dtype=np.float32)
    tstep = max_dist / steps
    for y in range(size):
        wz = (y / max(1, size - 1) - 0.5) * extent
        for x in range(size):
            wx = (x / max(1, size - 1) - 0.5) * extent
            h0 = float(hs[y, x]) + 0.25
            hit_sum = 0.0
            first = 0.0
            for r in range(rays):
                # 确定性抖动：不同射线在太阳方向附近散开，形成软阴影。
                a = r * 2.399963 + x * 0.37 + y * 0.23 + seed * 0.11
                dx, dz = 0.10 * math.cos(a), 0.10 * math.sin(a)
                dx_, dy_, dz_ = _unit((sx + dx, sy, sz + dz))
                hit = 0.0
                for k in range(1, steps + 1):
                    t = k * tstep
                    u = ((wx + dx_ * t) / extent + 0.5) * (size - 1)
                    v = ((wz + dz_ * t) / extent + 0.5) * (size - 1)
                    if _sample(hs, u, v) > h0 + dy_ * t:
                        hit = 1.0
                        break
                if r == 0:
                    first = hit
                hit_sum += hit
            clean[y, x] = hit_sum / rays
            noisy[y, x] = first
    return clean, noisy


def make_pairs(maps=12, size=48, seed=7, **kw):
    xs, ys = [], []
    for i in range(maps):
        clean, noisy = shadow_pair(size=size, seed=seed + i, **kw)
        xs.append(noisy[None, :, :])
        ys.append(clean[None, :, :])
    return np.stack(xs), np.stack(ys)


def _psnr(a, b):
    mse = float(((a - b) ** 2).mean())
    return 99.0 if mse <= 1e-12 else 10.0 * float(np.log10(1.0 / mse))


def _iou(a, b):
    pa, pb = a >= 0.5, b >= 0.5
    inter = float((pa & pb).sum())
    union = float((pa | pb).sum())
    return 1.0 if union == 0 else inter / union


def train(maps=12, size=48, steps=800, batch=4, lr=1e-3,
          device='cpu', seed=7, out=None):
    """程序化地形自监督训练单通道阴影降噪网络。"""
    tor = require_torch()
    from .neural_denoise import TinyDnCNN
    tor.manual_seed(seed)
    t0 = time.perf_counter()
    n_val = max(2, maps // 5)
    n_train = max(1, maps - n_val)
    x, y = make_pairs(maps=n_train, size=size, seed=seed)
    vx, vy = make_pairs(maps=n_val, size=size, seed=seed + 100000)
    xt = tor.from_numpy(x).to(device)
    yt = tor.from_numpy(y).to(device)
    model = TinyDnCNN(hidden=24, channels=1).to(device)
    opt = tor.optim.Adam(model.parameters(), lr=lr)
    n = xt.shape[0]
    idx = list(range(n))
    rng = random.Random(seed + 1)
    last = 0.0
    for _ in range(steps):
        rng.shuffle(idx)
        take = idx[:min(batch, n)]
        loss = tor.zeros((), device=device)
        for k in take:
            pred = model(xt[k:k + 1])
            loss = loss + F.mse_loss(pred, yt[k:k + 1])
        loss = loss / max(1, len(take))
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        last = float(loss.detach())
    with tor.inference_mode():
        pred = model(tor.from_numpy(vx).to(device)).clamp(0, 1).cpu().numpy()
    psnr_n = _psnr(vx, vy)
    psnr_d = _psnr(pred, vy)
    iou_n = _iou(vx, vy)
    iou_d = _iou(pred, vy)
    payload = {'state_dict': model.state_dict(), 'size': size, 'seed': seed}
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        tor.save(payload, out)
    _STATS.update({
        'calls': _STATS['calls'] + 1,
        'last_ms': (time.perf_counter() - t0) * 1000.0,
        'device': str(device),
        'params': sum(p.numel() for p in model.parameters()),
        'train_steps': steps,
        'train_loss': last,
        'psnr_noisy': psnr_n,
        'psnr_denoised': psnr_d,
        'iou_noisy': iou_n,
        'iou_denoised': iou_d,
        'maps': maps,
        'train_maps': n_train,
        'val_maps': n_val,
    })
    return stats()


def load_weights(path):
    if not path or not os.path.isfile(path):
        return None
    tor = require_torch()
    from .neural_denoise import TinyDnCNN
    payload = tor.load(path, map_location='cpu', weights_only=False)
    model = TinyDnCNN(hidden=24, channels=1)
    model.load_state_dict(payload['state_dict'])
    model.eval()
    return model


def denoise_shadow(mask, weights=None):
    """单通道阴影图（float [0,1]）→ 去噪图；返回 ``(array, stats_copy)``。"""
    tor = require_torch()
    t0 = time.perf_counter()
    m = np.asarray(mask, dtype=np.float32)
    x = tor.from_numpy(m[None, None, :, :].copy())
    model = load_weights(weights) if weights else None
    if model is None:
        from .neural_denoise import TinyDnCNN
        model = TinyDnCNN(hidden=24, channels=1).eval()
    with tor.inference_mode():
        y = model(x).squeeze().clamp(0, 1).cpu().numpy()
    return y, bump(_STATS, t0)


def stats():
    return dict(_STATS)
