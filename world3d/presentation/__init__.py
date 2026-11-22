# -*- coding: utf-8 -*-
"""表现层：把核心层与逻辑层装配成用户可见的应用。"""

from world3d.presentation.film import (  # noqa: F401  纯数据、零 GL
    Clip, Film, film_from_plan, load_overrides, write_film,
)

__all__ = ['Clip', 'Film', 'film_from_plan', 'load_overrides', 'write_film']
