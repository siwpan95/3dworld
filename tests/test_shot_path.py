# -*- coding: utf-8 -*-
"""截图落点解析测试 —— `shot_path`（两套骨架各一份，必须同语义）。

运行::

    python -m tests.test_shot_path

为什么单独钉这个
----------------
2026-11-22 实踩：演示仓 `verify_demos.py --smoke-only` 号称"只跑冒烟"，
却把仓内 `docs/*.png` 改写成"只到 1.5s 的半截基线"（同一套图混两个引擎版本）。
根因有两层：

1. `DOCS_DIR` 只定义、从不被消费 —— 模块注释承诺「`WORLD3D_DOCS_DIR` 可单独
   指定截图落点」，实际 `_capture_due()` 直接按 `PROJECT_ROOT` / `os.getcwd()` 拼；
2. 更隐蔽的是**两套骨架各自维护截图逻辑**：只修了 `DemoApp`，六个 `EngineApp`
   宿主 demo 照样污染。

所以本测试盯四件事：

* 四条分支（`docs` / `docs/...` / 其它相对 / 绝对）各自落在该落的地方；
* 设了 `WORLD3D_DOCS_DIR` 时 `docs/` 前缀被重定向，其它相对路径**不受影响**；
* `PROJECT_ROOT` 里的分隔符不影响结果（Windows 反斜杠 / POSIX 斜杠混用）；
* **两套骨架对同一输入给出同一结果**（防"改一处漏一处"的回归钉）。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine import app as engine_app          # noqa: E402
from world3d.platform import app as platform_app      # noqa: E402

_PASS = []


def _norm(p):
    """路径归一化后再比 —— `os.path.join('C:/a', 'b/c')` 会保留 `b/c` 的正斜杠，
    字符串不等但在 Windows 上是同一路径。断言必须比"同一路径"，不是"同一字符串"。"""
    return os.path.normcase(os.path.normpath(str(p)))


def check(name, fn):
    fn()
    _PASS.append(name)
    print(f'  ok: {name}')


def _with_roots(module, root, docs):
    """临时改模块级落点常量（`shot_path` 读的就是它们），返回还原函数。"""
    old = (module.PROJECT_ROOT, module.DOCS_DIR)
    module.PROJECT_ROOT, module.DOCS_DIR = root, docs
    return lambda: setattr(module, 'PROJECT_ROOT', old[0]) or \
        setattr(module, 'DOCS_DIR', old[1])


def _exercise(module, label):
    """对一套骨架跑全部断言。"""
    tmp = tempfile.mkdtemp(prefix='shotpath-')
    root = os.path.join(tmp, 'proj')
    docs = os.path.join(root, 'docs')
    iso = os.path.join(tmp, 'baseline')

    restore = _with_roots(module, root, docs)
    try:
        # ① 默认：docs/ 前缀落在 <PROJECT_ROOT>/docs/
        assert _norm(module.shot_path('docs/a.png')) == _norm(os.path.join(docs, 'a.png')), \
            f'{label}: docs/ 前缀应落到 <root>/docs'
        # ② 裸 'docs'（无子路径）→ docs 目录本身
        assert _norm(module.shot_path('docs')) == _norm(docs), \
            f'{label}: 裸 docs 应等于 DOCS_DIR'
        # ③ 其它相对路径不受 docs 重定向影响
        assert _norm(module.shot_path('configs/cordis.td.yml')) == \
            _norm(os.path.join(root, 'configs', 'cordis.td.yml')), \
            f'{label}: 非 docs/ 前缀不该被重定向'
        # ④ 绝对路径原样返回（调用方自便）
        abs_p = os.path.join(tmp, 'elsewhere', 'b.png')
        assert module.shot_path(abs_p) == abs_p, f'{label}: 绝对路径必须原样返回'

        # ⑤ 重定向：docs/ → WORLD3D_DOCS_DIR
        module.DOCS_DIR = iso
        assert _norm(module.shot_path('docs/a.png')) == _norm(os.path.join(iso, 'a.png')), \
            f'{label}: 设了 DOCS_DIR 后 docs/ 必须改指它'
        assert _norm(module.shot_path('configs/x.yml')) == \
            _norm(os.path.join(root, 'configs', 'x.yml')), \
            f'{label}: 重定向只该影响 docs/ 前缀'

        # ⑥ Windows 反斜杠写法同样识别（SHOTS 里可能混用分隔符）
        assert _norm(module.shot_path(r'docs\a.png')) == _norm(os.path.join(iso, 'a.png')), \
            f'{label}: 反斜杠形式的 docs\\ 前缀也要识别'
    finally:
        restore()


def test_both_skeletons_same_semantics():
    """两套骨架必须同语义 —— 这是本次最容易漏的地方。"""
    _exercise(platform_app, 'DemoApp')
    _exercise(engine_app, 'EngineApp')

    # 把两边常量对齐后，逐项比对返回值（防止各自实现漂移）
    tmp = tempfile.mkdtemp(prefix='shotpath-parity-')
    root = os.path.join(tmp, 'proj')
    docs = os.path.join(tmp, 'docs')
    r1 = _with_roots(platform_app, root, docs)
    r2 = _with_roots(engine_app, root, docs)
    try:
        for rel in ('docs/a.png', 'docs', 'configs/x.yml',
                    os.path.join(tmp, 'abs.png'), r'docs\b.png'):
            a = platform_app.shot_path(rel)
            b = engine_app.shot_path(rel)
            assert _norm(a) == _norm(b), \
                f'两套骨架对 {rel!r} 结果不一致: {a!r} vs {b!r}'
    finally:
        r1()
        r2()


def test_public_surface():
    """`shot_path` 必须进公共面（演示仓/消费方按 `from ... import` 用它）。"""
    assert 'shot_path' in platform_app.__all__, 'platform.app.__all__ 缺 shot_path'
    assert 'shot_path' in engine_app.__all__, 'engine.app.__all__ 缺 shot_path'


def main():
    print('test_shot_path')
    check('两套骨架同语义 + 四条分支 + 重定向', test_both_skeletons_same_semantics)
    check('公共面导出', test_public_surface)
    print(f'ALL_SHOT_PATH_TESTS_PASSED ({len(_PASS)} 项)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
