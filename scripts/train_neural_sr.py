# -*- coding: utf-8 -*-
"""程序化纹理神经超分：自监督训练 + PSNR 对照（weak dependency: torch）。

本机示例（torch 在 E:/Python314，引擎在 D:/projects/repos/3dworld）::

    PYTHONPATH="D:/projects/repos/3dworld;E:/Python314/Lib/site-packages" \
      D:/projects/repos/3dworld-demos/.venv/Scripts/python.exe \
      scripts/train_neural_sr.py --pattern marble --size 64 --steps 1500 \
      --out E:/torch_home/world3d/neural_sr_marble.pt

输入全部来自 ``world3d.engine.proctex``；不读外部图像、不下载预训练权重。
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from world3d.engine import neural_sr as ns  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--pattern', default='marble', choices=sorted(ns.PATTERNS))
    ap.add_argument('--size', type=int, default=96)
    ap.add_argument('--scale', type=int, default=2)
    ap.add_argument('--steps', type=int, default=5000)
    ap.add_argument('--lr', type=float, default=0.003)
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--device', default='cpu')
    ap.add_argument('--out', default=None, help='权重输出路径（不入库）')
    args = ap.parse_args(argv)

    out = args.out or os.path.join(ns.default_cache_dir(),
                                   f'neural_sr_{args.pattern}.pt')
    st = ns.train(pattern=args.pattern, size=args.size, scale=args.scale,
                  steps=args.steps, lr=args.lr, device=args.device,
                  seed=args.seed, out=out)
    gain = st['psnr_model'] - st['psnr_bicubic']
    print('[neural_sr] weights:', out)
    print('[neural_sr] PSNR bicubic=%.4f model=%.4f gain=%+.4f dB' %
          (st['psnr_bicubic'], st['psnr_model'], gain))
    print('[neural_sr] steps=%d params=%d train_ms=%.1f last_loss=%.6f' %
          (st['train_steps'], st['params'], st['last_ms'], st['train_loss']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
