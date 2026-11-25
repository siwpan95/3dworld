# -*- coding: utf-8 -*-
"""glTF 动画播放器 —— 每个实例独立 clip 状态，不共享 ``Skin`` 的关节节点。

为什么需要它
------------
``gltfward`` 只加载一只模型，clip 状态直接写在 App 上；多只怪共用同一份
``node_map`` 会**同步摆臂**。本模块把“clip 采样 + bind 恢复 + 时间推进”
抽成纯逻辑播放器：每个实例配自己的 ``node_map``（可从同一 GLB 各自
``GLTF.load`` 一次，或以后做 skeleton-aware clone），互不影响。

不碰 GL
--------
只写 ``Node`` 的 TRS 与 ``Skin`` 的关节矩阵；网格/着色器上传由 demo 负责。
"""
from __future__ import annotations

__all__ = ['GLTFAnimator']


class GLTFAnimator:
    """一个 glTF 场景的独立动画状态（clip / 时间 / 循环 / 速度）。"""

    def __init__(self, gltf, node_map, clip=0, speed=1.0):
        self.gltf = gltf
        self.node_map = dict(node_map)
        self.clips = gltf.animations()
        self.bind = {i: (n.translation, n.rotation, n.scale)
                     for i, n in self.node_map.items()}
        self.clip_i = 0
        self.t = 0.0
        self.speed = float(speed)
        self.loop = True
        if self.clips:
            self.set_clip(clip)

    @property
    def clip_names(self):
        return [c.get('name', '') for c in self.clips]

    @property
    def clip(self):
        return self.clips[self.clip_i] if self.clips else None

    def set_clip(self, name_or_index):
        """按名字（大小写不敏感）或下标切换 clip，并恢复 bind 后采样 t=0。"""
        if not self.clips:
            return False
        idx = None
        if isinstance(name_or_index, int):
            if 0 <= name_or_index < len(self.clips):
                idx = name_or_index
        else:
            key = str(name_or_index)
            for i, c in enumerate(self.clips):
                if c.get('name') == key:
                    idx = i
                    break
            if idx is None:
                low = key.lower()
                for i, c in enumerate(self.clips):
                    if str(c.get('name', '')).lower() == low:
                        idx = i
                        break
        if idx is None:
            return False
        self.clip_i = idx
        self.t = 0.0
        self.restore_bind()
        self.apply()
        return True

    def restore_bind(self):
        for i, (t0, r0, s0) in self.bind.items():
            n = self.node_map[i]
            n.translation = t0
            n.rotation = r0
            n.scale = s0
            n.mark_dirty()

    def update(self, dt):
        c = self.clip
        if c is None:
            return
        duration = max(0.0, float(c.get('duration', 0.0)))
        if duration <= 0.0:
            return
        self.t += float(dt) * self.speed
        if self.loop:
            self.t %= duration
        else:
            self.t = min(max(self.t, 0.0), duration)
        self.apply()

    def apply(self):
        c = self.clip
        if c is None:
            return
        for ni, path, sp in c.get('channels', []):
            node = self.node_map.get(ni)
            if node is None:
                continue
            v = sp.sample(self.t)
            if path == 'rotation':
                node.set_rotation((v.w, v.x, v.y, v.z))
            elif path == 'translation':
                node.set_translation((v.x, v.y, v.z))
            elif path == 'scale':
                node.set_scale((v.x, v.y, v.z))

    def pose_matrices(self, skin):
        """当前姿态的关节矩阵（调用方先刷新场景 ``update_world``）。"""
        return skin.joint_matrices()
