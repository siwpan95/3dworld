# -*- coding: utf-8 -*-
"""声明式成片剪辑测试套件 —— `world3d/presentation/film.py`。

运行::

    python -m tests.test_film

盯住四件"看起来对其实错"的事：

1. ``film_from_plan`` 的 ``at`` 必须由前一项累计得到，不是全 0；
2. ``to_html`` 必须**逐字节确定**（没有时间戳 / 绝对路径），否则成片不可复现；
3. 人工 ``overrides`` 只按 id 套到目标剪辑，悬空 id 必须响亮报错；
4. 同一轨道内重叠剪辑必须被拒绝——那是"看见两套画面"却查不出原因的经典坑。
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.presentation.film import (          # noqa: E402
    Clip, Film, film_from_plan, load_overrides, write_film,
)

PLAN = [
    {'name': 'main_48s', 'file': 'recordings/main_48s.mp4', 'duration': 2.0},
    {'name': 'tunnel', 'file': 'recordings/tunnel.mp4', 'duration': 3.0},
    {'name': '最后一段', 'file': 'recordings/last.mp4', 'duration': 1.0},
]


def test_plan_cumulative_at():
    film = film_from_plan(PLAN, stage=(1280, 720))
    track = film.tracks[0]
    assert [c.at for c in track] == [0.0, 2.0, 5.0]
    assert [c.duration for c in track] == [2.0, 3.0, 1.0]
    assert film.duration == 6.0
    assert film.width == 1280 and film.height == 720
    assert track[2].id == 'clip-0002'  # 中文名 slug 退化，编号仍稳定


def test_html_deterministic():
    film = film_from_plan(PLAN)
    a, b = film.to_html(), film.to_html()
    assert a == b
    assert 'name="viewport" content="width=1920, height=1080"' in a
    assert 'src="recordings/main_48s.mp4#t=0,2.000" at="0.000"' in a
    assert 'src="recordings/tunnel.mp4#t=0,3.000" at="2.000"' in a
    assert a.count('<video id=') == 3


def test_overrides_only_target_and_escape():
    film = film_from_plan(PLAN)
    target = film.tracks[0][1].id
    html = film.to_html({target: {
        'text': '<脚本>', 'style': {'color': '#ff0000'}, 't': [0, -1],
    }})
    lines = html.split('\n')
    edited = [s for s in lines if target in s][0]
    plain = [s for s in lines if 'clip-0000-main_48s' in s][0]
    assert ' overrides=' in edited
    assert '&lt;脚本&gt;' in edited
    assert '&quot;color&quot;:&quot;#ff0000&quot;' in edited
    assert ' overrides=' not in plain


def test_dangling_override_fails_loudly():
    film = film_from_plan(PLAN)
    try:
        film.to_html({'clip-9999-nope': {'text': 'x'}})
    except ValueError as exc:
        assert 'clip-9999-nope' in str(exc)
    else:
        raise AssertionError('悬空 override 没有报错')


def test_overlap_rejected():
    a = Clip(id='a', src='a.mp4', at=0, duration=5)
    b = Clip(id='b', src='b.mp4', at=4, duration=3)
    try:
        Film(tracks=((a, b),))
    except ValueError as exc:
        assert '重叠' in str(exc)
    else:
        raise AssertionError('重叠剪辑没有报错')


def test_duplicate_id_and_bad_kind():
    a = Clip(id='a', src='a.mp4', at=0, duration=1)
    same_id = Clip(id='a', src='other.mp4', at=2, duration=1)
    try:
        Film(tracks=((a, same_id),))
    except ValueError as exc:
        assert '重复剪辑 id' in str(exc)
    else:
        raise AssertionError('重复 id 没有报错')
    try:
        Clip(id='x', src='x.mp4', at=0, duration=1, kind='canvas')
    except ValueError as exc:
        assert '未知剪辑类型' in str(exc)
    else:
        raise AssertionError('非法 kind 没有报错')


def test_load_overrides_validation():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / 'overrides.json'
        p.write_text(json.dumps({
            'version': 1,
            'edits': [{'id': 'a', 'text': '标题'}, {'id': 'b', 'style': {'color': '#0f0'}}],
        }), encoding='utf-8')
        ov = load_overrides(p)
        assert list(ov) == ['a', 'b']
        p.write_text('{"version":2,"edits":[]}', encoding='utf-8')
        try:
            load_overrides(p)
        except ValueError as exc:
            assert 'version' in str(exc)
        else:
            raise AssertionError('错误版本没有报错')


def test_write_film_creates_parent_and_roundtrips():
    with tempfile.TemporaryDirectory() as d:
        target = Path(d) / 'nested' / 'film.html'
        film = film_from_plan(PLAN[:2], title='成片')
        p = write_film(film, target)
        assert p.read_text(encoding='utf-8') == film.to_html()
        assert '<title>成片</title>' in p.read_text(encoding='utf-8')


tests = [
    test_plan_cumulative_at,
    test_html_deterministic,
    test_overrides_only_target_and_escape,
    test_dangling_override_fails_loudly,
    test_overlap_rejected,
    test_duplicate_id_and_bad_kind,
    test_load_overrides_validation,
    test_write_film_creates_parent_and_roundtrips,
]


def main():
    failed = []
    for fn in tests:
        try:
            fn()
            print(f'  ok: {fn.__name__}')
        except AssertionError as exc:
            failed.append((fn.__name__, exc))
            print(f'  FAIL: {exc}')
        except Exception as exc:                            # noqa: BLE001
            failed.append((fn.__name__, exc))
            print(f'  ERROR: {type(exc).__name__}: {exc}')
    print('=' * 60)
    print(f'[test_film] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for name, exc in failed:
            print(f'  - {name}: {exc}')
        print('ALL_FILM_TESTS_FAILED')
        return 1
    print('ALL_FILM_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
