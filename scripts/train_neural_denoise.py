# -*- coding: utf-8 -*-
"""程序化纹理神经降噪：自监督训练 + PSNR 对照（weak dependency: torch）。

本机示例（独立 venv，torch 装在 venv 里，不借系统 site-packages）::

    PYTHONPATH="D:/projects/repos/3dworld" \
      E:/venvs/3dworld-neural/Scripts/python.exe scripts/train_neural_denoise.py \
      --out E:/torch_home/world3d/neural_denoise_marble.pt

输入干净图来自 ``engine.proctex``，噪声由 ``add_noise`` 合成；不读外部图像。
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from world3d.engine import neural_denoise as nd  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--pattern', default='marble', choices=sorted(nd.PATTERNS))
    ap.add_argument('--size', type=int, default=96)
    ap.add_argument('--sigma', type=float, default=25.0)
    ap.add_argument('--steps', type=int, default=1500)
    ap.add_argument('--lr', type=float, default=0.002)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--device', default='cpu')
    ap.add_argument('--out', default=None, help='权重输出路径（不入库）')
    args = ap.parse_args(argv)

    out = args.out or os.path.join(nd.default_cache_dir(),
                                   f'neural_denoise_{args.pattern}.pt')
    st = nd.train(pattern=args.pattern, size=args.size, sigma=args.sigma,
                  steps=args.steps, lr=args.lr, device=args.device,
                  seed=args.seed, out=out)
    gain = st['psnr_denoised'] - st['psnr_noisy']
    print('[neural_denoise] weights:', out)
    print('[neural_denoise] PSNR noisy=%.4f denoised=%.4f gain=%+.4f dB' %
          (st['psnr_noisy'], st['psnr_denoised'], gain))
    print('[neural_denoise] steps=%d params=%d train_ms=%.1f last_loss=%.6f' %
          (st['train_steps'], st['params'], st['last_ms'], st['train_loss']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
