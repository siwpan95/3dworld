# -*- coding: utf-8 -*-
"""软件光栅化夹具测试：填充规则 / 深度 / 透视校正 / 近平面裁剪 / 确定性。

这层的价值不在"能画出三角形"，而在**边界与深度是对的**——因为它的用途是
给视觉基线当像素源。所以断言都尽量做成"精确整数相等"，而不是"看起来像"。
全部零 GL、零窗口。
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.logic.softraster import (Framebuffer, look_at, perspective,
                                      render_mesh, transform)


# ---------------------------------------------------------------- 公共夹具
W = H = 200
FOV = 90.0
NEAR, FAR = 0.1, 100.0


def _camera():
    view = look_at((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0))
    proj = perspective(FOV, W / H, NEAR, FAR)
    return proj @ view


def _quad(z, half=5.0):
    """朝 +Z 的四边形（两个三角形），返回 (positions, tris)。"""
    p = np.array([[-half, -half, z], [half, -half, z],
                  [half, half, z], [-half, half, z]], dtype=np.float64)
    return p, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)


# ---------------------------------------------------------------- 几何基础
def test_look_at_puts_target_on_negative_z():
    view = look_at((0.0, 0.0, 5.0), (0.0, 0.0, 0.0))
    p = transform(np.array([[0.0, 0.0, 0.0]]), view)[0]
    assert np.allclose(p, [0.0, 0.0, -5.0], atol=1e-9), p


def test_perspective_maps_near_far_to_ndc_edges():
    proj = perspective(90.0, 1.0, 0.5, 50.0)
    for z, want in ((-0.5, -1.0), (-50.0, 1.0)):
        v = proj @ np.array([0.0, 0.0, z, 1.0])
        assert abs(v[2] / v[3] - want) < 1e-9, (z, v[2] / v[3])


# ---------------------------------------------------------------- 填充规则
def test_quad_covers_exactly_the_projected_rect_once():
    """两个三角形拼成的四边形：共享对角线既不能有缝，也不能重复覆盖。

    精确性来自整数子像素 + top-left 规则；这条测试就是它的判据。
    相机看 z=-10、半宽 5、fov 90 → 投影矩形正好是屏幕中间 100×100（200×200 画布）。
    """
    vp = _camera()
    p, tris = _quad(-10.0)

    fb_a = Framebuffer(W, H, background=(0, 0, 0))
    render_mesh(fb_a, p, tris[:1], view_proj=vp, color=(1, 0, 0))
    fb_b = Framebuffer(W, H, background=(0, 0, 0))
    render_mesh(fb_b, p, tris[1:], view_proj=vp, color=(0, 1, 0))

    ca = fb_a.depth > 0
    cb = fb_b.depth > 0
    assert int((ca & cb).sum()) == 0, "对角线上的像素被两个三角形同时覆盖"
    assert int((ca | cb).sum()) == 10000, f"应为 100×100=10000，实际 {int((ca | cb).sum())}"

    expect = np.zeros((H, W), dtype=bool)
    expect[50:150, 50:150] = True
    assert np.array_equal(ca | cb, expect), "覆盖区域与预期矩形不一致"


def test_background_untouched_outside_geometry():
    vp = _camera()
    p, tris = _quad(-10.0, half=1.0)
    fb = Framebuffer(W, H, background=(0.25, 0.5, 0.75))
    render_mesh(fb, p, tris, view_proj=vp)
    corner = fb.color[0, 0]
    assert np.allclose(corner, [0.25, 0.5, 0.75]), corner


# ---------------------------------------------------------------- 深度
def test_depth_is_order_independent():
    """近的挡住远的：无论先画谁，结果必须一致。"""
    vp = _camera()
    p_near, t_near = _quad(-5.0, half=2.0)
    p_far, t_far = _quad(-20.0, half=4.0)

    def draw(order):
        fb = Framebuffer(W, H, background=(0, 0, 0))
        for tag in order:
            if tag == "near":
                render_mesh(fb, p_near, t_near, view_proj=vp, color=(1, 1, 1))
            else:
                render_mesh(fb, p_far, t_far, view_proj=vp, color=(0, 0, 0.2))
        return fb

    a = draw(["near", "far"])
    b = draw(["far", "near"])
    assert np.array_equal(a.to_uint8(), b.to_uint8()), "深度测试依赖了绘制顺序"
    centre = a.to_uint8()[H // 2, W // 2]
    assert centre[0] > 200, f"近处的白块应当可见，实际 {centre}"


def test_depth_buffer_holds_inverse_w():
    vp = _camera()
    p, tris = _quad(-10.0)
    fb = Framebuffer(W, H)
    render_mesh(fb, p, tris, view_proj=vp)
    d = fb.depth[H // 2, W // 2]
    assert abs(d - 1.0 / 10.0) < 1e-5, f"1/w 应为 0.1，实际 {d}"


# ---------------------------------------------------------------- 透视校正
def test_perspective_correct_uv_compresses_with_distance():
    """地板贴竖条纹：远处的条纹必须比近处密。

    屏幕空间线性插值 UV 会让条纹等距（正交的错觉），只有 ``uv/w`` 校正才会压缩。
    """
    stripe = 16
    tex = np.zeros((8, stripe * 8, 3), dtype=np.float32)
    for i in range(stripe):
        if i % 2 == 0:
            tex[:, i * 8:(i + 1) * 8] = 1.0

    # 地板：z 从 -4 到 -40，x 从 -10 到 10；相机在上方俯视
    p = np.array([[-10, -1, -4], [10, -1, -4], [10, -1, -40], [-10, -1, -40]],
                 dtype=np.float64)
    tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    uvs = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64)
    view = look_at((0.0, 2.0, 0.0), (0.0, -1.0, -10.0), (0.0, 1.0, 0.0))
    proj = perspective(70.0, W / H, 0.1, 100.0)

    fb = Framebuffer(W, H, background=(0, 0, 0))
    render_mesh(fb, p, tris, view_proj=proj @ view, uvs=uvs, texture=tex,
                wrap=False)

    def transitions(row):
        line = fb.color[row, :, 0]
        covered = fb.depth[row] > 0
        if covered.sum() < 10:
            return None
        b = (line > 0.5).astype(np.int8)
        return int(np.count_nonzero(np.diff(b[covered])))

    rows = [r for r in range(H) if fb.depth[r].sum() > 0]
    assert len(rows) > 40, f"地板覆盖行数太少：{len(rows)}"
    near_row, far_row = rows[-1], rows[0]
    n_near, n_far = transitions(near_row), transitions(far_row)
    assert n_near is not None and n_far is not None
    assert n_far > n_near, (
        f"远处的条纹应更密（透视压缩），近 {n_near} / 远 {n_far} —— "
        f"相等说明 UV 没做透视校正")


# ---------------------------------------------------------------- 裁剪
def test_near_plane_clipping_avoids_nan():
    """三角形横跨相机平面：不裁会出现 w<=0 的除零与 NaN。"""
    p = np.array([[0.0, 0.0, 2.0], [-3.0, -3.0, -6.0], [3.0, -3.0, -6.0]],
                 dtype=np.float64)
    tris = np.array([[0, 1, 2]], dtype=np.int64)
    fb = Framebuffer(W, H)
    drawn = render_mesh(fb, p, tris, view_proj=_camera())
    assert drawn > 0, "跨近平面的三角形应当仍有一部分可见"
    assert np.isfinite(fb.color).all() and np.isfinite(fb.depth).all(), "出现 NaN/Inf"


def test_triangle_fully_behind_camera_draws_nothing():
    p = np.array([[0.0, 0.0, 3.0], [1.0, 0.0, 4.0], [0.0, 1.0, 4.0]])
    tris = np.array([[0, 1, 2]])
    fb = Framebuffer(W, H, background=(0.1, 0.1, 0.1))
    assert render_mesh(fb, p, tris, view_proj=_camera()) == 0
    assert fb.coverage() == 0


def test_degenerate_and_empty_inputs():
    vp = _camera()
    fb = Framebuffer(W, H)
    assert render_mesh(fb, np.zeros((3, 3)), np.zeros((0, 3), dtype=np.int64),
                       view_proj=vp) == 0
    # 共线三角形
    p = np.array([[-1.0, 0.0, -5.0], [0.0, 0.0, -5.0], [1.0, 0.0, -5.0]])
    assert render_mesh(fb, p, np.array([[0, 1, 2]]), view_proj=vp) == 0


# ---------------------------------------------------------------- 确定性
# ---------------------------------------------------------------- 预算（D1）
def test_budget_rejects_too_many_triangles():
    """「不是渲染后端」的可执行形态：超预算直接抛，而不是让人等 30 秒。"""
    from world3d.logic.softraster import (MAX_TRIANGLES, SoftRasterBudgetError)

    fb = Framebuffer(64, 64)
    pos = np.zeros((8, 3))
    tris = np.zeros((MAX_TRIANGLES + 1, 3), dtype=np.int64)
    try:
        render_mesh(fb, pos, tris, view_proj=_camera())
    except SoftRasterBudgetError as exc:
        assert '渲染后端' in str(exc) or 'GPU 路径' in str(exc), exc
    else:
        raise AssertionError(f'{MAX_TRIANGLES + 1} 个三角面应触发预算错误')


def test_budget_rejects_oversized_framebuffer():
    from world3d.logic.softraster import MAX_PIXELS, SoftRasterBudgetError

    fb = Framebuffer(MAX_PIXELS // 1080 + 1, 1080)     # 刚超过上限一行像素
    try:
        render_mesh(fb, np.zeros((3, 3)), np.zeros((1, 3), dtype=np.int64),
                    view_proj=_camera())
    except SoftRasterBudgetError as exc:
        assert '帧缓冲' in str(exc), exc
    else:
        raise AssertionError('超尺寸帧缓冲应触发预算错误')


def test_budget_allows_fixture_scale():
    """夹具规模（200 三角面 / 320x240）必须放行，否则这道闸门就是纯找麻烦。"""
    n = 10
    xs, zs = np.meshgrid(np.linspace(-3, 3, n + 1), np.linspace(-3, 3, n + 1))
    pos = np.stack([xs.ravel(), np.zeros((n + 1) ** 2), zs.ravel()], axis=1)
    tris = []
    for i in range(n):
        for j in range(n):
            a = i * (n + 1) + j
            tris.append((a, a + 1, a + n + 2))
            tris.append((a, a + n + 2, a + n + 1))
    fb = Framebuffer(320, 240)
    view = look_at((0.0, 5.0, 7.0), (0.0, 0.0, 0.0))
    vp = perspective(50.0, 320 / 240, 0.1, 100.0) @ view
    drawn = render_mesh(fb, pos, np.array(tris, dtype=np.int64), view_proj=vp)
    assert drawn > 0 and fb.coverage() > 0


def test_budget_can_be_bypassed_explicitly():
    """真有正当需求时显式关掉预算——但必须写出来，不能默默超。"""
    fb = Framebuffer(1921, 1080)
    p, tris = _quad(-10.0, half=1.0)
    render_mesh(fb, p, tris, view_proj=_camera(), budget=False)
    assert fb.coverage() > 0


def test_render_is_byte_deterministic():
    vp = _camera()
    p, tris = _quad(-10.0)
    light = (-0.4, -0.8, -0.45)
    a = Framebuffer(W, H)
    render_mesh(a, p, tris, view_proj=vp, light_dir=light)
    b = Framebuffer(W, H)
    render_mesh(b, p, tris[::-1], view_proj=vp, light_dir=light)
    assert np.array_equal(a.to_uint8(), b.to_uint8()), (
        "同几何不同三角形顺序渲染结果不一致（深度相同的情况下应完全一致）")
    assert a.coverage() == 10000


def test_lighting_darkens_backface_consistently():
    """双面照明下，翻转绕序不改变亮度（薄片/地形常见）。"""
    vp = _camera()
    p, tris = _quad(-10.0)
    light = (0.0, 0.0, -1.0)          # 光从相机方向照过去
    fb1 = Framebuffer(W, H)
    render_mesh(fb1, p, tris, view_proj=vp, light_dir=light)
    fb2 = Framebuffer(W, H)
    render_mesh(fb2, p, tris[:, ::-1], view_proj=vp, light_dir=light)
    assert np.array_equal(fb1.to_uint8(), fb2.to_uint8())


def main() -> int:
    tests = [
        test_look_at_puts_target_on_negative_z,
        test_perspective_maps_near_far_to_ndc_edges,
        test_quad_covers_exactly_the_projected_rect_once,
        test_background_untouched_outside_geometry,
        test_depth_is_order_independent,
        test_depth_buffer_holds_inverse_w,
        test_perspective_correct_uv_compresses_with_distance,
        test_near_plane_clipping_avoids_nan,
        test_triangle_fully_behind_camera_draws_nothing,
        test_degenerate_and_empty_inputs,
        test_budget_rejects_too_many_triangles,
        test_budget_rejects_oversized_framebuffer,
        test_budget_allows_fixture_scale,
        test_budget_can_be_bypassed_explicitly,
        test_render_is_byte_deterministic,
        test_lighting_darkens_backface_consistently,
    ]
    failed = []
    for t in tests:
        print(t.__name__)
        try:
            t()
            print(f'  ok: {t.__name__}')
        except Exception as e:            # noqa: BLE001
            failed.append((t.__name__, e))
            import traceback
            traceback.print_exc()
            print(f'  FAIL: {e}')
    print('-' * 60)
    print(f'[test_softraster] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, e in failed:
            print(f'FAILED {n}: {e}')
        return 1
    print('ALL_SOFTRASTER_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
