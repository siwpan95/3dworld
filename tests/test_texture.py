# -*- coding: utf-8 -*-
"""贴图管线测试套件 —— `world3d/engine/texture.py`（纯 CPU 部分）。

运行::

    python -m tests.test_texture

盯住五件"看起来对但会静默错"的事（每一条都是手册里的高频事故）：

1. **颜色空间**：sRGB 传输函数用精确分段式而不是 2.2 近似；线性数据误标
   sRGB 会把 0.5 变成约 0.21（粗糙度塌掉），所以 role→颜色空间的判定必须钉死。
2. **通道打包**：ORM ↔ Mask Map 往返必须无损——通道错一位，粗糙度和金属度
   就会互换着渲染，而画面"看起来还是材质"。
3. **法线约定**：翻 G 两次回到原图；`scale` 必须**先缩放 XY 再归一化**。
4. **BC5 语义**：Z 由 `sqrt(1−x²−y²)` 重建，XY 原样保留。
5. **账务**：mip 链 4/3 倍数、BCn 块字节（8/16）、ASTC 恒 16 B/块、
   纹素密度与 padding 公式——这些数字错了，显存估算和贴图规格就全错。
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine import texture as T                     # noqa: E402


def test_srgb_transfer():
    """sRGB 精确分段：已知点 + 往返 + 与 2.2 近似的差异方向。"""
    assert abs(T.srgb_to_linear(0.5) - 0.2140411) < 1e-6, \
        f'sRGB 0.5 应解码为 0.2140，得到 {T.srgb_to_linear(0.5)}'
    assert abs(T.srgb_to_linear(0.04045) - 0.04045 / 12.92) < 1e-12, '线性段边界错'
    for v in (0.0, 0.02, 0.1, 0.5, 0.9, 1.0):
        rt = T.linear_to_srgb(T.srgb_to_linear(v))
        assert abs(rt - v) < 1e-9, f'sRGB 往返漂移: {v} -> {rt}'
    # 2.2 近似在暗部偏差明显（用来说明为什么不用它）
    approx = 0.5 ** 2.2
    assert abs(approx - T.srgb_to_linear(0.5)) > 1e-3, '近似与精确式应当可区分'
    print(f'  ok: sRGB 精确式 0.5→{T.srgb_to_linear(0.5):.6f}'
          f'（2.2 近似 {approx:.6f}）/ 往返 6 点')


def test_role_color_space():
    """槽位 → 颜色空间：base/emissive 走 sRGB，数据图走线性。"""
    for role in ('base', 'basecolor', 'albedo', 'emissive', 'BaseColor'):
        assert T.role_is_srgb(role), f'{role} 应按 sRGB 上传'
    for role in ('normal', 'mr', 'metallicroughness', 'orm', 'mask',
                 'occlusion', 'ao', 'roughness', 'metallic'):
        assert not T.role_is_srgb(role), f'{role} 应按线性上传'
    assert not T.role_is_srgb('unknown_role'), '未知槽位默认线性（数据图更危险）'
    print('  ok: 颜色空间分类 5 sRGB / 9 线性 / 未知→线性')


def test_pack_layouts_roundtrip():
    """ORM → Mask Map → ORM 语义无损；通道位置逐项断言。"""
    # 像素：R=200 AO, G=100 rough, B=30 metal
    px = bytes((200, 100, 30, 255))
    d = T.unpack_packed(px, 'orm')
    assert abs(d['ao'] - 200 / 255) < 1e-9
    assert abs(d['roughness'] - 100 / 255) < 1e-9
    assert abs(d['metallic'] - 30 / 255) < 1e-9
    mask = T.convert_packed(px, 'orm', 'maskmap')
    r, g, b, a = mask[0], mask[1], mask[2], mask[3]
    assert (r, g) == (30, 200), f'Mask Map 应为 R=Metal G=AO，得到 {(r, g)}'
    assert a == 255 - 100, f'Smoothness 应为 1-Roughness，得到 {a}'
    back = T.convert_packed(mask, 'maskmap', 'orm')
    assert tuple(back[:3]) == (200, 100, 30), f'往返应无损，得到 {tuple(back[:3])}'
    # glTF MR → ORM 是同排布，恒等
    assert T.convert_packed(px, 'gltf_mr', 'orm') == px
    print('  ok: ORM↔MaskMap 往返无损 + glTF MR 同排布 + 通道位置逐项')


def test_flip_green_and_normal():
    """翻 G 两次 = 原图；scale 先缩放后归一化；Z 由 XY 重建。"""
    px = bytes((10, 200, 30, 255, 128, 128, 255, 255))
    once = T.flip_green(px)
    assert once[0] == 10 and once[2] == 30 and once[3] == 255, '只翻 G，不许动别的通道'
    assert once[1] == 55, f'200 翻转为 55，得到 {once[1]}'
    assert T.flip_green(once) == px, '翻两次应回到原图'
    # scale=2：XY 变大、Z 相对变小（取**有斜度**的法线；单位法线缩 XY 后
    # 归一化结果不变，用它测不出问题——第一版测试就写错在这个点上）
    tilted = bytes((200, 128, 255, 255))
    n0 = T.renormalize_normal(tilted, 1.0)
    n2 = T.renormalize_normal(tilted, 2.0)
    assert n2[0] > n0[0], f'scale 放大后 X 编码应变大: {n2[0]} vs {n0[0]}'
    assert n2[2] < n0[2], f'scale 放大后 Z 编码应变小: {n2[2]} vs {n0[2]}'
    # 重建 Z：x=1,y=0 → z=0 → B=128；x=y=0 → z=1 → B=255
    rz = T.reconstruct_normal_z(bytes((255, 128, 0, 255, 128, 128, 0, 255)))
    assert rz[2] == 128, f'x=1 时 z 应为 0（B=128），得到 {rz[2]}'
    assert rz[6] == 255, f'x=y=0 时 z 应为 1（B=255），得到 {rz[6]}'
    assert rz[0] == 255 and rz[1] == 128, 'XY 必须原样保留'
    print('  ok: 翻 G 两次回原 / scale 先缩放后归一化 / BC5 式 Z 重建')


def test_mip_and_bc_accounting():
    """mip 级数、4/3 倍数、BCn 块字节、ASTC 16 B/块。"""
    assert T.mip_levels(1024, 1024) == 11, f'1024² 应有 11 级'
    assert T.mip_levels(1, 1) == 1
    assert T.mip_levels(1024, 512) == 11
    assert abs(T.mip_chain_factor() - 4 / 3) < 1e-12
    assert T.bc_bytes(1024, 1024, 'bc1') == 1024 * 1024 // 2, 'BC1 8B/块 = 0.5 B/px'
    assert T.bc_bytes(1024, 1024, 'bc7') == 1024 * 1024, 'BC7 16B/块 = 1 B/px'
    assert T.bc_bytes(4, 4, 'bc5') == 16, '单块 4×4 的 BC5 = 16 B'
    # 非 4 对齐：向上取整块
    assert T.bc_bytes(5, 5, 'bc1') == 4 * 8, '5×5 需要 2×2 块'
    assert T.astc_bytes(1024, 1024, 4, 4) == 1024 * 1024, 'ASTC 4×4 = 8 bpp'
    est = T.estimate_bytes(2048, 2048, 'bc7')
    assert abs(est / 1e6 - 5.59) < 0.05, f'2048² BC7 含 mip ≈5.59 MB，得到 {est/1e6:.2f}'
    big = T.estimate_bytes(4096, 4096, 'bc7')
    assert abs(big / 1e6 - 22.37) < 0.2, f'4096² BC7 含 mip ≈22.4 MB，得到 {big/1e6:.2f}'
    print(f'  ok: mip 11 级 / 4/3 倍数 / BC1·BC5·BC7 块字节 / ASTC bpp'
          f' / 2048²BC7={est/1e6:.2f}MB 4096²BC7={big/1e6:.1f}MB')


def test_texel_density_padding_stretch():
    """纹素密度、padding 公式、UV 拉伸比。"""
    assert T.texel_density(1024, 1.0) == 1024.0
    assert T.texel_density(1024, 0.5) == 2048.0, '0.5m 用 1024² 满 UV = 2048 px/m'
    assert T.texel_density(1024, 1.0, uv_ratio=0.5) == 2048.0
    table = {2048: 16, 1024: 8, 512: 4, 256: 2, 128: 2, 64: 2}
    for res, want in table.items():
        got = T.padding_px(res)
        assert got == want, f'{res}² 的 padding 应为 {want}px，得到 {got}'
    assert T.stretch_ratio((1.0, 2.0, 2.0), (1.0, 1.0, 2.0)) == 2.0
    assert abs(T.stretch_ratio((1.0, 1.0, 1.0), (1.0, 1.0, 1.0)) - 1.0) < 1e-12
    print('  ok: 纹素密度 3 例 / padding 6 档 / 拉伸比 2 例')


def main() -> int:
    tests = [
        ('test_srgb_transfer', test_srgb_transfer),
        ('test_role_color_space', test_role_color_space),
        ('test_pack_layouts_roundtrip', test_pack_layouts_roundtrip),
        ('test_flip_green_and_normal', test_flip_green_and_normal),
        ('test_mip_and_bc_accounting', test_mip_and_bc_accounting),
        ('test_texel_density_padding_stretch', test_texel_density_padding_stretch),
    ]
    failed = []
    for name, fn in tests:
        try:
            print(name)
            fn()
            print(f'  ok: {name}')
        except AssertionError as exc:
            failed.append((name, exc))
            print(f'  FAIL: {exc}')
        except Exception as exc:                            # noqa: BLE001
            failed.append((name, exc))
            print(f'  ERROR: {type(exc).__name__}: {exc}')
    print('=' * 60)
    print(f'[test_texture] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, exc in failed:
            print(f'  - {n}: {exc}')
        print('ALL_TEXTURE_TESTS_FAILED')
        return 1
    print('ALL_TEXTURE_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
