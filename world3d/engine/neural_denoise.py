# -*- coding: utf-8 -*-
"""程序化纹理神经降噪 —— 第二个复用 ``_weak_torch`` 的可选能力。

闭环边界：**不接真实世界输入**。干净图来自 ``engine/proctex`` 的确定性生成器，
噪声由本模块合成（高斯白噪声，sigma 可调），网络学的是“引擎自己生成的纹理 +
已知合成退化”的逆映射。与摄像头/视频/照片无关。

弱依赖、权重缓存、能力账字段全部来自 ``core/_weak_torch``；torch 缺席时
模块可安全 import，调用才抛 ``NeuralUnavailable``。
"""
from __future__ import annotations

import math
import os
import time

import numpy as np

from ..core._weak_torch import (torch, nn, F, NeuralUnavailable, available,
                          require_torch, default_cache_dir, fresh_ledger, bump)
from .proctex import (make_marble, make_rust_metal, make_hex_panel,
                      make_circuit, make_brushed, make_wood_planks, make_rock)

__all__ = [
    'PATTERNS', 'NeuralUnavailable', 'available', 'require_torch',
    'default_cache_dir', 'add_noise', 'TinyDnCNN', 'train', 'load_weights',
    'denoise', 'stats',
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

_STATS = fresh_ledger(psnr_noisy=0.0, psnr_denoised=0.0, sigma=25.0)


def _rgba_array(rgba, width=None, height=None):
    a = np.frombuffer(rgba, dtype=np.uint8)
    if width is None or height is None:
        side = int(math.isqrt(len(rgba) // 4))
        width = height = side
    return a.reshape(height, width, 4)


def add_noise(rgba, sigma=25.0, seed=7):
    """干净 RGBA → 合成高斯噪声 RGBA（alpha 不动，确定性可复现）。"""
    arr = _rgba_array(rgba).astype(np.int16)
    rng = np.random.default_rng(seed)
    n = rng.normal(0.0, float(sigma), size=arr[:, :, :3].shape)
    rgb = np.clip(np.rint(arr[:, :, :3] + n), 0, 255).astype(np.uint8)
    return np.concatenate([rgb, arr[:, :, 3:4].astype(np.uint8)], axis=2).tobytes()


if torch is not None:
    class TinyDnCNN(nn.Module):
        """残差式小降噪网络（DnCNN 思路）：预测噪声，再从输入里减掉。"""

        def __init__(self, hidden=32, channels=3):
            super().__init__()
            self.channels = int(channels)
            self.body = nn.Sequential(
                nn.Conv2d(self.channels, hidden, 3, padding=1), nn.ReLU(inplace=True),
                nn.Conv2d(hidden, hidden, 3, padding=1), nn.ReLU(inplace=True),
                nn.Conv2d(hidden, self.channels, 3, padding=1),
            )

        def forward(self, x):
            return x - self.body(x)          # raw，不 clamp（见 neural_sr 的坑）
else:
    TinyDnCNN = None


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


def _tensor(rgba):
    arr = _rgba_array(rgba).astype(np.float32) / 255.0
    return torch.from_numpy(arr[:, :, :3].transpose(2, 0, 1).copy())


def train(pattern='marble', size=96, sigma=25.0, steps=3000, lr=0.002,
          device='cpu', seed=7, out=None):
    """用程序化纹理 + 合成噪声自监督训练 TinyDnCNN，返回能力账 dict。"""
    tor = require_torch()
    tor.manual_seed(seed)
    t0 = time.perf_counter()
    clean_bytes = _hr_bytes(pattern, size, seed)
    noisy_bytes = add_noise(clean_bytes, sigma=sigma, seed=seed)
    clean = _tensor(clean_bytes).to(device)
    noisy = _tensor(noisy_bytes).to(device)
    psnr_noisy = _psnr(noisy.cpu().numpy(), clean.cpu().numpy())

    model = TinyDnCNN().to(device)
    opt = tor.optim.Adam(model.parameters(), lr=lr)
    last = 0.0
    for _ in range(steps):
        opt.zero_grad(set_to_none=True)
        pred = model(noisy[None])[0]
        loss = F.mse_loss(pred, clean)
        loss.backward()
        opt.step()
        last = float(loss.detach())
    with tor.inference_mode():
        pred = model(noisy[None])[0].clamp(0, 1)
    psnr_new = _psnr(pred.cpu().numpy(), clean.cpu().numpy())

    payload = {
        'state_dict': model.state_dict(),
        'sigma': float(sigma), 'pattern': pattern, 'size': size, 'seed': seed,
    }
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        tor.save(payload, out)
    _STATS.update({
        'calls': _STATS['calls'] + 1,
        'last_ms': (time.perf_counter() - t0) * 1000.0,
        'device': str(device),
        'params': sum(p.numel() for p in model.parameters()),
        'psnr_noisy': psnr_noisy,
        'psnr_denoised': psnr_new,
        'train_steps': steps,
        'train_loss': last,
        'sigma': float(sigma),
    })
    return stats()


def load_weights(path, sigma=25.0):
    if not path or not os.path.isfile(path):
        return None
    tor = require_torch()
    payload = tor.load(path, map_location='cpu', weights_only=False)
    model = TinyDnCNN()
    model.load_state_dict(payload['state_dict'])
    model.eval()
    return model


def denoise(rgba, width=None, height=None, sigma=None, weights=None):
    """噪声 RGBA → 去噪 RGBA bytes；返回 ``(bytes, stats_copy)``。"""
    tor = require_torch()
    t0 = time.perf_counter()
    arr = _rgba_array(rgba, width, height)
    x = _tensor(rgba)
    model = load_weights(weights, sigma=sigma) if weights else None
    if model is None:
        model = TinyDnCNN().eval()
    with tor.inference_mode():
        y = model(x[None]).squeeze(0).clamp(0, 1).mul(255).round_().to(tor.uint8)
    rgb = y.permute(1, 2, 0).numpy()
    out = np.concatenate([rgb, arr[:, :, 3:4]], axis=2)
    return out.astype(np.uint8).tobytes(), bump(_STATS, t0)


def stats():
    return dict(_STATS)
