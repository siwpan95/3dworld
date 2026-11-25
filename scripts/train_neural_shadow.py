# -*- coding: utf-8 -*-
"""神经阴影降噪：程序化地形自监督训练 + 留出验证 PSNR/IoU（weak: torch）。

本机示例（独立 venv，torch 在 venv 里）::

    PYTHONPATH="D:/projects/repos/3dworld" \
      E:/venvs/3dworld-neural/Scripts/python.exe scripts/train_neural_shadow.py \
      --out E:/torch_home/world3d/neural_shadow_terrain.pt

干净目标是多射线软阴影，噪声输入是单射线硬阴影；地形来自 logic.terrain，
不读外部阴影图。
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from world3d.engine import neural_shadow as ns  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--maps', type=int, default=24)
    ap.add_argument('--size', type=int, default=48)
    ap.add_argument('--steps', type=int, default=1500)
    ap.add_argument('--batch', type=int, default=4)
    ap.add_argument('--lr', type=float, default=8e-4)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--device', default='cpu')
    ap.add_argument('--out', default=None, help='权重输出路径（不入库）')
    args = ap.parse_args(argv)

    out = args.out or os.path.join(ns.default_cache_dir(),
                                   'neural_shadow_terrain.pt')
    st = ns.train(maps=args.maps, size=args.size, steps=args.steps,
                  batch=args.batch, lr=args.lr, device=args.device,
                  seed=args.seed, out=out)
    gain = st['psnr_denoised'] - st['psnr_noisy']
    print('[neural_shadow] weights:', out)
    print('[neural_shadow] val PSNR noisy=%.4f denoised=%.4f gain=%+.4f dB' %
          (st['psnr_noisy'], st['psnr_denoised'], gain))
    print('[neural_shadow] IoU noisy=%.4f denoised=%.4f' %
          (st['iou_noisy'], st['iou_denoised']))
    print('[neural_shadow] maps=%d (train=%d val=%d) steps=%d params=%d ms=%.1f' %
          (st['maps'], st['train_maps'], st['val_maps'], st['train_steps'],
           st['params'], st['last_ms']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
