# -*- coding: utf-8 -*-
"""FXAA 端到端测试：必须**真的把边缘摊开**，不能只是"着色器编译通过"。

判据（都可量化，不看图）：
- 硬边图的"相邻像素最大亮度跳变"在开 FXAA 之后**下降**；
- 处于中间灰的像素数在开 FXAA 之后**增加**（边缘被摊到 2~3 像素）；
- 远离边缘的平坦区域**逐字节不变**（FXAA 不该动平面）。

另有一条无 GL 的静态断言：默认必须关闭 FXAA —— 否则所有既有截图/基线会悄悄漂移。
"""
from __future__ import annotations

import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np

W = H = 128


def _luma(rgb):
    return (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])


def _read_screen():
    from pyglet.gl import (GL_RGBA, GL_UNSIGNED_BYTE, glReadPixels)
    row = W * 4
    buf = (ctypes.c_ubyte * (row * H))()
    glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, buf)
    arr = np.frombuffer(bytes(buf), dtype=np.uint8).reshape(H, W, 4)
    return arr[::-1]          # glReadPixels 原点在左下，翻成顶行起始


def _scene_texture():
    """对角线硬边（FXAA 的典型目标；横竖边也能测，但对角更能体现方向估计）。"""
    img = np.zeros((H, W, 4), dtype=np.uint8)
    yy, xx = np.mgrid[0:H, 0:W]
    edge = xx > yy
    img[edge] = (255, 255, 255, 255)
    img[~edge] = (0, 0, 0, 255)
    return img


def test_fxaa_defaults_off():
    from world3d.engine.postfx import PostSettings
    s = PostSettings()
    assert s.fxaa_enabled is False, 'FXAA 默认必须关（否则既有截图基线全线漂移）'
    assert 0.0 < s.fxaa_threshold < 0.2, s.fxaa_threshold
    s.toggle('fxaa')
    assert s.fxaa_enabled is True, 'toggle 应能打开 fxaa'
    s.toggle('fxaa')
    assert s.fxaa_enabled is False


def test_fxaa_is_registered_as_shader():
    from world3d.engine import shaders
    assert 'fxaa' in shaders.SOURCES, 'FXAA 未注册进 SOURCES（test_shaders 就不会编译它）'
    frag = shaders.SOURCES['fxaa'][1]
    assert frag.lstrip().startswith('#version 330'), '片元着色器首行必须是 #version'
    for token in ('uTex', 'uTexel', 'uThreshold'):
        assert token in frag, f'缺少 uniform {token}'


def _composite_once(fxaa: bool):
    from pyglet.gl import GL_UNSIGNED_BYTE
    from pyglet.image import ImageData

    from world3d.engine.postfx import PostChain, PostSettings

    win = _win()
    win.switch_to()
    img = _scene_texture()
    data = img.tobytes()
    tex = ImageData(W, H, 'RGBA', data, W * 4).get_texture()
    tex.min_filter = tex.mag_filter = 0x2600  # GL_NEAREST，避免采样插值掩盖问题

    s = PostSettings()
    s.fxaa_enabled = fxaa
    s.vignette = 0.0
    s.exposure = 1.0
    s.debug = 0
    chain = PostChain(W, H, settings=s)
    chain.composite(tex, W, H)
    return _read_screen()


_WIN = None


def _win():
    global _WIN
    if _WIN is None:
        from tests._glctx import gl_window
        _WIN = gl_window(W, H)
    return _WIN


def test_fxaa_softens_edge_and_keeps_flat_areas():
    try:
        from tests._glctx import NoGL                       # noqa: F401
        _win()
    except Exception as e:                                  # noqa: BLE001
        print(f'  SKIP: 无可用 GL（{e}）')
        return

    off = _composite_once(False)
    on = _composite_once(True)

    l_off, l_on = _luma(off.astype(float)), _luma(on.astype(float))

    # 1) 最大相邻跳变下降：边缘被摊开
    step_off = float(np.abs(np.diff(l_off, axis=1)).max())
    step_on = float(np.abs(np.diff(l_on, axis=1)).max())
    assert step_on < step_off * 0.95, (
        f'FXAA 没有摊开边缘：跳变 {step_off:.1f} -> {step_on:.1f}')

    # 2) 中间灰像素变多
    def mid_count(l):
        return int(((l > 20) & (l < 110)).sum())
    assert mid_count(l_on) > mid_count(l_off), (
        f'中间灰像素没增加：{mid_count(l_off)} -> {mid_count(l_on)}')

    # 3) 平坦区域必须不变：取"4 邻域亮度完全相同"的像素集合——
    #    这正对 FXAA 的早退条件（对比度不足就原样输出），且与图形朝向无关。
    #    （先前用"四角"当平坦区，结果对角线在两个坐标系里翻转后正好穿过角落，
    #      断言假失败——判据要跟着不变量走，不跟着几何摆放走。）
    flat = np.ones((H, W), dtype=bool)
    for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
        flat &= np.isclose(l_off, np.roll(l_off, shift, axis=axis), atol=0.5)
    flat[:1, :] = flat[-1:, :] = False        # 边界像素受 wrap/clamp 影响，排除
    flat[:, :1] = flat[:, -1:] = False
    assert flat.sum() > 1000, f'平坦像素太少（{int(flat.sum())}），夹具选得不对'
    assert np.array_equal(off[flat], on[flat]), (
        f'FXAA 改动了 {int((off[flat] != on[flat]).any(axis=1).sum())} 个平坦像素')

    print(f'  跳变 {step_off:.1f} -> {step_on:.1f}；'
          f'中间灰 {mid_count(l_off)} -> {mid_count(l_on)}；'
          f'平坦像素 {int(flat.sum())} 个未变')


def main() -> int:
    tests = [test_fxaa_defaults_off, test_fxaa_is_registered_as_shader,
             test_fxaa_softens_edge_and_keeps_flat_areas]
    failed = []
    for t in tests:
        print(t.__name__)
        try:
            t()
            print(f'  ok: {t.__name__}')
        except Exception as e:                              # noqa: BLE001
            failed.append((t.__name__, e))
            import traceback
            traceback.print_exc()
            print(f'  FAIL: {e}')
    print('-' * 60)
    print(f'[test_postfx_fxaa] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, e in failed:
            print(f'FAILED {n}: {e}')
        return 1
    print('ALL_POSTFX_FXAA_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
