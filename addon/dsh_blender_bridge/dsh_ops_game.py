"""游戏场景命令：地形、散布、低多边形资产、氛围预设（v0.5 花海地铁）。

v0.5 新增赛博朋克地铁场景资产：station_platform（站台/屏蔽门/发光站名牌）、
train（多节列车）、track（钢轨/轨枕/道砟）、neon_sign（霓虹灯牌）、
tunnel_arch（拱顶隧道），flower 支持 glow 发光花海，atmosphere 新增
cyberpunk / bloom_dusk 预设。组合配方见 docs/recipes.md「花海地铁」。

目标是「一句话搭一个精致的 low-poly 游戏场景」。精致感来自四件事：
变化（每棵树/每栋房子大小、色相、朝向都不同）、细节件（烟囱、窗框、
台阶、屋檐）、地面过渡（顶点色按高度+坡度平滑混合，不硬分色）、
点缀层（草丛、小花、路边石）。所有随机带 seed 可复现；颜色走有限
色板材质池，同色复用，材质数量不随散布数量爆炸。
对象按集合归类（Terrain/Buildings/Props/Vegetation/Lighting）。
"""

import math
import os
import random

import bpy  # type: ignore[import-not-found]
from mathutils import Quaternion, Vector  # type: ignore[import-not-found]

import dsh_helpers as helpers
import dsh_protocol as protocol
import dsh_registry as registry

COLLECTIONS = {
    "terrain": "Terrain",
    "building": "Buildings",
    "prop": "Props",
    "vegetation": "Vegetation",
    "lighting": "Lighting",
    "transit": "Transit",
    "architecture": "Architecture",
}

# ------------------------------------------------------------------ 色板
# 有限色板：散布几百棵树也只用这几个材质，靠组合变化出丰富感。

LEAF_GREENS = ["#2f6b33", "#3e7d3a", "#4c8f3f", "#5da24a", "#6fb356", "#87b84e"]
LEAF_AUTUMN = ["#c96a2c", "#d98a35", "#b5523c", "#e0a83e", "#a85b2a"]
LEAF_SPRING = ["#7fb069", "#a7c957", "#e8a2bf", "#f2c4ce", "#95c46a"]
TRUNKS = ["#6b4a2f", "#7a5230", "#5d4030"]
ROCKS = ["#8a8378", "#7d766c", "#99917f", "#6f6a63", "#a39a8a"]
WALLS = ["#f2e3c6", "#f6ead2", "#f3d9c8", "#e8dcc4", "#dfe8dd", "#f2d7da"]
ROOFS = ["#b5523c", "#a34a38", "#8c4a3a", "#5d6d5a", "#4a5560", "#7a4a35"]
GRASSES = ["#5da24a", "#6fb356", "#4c8f3f", "#87b84e"]
FLOWER_PETALS = ["#ff8fc7", "#f7a8d8", "#c792ff", "#ffffff", "#ff6fae",
                 "#e88bb0", "#b388eb", "#ffd6ec", "#f2c14e"]
# 赛博花海：粉/紫/白为主，发光花瓣从这组抽
FLOWER_GLOW = ["#ff6fae", "#ff8fc7", "#c792ff", "#9d7bff", "#ffffff", "#ffd6ec"]
NEON_COLORS = ["#ff4fa3", "#22d3ee", "#a78bfa", "#f472b6", "#38bdf8"]


def _hex_linear(hex_color):
    h = str(hex_color).lstrip("#")
    rgb = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) if len(h) == 6 else (0.8, 0.8, 0.8)
    return tuple(c ** 2.2 for c in rgb)  # sRGB → 线性近似


def _material(name, hex_color, roughness=0.9):
    """取/建纯色材质（同名复用）。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (*_hex_linear(hex_color), 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _pool_material(prefix, palette, rng, explicit=None):
    """从色板随机取一色（或用显式颜色），材质名带色号以便复用。"""
    color = explicit or rng.choice(palette)
    return _material(f"LP_{prefix}_{str(color).lstrip('#')}", color)


def _emissive_material(hex_color, strength=2.0, prefix="Emissive"):
    """发光材质（霓虹/灯带/发光花瓣）：同色同强度复用，材质不爆炸。"""
    name = f"LP_{prefix}_{str(hex_color).lstrip('#')}_{strength:g}"
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            linear = _hex_linear(hex_color)
            bsdf.inputs["Base Color"].default_value = (*linear, 1.0)
            for key in ("Emission Color", "Emission"):  # 4.x / 3.x 输入名不同
                if key in bsdf.inputs:
                    bsdf.inputs[key].default_value = (*linear, 1.0)
                    break
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = float(strength)
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = 0.4
    return mat


def _glass_material(hex_color="#9fd8e8", alpha=0.32):
    """半透明玻璃（屏蔽门/车窗）：Eevee 透明混合，属性存在才设。"""
    name = f"LP_Glass_{str(hex_color).lstrip('#')}_{alpha:g}"
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (*_hex_linear(hex_color), 1.0)
            if "Alpha" in bsdf.inputs:
                bsdf.inputs["Alpha"].default_value = alpha
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = 0.12
            if "Metallic" in bsdf.inputs:
                bsdf.inputs["Metallic"].default_value = 0.1
        for attr, value in (("blend_method", "BLEND"), ("surface_render_method", "BLENDED"),
                            ("use_transparency_overlap", False)):
            if hasattr(mat, attr):
                try:
                    setattr(mat, attr, value)
                except Exception:
                    pass
    return mat


def _metal_material(hex_color="#8f979e", roughness=0.35):
    name = f"LP_Metal_{str(hex_color).lstrip('#')}"
    mat = _material(name, hex_color, roughness=roughness)
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.use_nodes else None
    if bsdf is not None and "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.85
    return mat


_CJK_FONT = None
_CJK_FONT_TRIED = False


def _cjk_font():
    """找系统中文等字体：Blender 默认字体没有汉字，站名牌会变方块。

    按 Windows/macOS/Linux 常见路径探测，找不到返回 None（调用方用默认
    字体，英文/拼音仍可显示）。结果缓存，整个会话只找一次。
    """
    global _CJK_FONT, _CJK_FONT_TRIED
    if _CJK_FONT_TRIED:
        return _CJK_FONT
    _CJK_FONT_TRIED = True
    candidates = [
        "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/simsun.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                _CJK_FONT = bpy.data.fonts.load(path)
                break
            except Exception:
                continue
    return _CJK_FONT


def _vertex_color_material(name="LP_VertexColor"):
    """顶点色材质：地形/道路的平滑过渡靠它，导出 GLB 保留顶点色。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        bsdf = nodes.get("Principled BSDF")
        vcol = nodes.new("ShaderNodeVertexColor")
        vcol.layer_name = "Color"
        if bsdf is not None:
            links.new(vcol.outputs["Color"], bsdf.inputs["Base Color"])
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = 0.95
    return mat


def _set_vertex_colors(mesh, colors):
    """写 POINT 域顶点色，兼容新旧 API（color_attributes / vertex_colors）。"""
    if hasattr(mesh, "color_attributes"):
        attr = mesh.color_attributes.get("Color") or mesh.color_attributes.new(
            name="Color", type="FLOAT_COLOR", domain="POINT")
        for i, color in enumerate(colors):
            attr.data[i].color = (*color, 1.0)
        try:
            mesh.color_attributes.active_color = attr
        except Exception:
            pass
    else:  # Blender < 3.2 兜底：loop 域
        layer = mesh.vertex_colors.get("Color") or mesh.vertex_colors.new(name="Color")
        for poly in mesh.polygons:
            for loop_index in poly.loop_indices:
                vert = mesh.loops[loop_index].vertex_index
                layer.data[loop_index].color = (*colors[vert], 1.0)


def _finish(obj, collection_key, name=None):
    if name:
        obj.name = name
    helpers.move_to_collection(obj, helpers.ensure_collection(COLLECTIONS[collection_key]))
    return obj


def _flat(obj):
    for poly in obj.data.polygons:
        poly.use_smooth = False
    return obj


def _box(name, location, dimensions, material, collection_key="prop", rotation=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.view_layer.objects.active
    obj.dimensions = dimensions
    obj.rotation_euler = rotation
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _cylinder(name, location, radius, depth, material, collection_key="prop",
              vertices=8, radius_top=None, rotation=(0.0, 0.0, 0.0)):
    if radius_top is None:
        bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    else:  # 锥台：树干锥度、灯罩
        bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=radius, radius2=radius_top,
                                        depth=depth, location=location)
    obj = bpy.context.view_layer.objects.active
    obj.rotation_euler = rotation
    obj.data.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _cone(name, location, radius, depth, material, collection_key="vegetation", vertices=8,
          rotation=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=radius, radius2=0.0,
                                    depth=depth, location=location)
    obj = bpy.context.view_layer.objects.active
    obj.rotation_euler = rotation
    obj.data.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _ico(name, location, radius, material, collection_key="vegetation", subdivisions=1,
         scale=(1.0, 1.0, 1.0)):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=subdivisions, radius=radius, location=location)
    obj = bpy.context.view_layer.objects.active
    obj.scale = scale
    obj.data.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _mesh_obj(name, verts, faces, material, collection_key="prop", location=(0.0, 0.0, 0.0)):
    """手工网格部件（屋顶/道砟/拱顶等棱柱壳体）。"""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    if material is not None:
        mesh.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _text_part(name, text, location, size, material, collection_key="transit",
               rotation=(math.pi / 2, 0.0, 0.0), extrude=0.03):
    """发光字部件：FONT 曲线转网格后才能和其它部件 join。

    默认 rotation 让文字立在 XZ 平面、朝 -Y（站台/招牌正面约定）；
    朝 +Y 用 rotation=(pi/2, 0, pi)。自动加载系统中文等字体。
    """
    curve = bpy.data.curves.new(name, type="FONT")
    curve.body = str(text)
    curve.size = float(size)
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.extrude = float(extrude)
    font = _cjk_font()
    if font is not None:
        curve.font = font
    obj = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = rotation
    if material is not None:
        curve.materials.append(material)
    helpers.select_only([obj], active=obj)
    helpers.set_mode("OBJECT")
    bpy.ops.object.convert(target="MESH")
    obj = bpy.context.view_layer.objects.active
    return _finish(obj, collection_key, name)


def _point_light(name, location, color, energy, collection_key="lighting"):
    data = bpy.data.lights.new(name, type="POINT")
    data.energy = float(energy)
    data.color = color
    data.shadow_soft_size = 0.4
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    return _finish(obj, collection_key, name)


def _reset_origin(obj):
    """原点归到世界原点（部件在原点附近建模，join 后整体定位才准）。"""
    cursor = bpy.context.scene.cursor
    saved = tuple(cursor.location)
    cursor.location = (0.0, 0.0, 0.0)
    helpers.select_only([obj], active=obj)
    helpers.set_mode("OBJECT")
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR", center="MEDIAN")
    cursor.location = saved
    return obj


def _join(objects, name, collection_key):
    helpers.select_only(objects, active=objects[0])
    helpers.set_mode("OBJECT")
    bpy.ops.object.join()
    return _finish(_reset_origin(bpy.context.view_layer.objects.active), collection_key, name)


def _ground_height(x, y):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    hit, location, *_ = bpy.context.scene.ray_cast(depsgraph, Vector((x, y, 200.0)), Vector((0, 0, -1)))
    return location.z if hit else 0.0


def _smoothstep(edge0, edge1, value):
    t = max(0.0, min(1.0, (value - edge0) / max(1e-6, edge1 - edge0)))
    return t * t * (3 - 2 * t)


def _mix(c1, c2, t):
    return tuple(a + (b - a) * t for a, b in zip(c1, c2))


# ------------------------------------------------------------------ 地形


@registry.command("game.terrain")
def game_terrain(server, params):
    """低多边形地形：多倍频值噪声 + 顶点色平滑过渡（高度+坡度混合）。

    size/resolution/height/flat_radius/seed 同前；shape=square|island
    （island 圆形岛屿、边缘沉入水下/淡出，不再方形硬切）；
    color_by_height=false 时单色。顶点色过渡替代旧版四档硬分色。
    """
    size = float(params.get("size") or 60.0)
    resolution = max(4, min(int(params.get("resolution") or 64), 256))
    height = float(params.get("height") if params.get("height") is not None else 4.0)
    flat_radius = float(params.get("flat_radius") if params.get("flat_radius") is not None else size * 0.22)
    seed = int(params.get("seed") or 1)
    shape = str(params.get("shape") or "square").lower()
    rng = random.Random(seed)

    octaves = []
    for freq, amp in ((3, 1.0), (6, 0.55), (12, 0.28), (24, 0.14), (48, 0.07)):
        grid = [[rng.random() for _ in range(freq + 1)] for _ in range(freq + 1)]
        octaves.append((freq, amp, grid))

    def noise(u, v):
        total, norm = 0.0, 0.0
        for freq, amp, grid in octaves:
            x, y = u * freq, v * freq
            ix, iy = min(int(x), freq - 1), min(int(y), freq - 1)
            fx, fy = x - ix, y - iy
            sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
            val = (grid[iy][ix] * (1 - sx) * (1 - sy) + grid[iy][ix + 1] * sx * (1 - sy)
                   + grid[iy + 1][ix] * (1 - sx) * sy + grid[iy + 1][ix + 1] * sx * sy)
            total += val * amp
            norm += amp
        return total / norm

    verts, heights = [], []
    for j in range(resolution + 1):
        for i in range(resolution + 1):
            u, v = i / resolution, j / resolution
            x, y = (u - 0.5) * size, (v - 0.5) * size
            dist = math.hypot(x, y)
            falloff = _smoothstep(flat_radius, flat_radius + size * 0.18, dist)
            z = (noise(u, v) - 0.38) * height * falloff
            if shape == "island":
                # 边缘沉降成岛：半径外平滑降到 -height*0.45
                edge = _smoothstep(size * 0.34, size * 0.5, dist)
                z = z * (1 - edge) - height * 0.45 * edge
            else:
                # 方形也做边缘淡出，避免悬崖硬切
                edge = _smoothstep(size * 0.44, size * 0.5, max(abs(x), abs(y)))
                z *= (1 - 0.75 * edge)
            verts.append((x, y, z))
            heights.append(z)
    faces = []
    for j in range(resolution):
        for i in range(resolution):
            a = j * (resolution + 1) + i
            faces.append((a, a + 1, a + resolution + 2, a + resolution + 1))

    mesh = bpy.data.meshes.new("Terrain")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(str(params.get("name") or "Terrain"), mesh)
    bpy.context.scene.collection.objects.link(obj)
    _flat(obj)

    if params.get("color_by_height", True):
        sand, grass_low = _hex_linear("#d9c27a"), _hex_linear("#77b255")
        grass_high, rock, snow = _hex_linear("#4c8f3f"), _hex_linear("#8a8378"), _hex_linear("#f2f4f6")
        z_min, z_max = min(heights), max(heights)
        span = max(0.001, z_max - z_min)
        cell = size / resolution
        colors = []
        for idx, (x, y, z) in enumerate(verts):
            t = (z - z_min) / span
            # 高度渐变：沙→浅草→深草→岩→雪，每段 smoothstep 过渡
            color = _mix(sand, grass_low, _smoothstep(0.10, 0.30, t))
            color = _mix(color, grass_high, _smoothstep(0.38, 0.62, t))
            color = _mix(color, rock, _smoothstep(0.68, 0.86, t))
            color = _mix(color, snow, _smoothstep(0.88, 0.98, t))
            # 坡度：陡坡露岩（与高度无关，山腰陡处也变灰）
            i, j = idx % (resolution + 1), idx // (resolution + 1)
            hx = heights[j * (resolution + 1) + min(i + 1, resolution)] - heights[j * (resolution + 1) + max(i - 1, 0)]
            hy = heights[min(j + 1, resolution) * (resolution + 1) + i] - heights[max(j - 1, 0) * (resolution + 1) + i]
            slope = math.hypot(hx, hy) / (2 * cell)
            color = _mix(color, rock, _smoothstep(0.55, 1.1, slope) * 0.85)
            # 细噪声斑驳，打破大块纯色
            mottle = 0.92 + 0.16 * noise((x / size) + 0.5, (y / size) + 0.5)
            colors.append(tuple(min(1.0, c * mottle) for c in color))
        _set_vertex_colors(mesh, colors)
        mesh.materials.append(_vertex_color_material())
    else:
        mesh.materials.append(_material("LP_Grass", str(params.get("color") or "#6fae4e")))

    _finish(obj, "terrain")
    helpers.select_only([obj], active=obj)
    return {
        **helpers.describe_object(obj),
        "size": size, "resolution": resolution, "height": height, "seed": seed, "shape": shape,
        "hint": "地形中心已压平、颜色为顶点色平滑过渡；散布用 blender_scatter + avoid_radius 避开村庄，"
                "再散布 grass/flower 点缀层。shape=island 可做圆形岛屿。",
    }


# ------------------------------------------------------------------ 参数化资产
# 部件先在原点附近建、join 后整体定位/旋转，朝向与散布都干净。


# 叶色三档：内层暗 / 中层 / 外层受光亮，同一棵树不再一个色。
# 材质名前缀带档位+变体，scatter 换色时按档位重抽、层次不丢。
LEAF_TIERS = {
    "green": {"dark": ["#1e4d2a", "#245631", "#2a5d33"],
              "mid": ["#2f6b33", "#3e7d3a", "#4c8f3f", "#5da24a"],
              "light": ["#5f9c4a", "#74a94e", "#86b356", "#6da34c"]},
    "autumn": {"dark": ["#8a3b2a", "#7c4526", "#93502a"],
               "mid": ["#c96a2c", "#b5523c", "#a85b2a", "#d98a35"],
               "light": ["#e8b84b", "#eda93e", "#e07b39", "#e0a83e"]},
    "spring": {"dark": ["#4e7d4a", "#5d8a52", "#527f57"],
               "mid": ["#7fb069", "#95c46a", "#a7c957"],
               "light": ["#e8a2bf", "#f2c4ce", "#cde08a", "#f6d7e0"]},
    "snow": {"dark": ["#1c4630", "#214f36", "#26543a"],
             "mid": ["#2c5f3e", "#356b45", "#3d7350"],
             "light": ["#4c7d52", "#5d8a5a", "#6b9668"]},
}


def _shade_hex(hex_color, factor):
    h = str(hex_color).lstrip("#")
    if len(h) != 6:
        return hex_color
    rgb = [min(255, max(0, round(int(h[i:i + 2], 16) * factor))) for i in (0, 2, 4)]
    return "#" + "".join(f"{c:02x}" for c in rgb)


def _leaf_material(variant, tier, rng, explicit=None):
    """按档位取叶材：显式颜色自动派生深浅三档，色板走有限池。"""
    if explicit:
        factor = {"dark": 0.55, "mid": 1.0, "light": 1.35}[tier]
        color = _shade_hex(explicit, factor)
        return _material(f"LP_Leaves{tier.capitalize()}_{color.lstrip('#')}", color)
    palette = LEAF_TIERS.get(variant, LEAF_TIERS["green"])[tier]
    color = rng.choice(palette)
    return _material(f"LP_Leaves{tier.capitalize()}{variant.capitalize()}_{color.lstrip('#')}", color)


def _branch(name, start, end, radius_base, radius_tip, material, vertices=6):
    """两点间收分枝干（锥台定向），进树冠的分枝/根部外张都用它。"""
    start, end = Vector(start), Vector(end)
    direction = end - start
    length = max(0.01, direction.length)
    bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=radius_base, radius2=radius_tip,
                                    depth=length, location=tuple((start + end) / 2))
    obj = bpy.context.view_layer.objects.active
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.normalized().to_track_quat("Z", "Y")
    obj.data.materials.append(material)
    return _finish(_flat(obj), "vegetation", name)


def _foliage_blob(name, center, radius, material, rng, jitter, subdivisions=1):
    """噪声位移的叶团：顶点径向扰动+底部收平，不再是光滑球。"""
    obj = _ico(name, center, radius, material, "vegetation", subdivisions=subdivisions,
               scale=(rng.uniform(0.9, 1.15), rng.uniform(0.85, 1.05), rng.uniform(0.75, 0.95)))
    amp = 0.20 * jitter
    for vert in obj.data.vertices:
        direction = vert.co.normalized() if vert.co.length > 1e-6 else Vector((0, 0, 1))
        vert.co = vert.co * (1.0 + rng.uniform(-amp, amp))
        vert.co.x += rng.uniform(-0.06, 0.06) * radius * jitter
        vert.co.y += rng.uniform(-0.06, 0.06) * radius * jitter
        if vert.co.z < -0.55 * radius:  # 底部收平，像叶团压在枝上
            vert.co.z = -0.55 * radius + rng.uniform(0, 0.08) * radius
    obj.data.update()
    for poly in obj.data.polygons:  # 平滑着色：叶团是蓬松团块，不是棱面岩石
        poly.use_smooth = True
    return obj


def _pine_skirt(name, center, radius, depth, material, rng, jitter):
    """松树一层：波浪下垂的裙边代替规则锥体，边缘参差、底面内收。"""
    segments = 12
    phase = rng.uniform(0, math.tau)
    rings = [(0.14, 0.52), (0.52, 0.20), (0.86, -0.16), (1.0, -0.50)]  # (半径比, 高度比)
    verts = []
    for ring_i, (r_factor, z_factor) in enumerate(rings):
        rim = ring_i == len(rings) - 1
        for i in range(segments):
            ang = i / segments * math.tau + rng.uniform(-0.05, 0.05) * jitter
            noise = 1.0 + rng.uniform(-0.20, 0.20) * jitter * (1.0 if rim else 0.55)
            r = radius * r_factor * noise
            z = center[2] + depth * z_factor
            if rim:  # 裙边下垂+波浪：真松针层是垂下来的，不是锥面
                z -= depth * (0.10 + 0.13 * (0.5 + 0.5 * math.cos(ang * 6 + phase))) * jitter
                z += rng.uniform(-0.05, 0.03) * depth * jitter
            verts.append((center[0] + r * math.cos(ang), center[1] + r * math.sin(ang), z))
    apex = len(verts)
    verts.append((center[0] + rng.uniform(-0.05, 0.05) * radius, center[1],
                  center[2] + depth * 0.62))
    inner_start = len(verts)  # 底面内收环，仰视不露空心
    for i in range(segments):
        ang = i / segments * math.tau
        r = radius * 0.42
        verts.append((center[0] + r * math.cos(ang), center[1] + r * math.sin(ang),
                      center[2] - depth * 0.34))
    bottom = len(verts)
    verts.append((center[0], center[1], center[2] - depth * 0.30))
    faces = []
    for ring_i in range(len(rings) - 1):
        a0, b0 = ring_i * segments, (ring_i + 1) * segments
        for i in range(segments):
            j = (i + 1) % segments
            faces.append((a0 + i, b0 + i, b0 + j, a0 + j))
    rim0 = (len(rings) - 1) * segments
    for i in range(segments):
        j = (i + 1) % segments
        faces.append((i, j, apex))                                  # 顶盖
        faces.append((rim0 + i, inner_start + i, inner_start + j, rim0 + j))  # 底面
        faces.append((inner_start + i, bottom, inner_start + j))    # 底心
    return _mesh_obj(name, verts, faces, material, "vegetation")


# 柳色三档（对照真实垂柳照片）：银绿/灰绿低饱和，受光面发白，
# 不是亮黄绿。dark 灰绿垫底、mid 银绿主体、light 近白嫩梢。
WILLOW_TIERS = {
    "dark": ["#3d5c43", "#456550", "#38543e"],
    "mid": ["#5f8a63", "#6b986e", "#57825e", "#749f72"],
    "light": ["#93b184", "#a4bf94", "#8aa87e", "#b0c69e"],
}


def _willow_material(variant, tier, rng, explicit=None):
    """柳丝材质：green/spring 走柳色三档，其余 variant 走通用叶色池。"""
    if explicit or variant not in ("green", "spring"):
        return _leaf_material(variant, tier, rng, explicit)
    color = rng.choice(WILLOW_TIERS[tier])
    return _material(f"LP_Leaves{tier.capitalize()}Willow_{color.lstrip('#')}", color)


# ------------------------------------------------------------------ 叶片卡片（v0.9）
# 游戏级树：完整枝骨架 + 枝端叶卡（带叶形 alpha 的面片）。
# 叶纹理程序生成（灰度明暗 + alpha 叶形），颜色由材质三档色乘上去，
# 所以 variant/显式色/scatter 换色都沿用旧色板逻辑。纹理打包进
# .blend，导出 GLB 时随材质嵌入（见 recipes 导出说明）。
# leaf_cards 默认开（v0.9 起松/圆/灌木默认枝叶分明）；例外：
# willow 默认关（旧柳丝垂帘更整，叶卡垂帘偏潦草），显式
# leaf_cards=true 才给柳挂叶卡。leaf_cards=false 回退 v0.8
# 的团块/裙边/柳丝带，旧场景要复现旧面数时用它。
# leaf_density 0.4-1.8 调叶卡密度（默认 1）。

_LEAF_TEX_SIZE = 256


def _leaf_cards_enabled(params, default=True):
    value = params.get("leaf_cards")
    if value is None:
        return default
    return value is not False


def _leaf_density(params):
    try:
        return max(0.4, min(float(params.get("leaf_density") or 1.0), 1.8))
    except (TypeError, ValueError):
        return 1.0


def _draw_leaf(pixels, size, cx, cy, angle, length, width, shade, rng):
    """在像素缓冲里画一片尖叶（椭圆收尖 + 中脉暗线）。

    坐标为图像像素（y 向上，与 UV v 一致）；angle 为叶尖方向。
    只写 alpha 更实/更亮的像素，后画的亮叶盖住暗叶出层次。
    """
    dx, dy = math.cos(angle), math.sin(angle)
    px, py = -dy, dx
    reach = length * 0.62 + width
    x0, x1 = max(0, int(cx - reach)), min(size - 1, int(cx + reach))
    y0, y1 = max(0, int(cy - reach)), min(size - 1, int(cy + reach))
    for yy in range(y0, y1 + 1):
        for xx in range(x0, x1 + 1):
            rx, ry = xx - cx, yy - cy
            u = (rx * dx + ry * dy) / length + 0.5  # 0 叶柄 → 1 叶尖
            if u < 0.0 or u > 1.0:
                continue
            v = rx * px + ry * py
            half = width * 0.5 * (math.sin(math.pi * (u ** 0.82)) ** 0.7)
            if abs(v) > half:
                continue
            # 明暗：叶尖亮、边缘暗、中脉一条暗线
            value = shade * (0.84 + 0.30 * u) * (1.0 - 0.22 * abs(v) / max(1.0, half))
            if abs(v) < 1.1:
                value *= 0.62
            idx = (yy * size + xx) * 4
            if pixels[idx + 3] < 1.0 or value > pixels[idx]:
                pixels[idx] = pixels[idx + 1] = pixels[idx + 2] = min(1.0, value)
                pixels[idx + 3] = 1.0


def _leaf_texture(kind):
    """程序生成叶簇纹理（broad 阔叶 / needle 针叶 / willow 柳叶）。

    灰度图：材质色乘上去定色调，明暗在图里。生成后打包进 .blend，
    不依赖外部素材文件；同名复用，一场戏只生成一次。
    """
    name = f"DSH_Leaf_{kind}"
    img = bpy.data.images.get(name)
    if img is not None and img.size[0] == _LEAF_TEX_SIZE:
        return img
    size = _LEAF_TEX_SIZE
    rng = random.Random({"broad": 9101, "needle": 9202, "willow": 9303}.get(kind, 9000))
    pixels = [0.0] * (size * size * 4)
    leaves = []  # (shade, cx, cy, angle, length, width)，暗的先画
    if kind == "needle":
        # 针簇：几个簇心向外扇形喷针，针细长
        for _ in range(8):
            ox, oy = rng.uniform(0.25, 0.75) * size, rng.uniform(0.25, 0.75) * size
            base_ang = rng.uniform(0, math.tau)
            for _ in range(42):
                ang = base_ang + rng.gauss(0, 0.85)
                length = rng.uniform(50, 90)
                leaves.append((rng.uniform(0.62, 1.12),
                               ox + math.cos(ang) * length * 0.42,
                               oy + math.sin(ang) * length * 0.42,
                               ang, length, rng.uniform(3.0, 5.0)))
    elif kind == "willow":
        # 柳叶：从卡片上部垂下长窄叶，方向朝下（UV v 向下）
        for _ in range(72):
            length = rng.uniform(88, 145)
            cx = rng.uniform(0.04, 0.96) * size
            cy = size - rng.uniform(0, 0.30) * size - length * 0.42
            ang = -math.pi / 2 + rng.gauss(0, 0.30)
            leaves.append((rng.uniform(0.58, 1.12), cx, cy, ang,
                           length, rng.uniform(6.0, 10.0)))
    else:  # broad 阔叶簇：叶向外展开，中心密边缘疏
        for _ in range(72):
            ang = rng.uniform(0, math.tau)
            dist = size * 0.30 * math.sqrt(rng.random())
            cx = size / 2 + dist * math.cos(ang)
            cy = size / 2 + dist * math.sin(ang)
            leaf_ang = ang + rng.gauss(0, 0.65)
            leaves.append((rng.uniform(0.58, 1.15), cx, cy, leaf_ang,
                           rng.uniform(42, 72), rng.uniform(15, 26)))
    for shade, cx, cy, ang, length, width in sorted(leaves):
        _draw_leaf(pixels, size, cx, cy, ang, length, width, shade, rng)
    if img is not None:
        bpy.data.images.remove(img)
    img = bpy.data.images.new(name, width=size, height=size, alpha=True)
    try:
        # 必须在写像素前设：写完再改 colorspace 会触发重载清图
        # （实测变全黑不透明），顺序反了叶卡全黑。
        img.colorspace_settings.name = "sRGB"
    except Exception:
        pass
    img.pixels = pixels
    img.update()
    try:
        # 生成图直接 pack 会失败：先落临时 PNG 再打包进 .blend，
        # 之后贴图随文件走，导出 GLB 时嵌入，不依赖外部素材。
        tmp = os.path.join(bpy.app.tempdir, f"{name}.png")
        img.filepath_raw = tmp
        img.file_format = "PNG"
        img.save()
        img.pack()
    except Exception:
        pass
    return img


def _leaf_card_material(kind, variant, tier, rng, explicit=None, willow=False,
                        fixed_color=None, name_prefix=None):
    """叶卡材质：程序叶纹理 × 三档叶色，alpha 裁切（非半透明混合）。

    裁切走 Transparent/Principled 按 alpha 阈值切换：Cycles 阴影
    透出叶形，Eevee 用 DITHERED 表面渲染兼容；双面可见（不剔除
    背面）。材质名保留 Leaves{档}{变体} 前缀，scatter 换色靠它
    识别（换色时重建叶卡材质，不丢纹理）。
    """
    if fixed_color:
        color = fixed_color
        name = (f"LP_{name_prefix}_Card{kind.capitalize()}_{color.lstrip('#')}"
                if name_prefix else
                f"LP_SnowCap_Card{kind.capitalize()}_{color.lstrip('#')}")
    elif explicit:
        factor = {"dark": 0.55, "mid": 1.0, "light": 1.35}[tier]
        color = _shade_hex(explicit, factor)
        name = f"LP_Leaves{tier.capitalize()}_Card{kind.capitalize()}_{color.lstrip('#')}"
    elif willow and variant in ("green", "spring"):
        color = rng.choice(WILLOW_TIERS[tier])
        name = (f"LP_Leaves{tier.capitalize()}Willow_Card{kind.capitalize()}_"
                f"{color.lstrip('#')}")
    else:
        color = rng.choice(LEAF_TIERS.get(variant, LEAF_TIERS["green"])[tier])
        name = (f"LP_Leaves{tier.capitalize()}{variant.capitalize()}_Card"
                f"{kind.capitalize()}_{color.lstrip('#')}")
    mat = bpy.data.materials.get(name)
    if mat is not None and mat.use_nodes and \
            any(n.type == "TEX_IMAGE" for n in mat.node_tree.nodes):
        return mat
    if mat is None:
        mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    mix = nodes.new("ShaderNodeMixShader")
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.9
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = _leaf_texture(kind)
    tex.interpolation = "Linear"
    multiply = nodes.new("ShaderNodeMixRGB")
    multiply.blend_type = "MULTIPLY"
    multiply.inputs["Fac"].default_value = 1.0
    multiply.inputs["Color2"].default_value = (*_hex_linear(color), 1.0)
    threshold = nodes.new("ShaderNodeMath")
    threshold.operation = "GREATER_THAN"
    threshold.inputs[1].default_value = 0.45
    links.new(tex.outputs["Color"], multiply.inputs["Color1"])
    links.new(multiply.outputs["Color"], bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], threshold.inputs[0])
    links.new(threshold.outputs["Value"], mix.inputs["Fac"])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(bsdf.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    # Eevee 兼容：裁切式透明 + 双面（属性存在才设，跨版本不报错）
    for attr, value in (("blend_method", "CLIP"), ("alpha_threshold", 0.45),
                        ("shadow_method", "CLIP"),
                        ("surface_render_method", "DITHERED"),
                        ("use_transparency_overlap", False),
                        ("use_backface_culling", False)):
        if hasattr(mat, attr):
            try:
                setattr(mat, attr, value)
            except Exception:
                pass
    return mat


def _card_mesh(name, cards, material, sway_dir=None):
    """一档叶卡合并成一个网格：cards 为 (中心, u轴向量, v轴向量,
    sway权重)，每卡一面（2 三角），带 UV。成百上千卡也只是一个
    对象，scatter linked 共享网格。sway_dir 给定时加 Sway 形态键，
    权重越大摆幅越大（柳卡下段权重高）。"""
    verts, faces, uvs, sway_offsets = [], [], [], []
    for center, u_axis, v_axis, sway_w in cards:
        base = len(verts)
        for su, sv in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)):
            point = center + u_axis * su + v_axis * sv
            verts.append(tuple(point))
            uvs.append((su + 0.5, sv + 0.5))
            sway_offsets.append(sway_dir * sway_w if sway_dir else None)
        faces.append((base, base + 1, base + 2, base + 3))
    obj = _mesh_obj(name, verts, faces, material, "vegetation")
    uv_layer = obj.data.uv_layers.new(name="UVMap")
    for loop in obj.data.loops:
        uv_layer.data[loop.index].uv = uvs[loop.vertex_index]
    if sway_dir:
        obj.shape_key_add(name="Basis")
        sway = obj.shape_key_add(name="Sway")
        sway.slider_min = -1.0
        for vert, delta in zip(sway.data, sway_offsets):
            if delta:
                vert.co += delta
    return obj


def _cross_cards(cards, center, width, height, rng, sway_w=0.0):
    """交叉双卡：一对互相垂直的叶卡，任意角度都不消失（游戏树标配）。"""
    ang = rng.uniform(0, math.tau)
    tilt = Vector((rng.uniform(-0.22, 0.22), rng.uniform(-0.22, 0.22), 1.0))
    v_axis = tilt.normalized() * height
    for extra in (0.0, math.pi / 2):
        a = ang + extra + rng.uniform(-0.2, 0.2)
        u_axis = Vector((math.cos(a), math.sin(a), rng.uniform(-0.15, 0.15)))
        cards.append((center, u_axis.normalized() * width, v_axis, sway_w))


def _strand_mesh(name, strands, material, sway_dir=None):
    """一档柳丝合并成一个网格：每条是 5 点 4 段的收分长条面片，
    成百条也只是一个对象、几百面，散布 linked 共享不爆炸。
    sway_dir 给定时加 Sway 形态键：柳丝下段沿风向摆动，
    join 后形态键保留，game_prop 负责打摆动关键帧。"""
    verts, faces, sway_offsets = [], [], []
    for points, widths, side in strands:
        base = len(verts)
        for step, (point, width) in enumerate(zip(points, widths)):
            offset = side * (width / 2)
            verts.append(tuple(point - offset))
            verts.append(tuple(point + offset))
            t = step / max(1, len(points) - 1)
            sway_offsets.extend([sway_dir * (t ** 2)] * 2 if sway_dir else [None] * 2)
        for i in range(len(points) - 1):
            a = base + i * 2
            faces.append((a, a + 1, a + 3, a + 2))
    obj = _mesh_obj(name, verts, faces, material, "vegetation")
    for poly in obj.data.polygons:  # 柳丝是柔条，平滑着色去纸片感
        poly.use_smooth = True
    if sway_dir:
        obj.shape_key_add(name="Basis")
        sway = obj.shape_key_add(name="Sway")
        sway.slider_min = -1.0
        for vert, delta in zip(sway.data, sway_offsets):
            if delta:
                vert.co += delta
    return obj


def _willow(name, params, rng, scale):
    """柳树（v0.8，对照真实垂柳照片修形）：短粗倾斜主干探向
    -Y、低分叉粗主枝先向上拱起再外抛（喷泉/圆顶冠形，冠顶
    圆润隆起不是平伞盖），柳丝分层成簇从枝端成束下垂——
    外层长帘近乎垂到地面、内层短簇错落成多层瀑布，束间
    留缝透光；银绿/灰绿低饱和三档。默认即池边大柳量级：
    高约 7-8m、冠幅约 9-10m。参数 branches 主枝数（默认 6，
    3-10）、strand_count 柳丝条数（默认 900）、strand_length
    柳丝长（默认 crown_radius*1.45）、lean 倾斜 0-1（默认
    0.5，朝 -Y 探，负值反向）；trunk_height 默认 3.2（短干）、
    crown_radius 默认 3.5。单棵默认约 4600 面，散布 linked
    共享网格。wind 风力 0-1（默认 0.45，柳丝静态朝下风向
    弯曲飘移）、wind_angle 风向角（默认 25 度，0=+X）、
    sway=true 给柳丝加 Sway 形态键并打 120 帧摆动关键帧。
    v0.9 柳默认回退旧版柳丝垂帘（约 4600 面，垂帘更整）；
    显式 leaf_cards=true 才改挂柳叶卡（长窄叶 alpha 面片，沿
    柳丝曲线成束垂挂，约 2000-2600 面）。"""
    variant = str(params.get("variant") or "green").lower()
    if variant not in LEAF_TIERS:
        variant = "green"
    jitter = max(0.0, min(float(params.get("jitter")
                                if params.get("jitter") is not None else 0.65), 1.0))
    main_count = max(3, min(int(params.get("branches")
                                if params.get("branches") is not None else 6), 10))
    strand_count = max(0, min(int(params.get("strand_count")
                                  if params.get("strand_count") is not None else 900), 1200))
    trunk_h = float(params.get("trunk_height") or 3.2) * scale * rng.uniform(0.92, 1.08)
    crown_r = float(params.get("crown_radius") or 3.5) * scale
    strand_len = float(params.get("strand_length") or crown_r / scale * 1.45) * scale
    lean = max(-1.0, min(float(params.get("lean")
                               if params.get("lean") is not None else 0.5), 1.0))
    wind = max(0.0, min(float(params.get("wind")
                              if params.get("wind") is not None else 0.45), 1.0))
    wind_ang = math.radians(float(params.get("wind_angle")
                                  if params.get("wind_angle") is not None else 25))
    wind_dir = Vector((math.cos(wind_ang), math.sin(wind_ang), 0))
    sway = bool(params.get("sway"))
    leaf_cards = _leaf_cards_enabled(params, default=False)  # 柳默认旧垂帘
    leaf_density = _leaf_density(params)
    f = crown_r / 2.0  # 枝干粗细随树冠缩放
    trunk_mat = _pool_material("Trunk", TRUNKS, rng, params.get("trunk_color"))
    branch_mat = _pool_material("Trunk", TRUNKS, rng, _shade_hex(params["trunk_color"], 1.25)
                                if params.get("trunk_color") else None)
    explicit = params.get("color")
    parts = []

    # 主干：三段弯曲，lean 朝 -Y 探出（池边柳探向水面），根部外张
    top = Vector((rng.uniform(-0.3, 0.3) * scale * (0.4 + jitter),
                  -lean * crown_r * 0.72, trunk_h + 0.3 * scale))
    # 主干明显弯曲：中段先反向弓出、上段再探向水面，不是直杆
    trunk_pts = [Vector((0, 0, -0.08 * scale)),
                 top * 0.15 + Vector((rng.uniform(-0.3, 0.3) * scale,
                                      lean * crown_r * 0.16, trunk_h * 0.12)),
                 top * 0.55 + Vector((rng.uniform(-0.25, 0.25) * scale,
                                      lean * crown_r * 0.05, trunk_h * 0.06)),
                 top]
    trunk_radii = [0.36, 0.28, 0.20, 0.12]  # 短粗干，参考图主干明显粗壮
    for i in range(3):
        parts.append(_branch(f"{name}_trunk{i}", tuple(trunk_pts[i]),
                             tuple(trunk_pts[i + 1]),
                             trunk_radii[i] * f, trunk_radii[i + 1] * f, trunk_mat))
    for i in range(rng.randint(5, 6)):
        ang = i / 6 * math.tau + rng.uniform(-0.3, 0.3)
        reach = rng.uniform(0.65, 0.95) * scale
        parts.append(_branch(f"{name}_root{i}", (0, 0, 0.18 * scale),
                             (reach * math.cos(ang), reach * math.sin(ang), -0.04 * scale),
                             0.10 * f, 0.03 * f, trunk_mat))
    axis = top  # 树冠中心轴（枝条从这里向外展开）

    # 三级分叉骨架：主枝向外上方展开，次枝分叉，细枝收梢；
    # 所有枝段登记下来，柳丝就挂在这些枝段上
    segments = []  # (起点, 终点, 挂丝权重)
    branch_i = 0

    def add_branch(start, mid, end, r_base, r_tip, weight):
        nonlocal branch_i
        parts.append(_branch(f"{name}_branch{branch_i}", tuple(start), tuple(mid),
                             r_base, (r_base + r_tip) / 2, branch_mat, vertices=5))
        parts.append(_branch(f"{name}_branch{branch_i}b", tuple(mid), tuple(end),
                             (r_base + r_tip) / 2, r_tip, branch_mat, vertices=5))
        segments.append((start, mid, weight * 0.55))
        segments.append((mid, end, weight))
        branch_i += 1
        return mid, end

    for i in range(main_count):
        ang = i / main_count * math.tau + rng.uniform(-0.35, 0.35)
        direction = Vector((math.cos(ang), math.sin(ang), 0))
        # 低分叉：主枝从主干下半段就分出（参考图分叉点约 1/3 高）
        start = trunk_pts[1].lerp(top, rng.uniform(0.05, 0.75))
        # 喷泉形：枝条先向上拱到高处（mid 最高），再外抛垂落（end 低）
        mid = axis + direction * crown_r * rng.uniform(0.42, 0.58)
        mid.z = trunk_h + crown_r * rng.uniform(0.72, 0.95)
        end = axis + direction * crown_r * rng.uniform(0.95, 1.10)
        end.z = trunk_h + crown_r * rng.uniform(0.38, 0.62)
        add_branch(start, mid, end, 0.15 * f, 0.035 * f, 1.0)
        for _ in range(rng.randint(2, 3)):  # 次枝，同样先拱后垂
            base = mid.lerp(end, rng.uniform(0.0, 0.8))
            ang2 = ang + rng.uniform(-0.7, 0.7)
            dir2 = Vector((math.cos(ang2), math.sin(ang2), 0))
            end2 = axis + dir2 * crown_r * rng.uniform(0.95, 1.08)
            end2.z = trunk_h + crown_r * rng.uniform(0.34, 0.66)
            mid2 = base.lerp(end2, 0.45) + Vector((0, 0, crown_r * rng.uniform(0.16, 0.30)))
            add_branch(base, mid2, end2, 0.055 * f, 0.018 * f, 1.25)
            for _ in range(rng.randint(1, 2)):  # 细枝
                base3 = mid2.lerp(end2, rng.uniform(0.4, 0.95))
                ang3 = ang2 + rng.uniform(-0.6, 0.6)
                dir3 = Vector((math.cos(ang3), math.sin(ang3), 0))
                end3 = base3 + dir3 * crown_r * rng.uniform(0.14, 0.28)
                end3.z = base3.z + crown_r * rng.uniform(-0.16, 0.02)
                mid3 = base3.lerp(end3, 0.5) + Vector((0, 0, crown_r * 0.07))
                add_branch(base3, mid3, end3, 0.020 * f, 0.007 * f, 1.5)

    # 冠顶内层垫底：圆顶隆起（中心高、边缘低），不露空心。
    # 叶卡版用暗档交叉卡垫底，旧版用叶团。
    willow_cards = {"dark": [], "mid": [], "light": []}
    if leaf_cards:
        for _ in range(int(120 * leaf_density)):
            ang = rng.uniform(0, math.tau)
            dist = crown_r * math.sqrt(rng.random()) * 0.82
            dome_z = trunk_h + crown_r * (0.50 + 0.40 * (1 - (dist / crown_r) ** 2))
            center = Vector((axis.x + dist * math.cos(ang),
                             axis.y + dist * math.sin(ang),
                             dome_z + rng.uniform(-0.10, 0.06) * crown_r))
            _cross_cards(willow_cards[rng.choice(("dark", "dark", "mid"))],
                         center, crown_r * rng.uniform(0.40, 0.56),
                         crown_r * rng.uniform(0.50, 0.68), rng, sway_w=0.15)
    for i in range(16 if not leaf_cards else 0):
        ang = rng.uniform(0, math.tau)
        dist = crown_r * rng.uniform(0.05, 0.72)
        dome_z = trunk_h + crown_r * (0.55 + 0.42 * (1 - (dist / crown_r) ** 2))
        core = _foliage_blob(
            f"{name}_core{i}",
            (axis.x + dist * math.cos(ang), axis.y + dist * math.sin(ang),
             dome_z + rng.uniform(-0.05, 0.10) * crown_r),
            crown_r * rng.uniform(0.24, 0.36),
            _willow_material(variant, "dark", rng, explicit),
            rng, min(1.0, jitter + 0.25), subdivisions=1)
        core.scale.z *= 0.78  # 圆顶团块，不再压成扁伞盖
        parts.append(core)

    # 柳丝分层成簇（对照参考图）：先生成约 90 个簇心挂在枝端/
    # 圆顶面/内层，柳丝成束从簇心下垂，束间留缝透光；
    # 外层簇长帘近乎垂到地面，内层短簇错落成多层瀑布。
    total_weight = sum(w for _, _, w in segments)
    clusters = []  # (anchor, radial_frac, weight)
    cluster_count = max(24, strand_count // 9)
    for _ in range(cluster_count):
        roll = rng.random()
        if roll < 0.55:  # 枝端成束
            pick = rng.uniform(0, total_weight)
            anchor = None
            for a, b, w in segments:
                pick -= w
                if pick <= 0:
                    anchor = a.lerp(b, 0.35 + 0.65 * rng.random() ** 0.7)
                    break
            if anchor is None:
                anchor = segments[-1][1].copy()
        elif roll < 0.85:  # 圆顶面：中心高边缘低
            ang = rng.uniform(0, math.tau)
            dist = crown_r * math.sqrt(rng.random()) * 0.98
            anchor = Vector((axis.x + dist * math.cos(ang),
                             axis.y + dist * math.sin(ang),
                             trunk_h + crown_r * (0.62 + 0.40 * (1 - (dist / crown_r) ** 2))
                             + rng.uniform(-0.05, 0.08) * crown_r))
        else:  # 内层短簇
            ang = rng.uniform(0, math.tau)
            dist = crown_r * rng.uniform(0.18, 0.55)
            anchor = Vector((axis.x + dist * math.cos(ang),
                             axis.y + dist * math.sin(ang),
                             trunk_h + crown_r * rng.uniform(0.55, 0.85)))
        radial = Vector((anchor.x - axis.x, anchor.y - axis.y, 0))
        radial_frac = min(1.2, radial.length / max(0.01, crown_r))
        clusters.append((anchor, radial_frac, rng.uniform(0.5, 1.6)))
    cluster_weight = sum(w for _, _, w in clusters)
    strands = {"dark": [], "mid": [], "light": []}
    effective_strands = int(strand_count * leaf_density) if leaf_cards else strand_count
    for _ in range(effective_strands):
        pick = rng.uniform(0, cluster_weight)
        anchor, radial_frac = clusters[-1][0], clusters[-1][1]
        for c_anchor, c_frac, w in clusters:
            pick -= w
            if pick <= 0:
                anchor, radial_frac = c_anchor, c_frac
                break
        # 束内小偏移成束，束间天然留缝
        anchor = anchor + Vector((rng.gauss(0, 0.10), rng.gauss(0, 0.10),
                                  rng.gauss(0, 0.07))) * scale
        radial = Vector((anchor.x - axis.x, anchor.y - axis.y, 0))
        if radial.length < 0.05 * scale:
            ang = rng.uniform(0, math.tau)
            outward = Vector((math.cos(ang), math.sin(ang), 0))
        else:
            outward = radial.normalized()
        # 分层长度：外层垂到近地面，内层停在半空错落
        if radial_frac > 0.85:
            bottom = rng.uniform(0.15, 0.85) * scale
        elif radial_frac > 0.55:
            bottom = rng.uniform(0.7, 1.9) * scale
        else:
            bottom = rng.uniform(1.5, 2.9) * scale
        length = min(strand_len * rng.uniform(0.85, 1.25),
                     max(0.35 * scale, (anchor.z - bottom) / 0.96))
        tangent = Vector((-outward.y, outward.x, 0))
        twist = rng.uniform(-0.7, 0.7)
        side = tangent * math.cos(twist) + outward * math.sin(twist)
        sway_phase = rng.uniform(-1, 1) * (0.3 + jitter)
        phase = rng.uniform(0, math.tau)
        width0 = rng.uniform(0.085, 0.145) * scale * min(1.25, math.sqrt(max(0.3, f)))
        points, widths = [], []
        for step in range(5):
            t = step / 4
            # 喷泉弧：先向上外抛，再垂落
            point = anchor + outward * (length * 0.20 * math.sin(t * math.pi / 2))
            point += tangent * (sway_phase * 0.05 * length * t * math.sin(t * 2.2 + phase))
            point += wind_dir * (wind * length * 0.30 * t ** 1.6)
            point += Vector((-wind_dir.y, wind_dir.x, 0)) * (
                wind * length * 0.045 * t * math.sin(t * 3.1 + phase))
            point.z = anchor.z + length * (0.09 * math.sin(t * math.pi * 0.75)
                                           - 0.97 * t ** 1.65)
            points.append(point)
            widths.append(width0 * (1 - 0.85 * t))
        if radial_frac < 0.5:
            tier = "dark"
        elif radial_frac < 0.9:
            tier = "mid"
        else:
            tier = "light"
        if rng.random() < 0.22:
            tier = rng.choice(("dark", "mid", "light"))
        strands[tier].append((points, widths, side))
        if leaf_cards:
            # 沿柳丝曲线挂柳叶卡：主卡在中段、下段再补小卡，
            # 卡面竖直、朝向沿束切线扭转，束间透光缝保留。
            for t_frac, size_frac in ((0.42, 1.0), (0.78, 0.62)):
                if t_frac > 0.5 and rng.random() < 0.74:
                    continue
                pos = t_frac * (len(points) - 1)
                lo = int(pos)
                hi = min(lo + 1, len(points) - 1)
                center = points[lo].lerp(points[hi], pos - lo)
                card_h = length * 0.62 * size_frac
                center = center + Vector((0, 0, -card_h * 0.18))
                twist2 = twist + rng.uniform(-0.5, 0.5)
                u_dir = tangent * math.cos(twist2) + outward * math.sin(twist2)
                willow_cards[tier].append((
                    center,
                    u_dir * rng.uniform(0.52, 0.80) * scale * size_frac,
                    Vector((wind_dir.x * wind * 0.22, wind_dir.y * wind * 0.22,
                            1.0)).normalized() * card_h,
                    t_frac ** 1.5))
    if leaf_cards:
        for tier in ("dark", "mid", "light"):
            if willow_cards[tier]:
                parts.append(_card_mesh(
                    f"{name}_leafcards_{tier}", willow_cards[tier],
                    _leaf_card_material("willow", variant, tier, rng,
                                        explicit, willow=True),
                    sway_dir=wind_dir * (0.5 * scale) if sway else None))
    else:
        for tier in ("dark", "mid", "light"):
            if strands[tier]:
                parts.append(_strand_mesh(
                    f"{name}_strands_{tier}", strands[tier],
                    _willow_material(variant, tier, rng, explicit),
                    sway_dir=wind_dir * (0.5 * scale) if sway else None))
    return parts, "vegetation"


def _round_leaf_cards(name, variant, explicit, rng, scale, crown_r, trunk_h,
                      crown_base, bend, branch_count, branch_levels, jitter,
                      density, branch_mat):
    """圆树叶卡版（v0.9）：递归三级枝骨架，细枝梢端挂阔叶交叉卡。

    冠内暗卡垫底、外层亮卡受光，卡都贴在枝段/梢端附近不悬空；
    variant=snow 冠顶加白雪卡。单棵约 1100-1500 面。
    """
    parts = []
    cards = {"dark": [], "mid": [], "light": []}
    snow_cards = []
    # 多瓣冠（论坛/Games Artist 做法：大小不一的冠瓣拼剪影，
    # 大瓣靠中心、小瓣在外围），不再是单个球形包络=西蓝花。
    center = crown_base + Vector((rng.uniform(-0.12, 0.12) * crown_r,
                                  rng.uniform(-0.12, 0.12) * crown_r,
                                  crown_r * 0.80))
    radii = Vector((crown_r * 1.20, crown_r * 1.12, crown_r * 0.80))
    lobes = [(center, 1.0)]
    lobe_phase = rng.uniform(0, math.tau)
    for li in range(rng.randint(4, 6)):
        lang = lobe_phase + li / 5 * math.tau + rng.uniform(-0.5, 0.5)
        ldist = crown_r * rng.uniform(0.55, 1.0)
        lobes.append((center + Vector((ldist * math.cos(lang),
                                       ldist * math.sin(lang) * 0.9,
                                       crown_r * rng.uniform(-0.38, 0.42))),
                      rng.uniform(0.42, 0.68)))
    anchors = []
    segment_budget = [150]

    def grow(start, direction, length, radius, depth):
        if segment_budget[0] <= 0:
            anchors.append(start.copy())
            return
        segment_budget[0] -= 1
        end = start + direction * length
        offset = end - center
        frac = math.sqrt((offset.x / radii.x) ** 2 + (offset.y / radii.y) ** 2
                         + (offset.z / radii.z) ** 2)
        if frac > 1.08:  # 枝不出冠面太多，剪影收得住
            end = center + offset * (1.08 / frac)
        parts.append(_branch(f"{name}_twig{segment_budget[0]}", tuple(start),
                             tuple(end), radius, radius * 0.62, branch_mat,
                             vertices=5))
        if depth <= 0:
            anchors.extend([start.lerp(end, 0.55), end.copy()])
            return
        for _ in range(rng.randint(2, 3)):
            axis = direction.cross(Vector((rng.uniform(-1, 1),
                                           rng.uniform(-1, 1),
                                           rng.uniform(-1, 1))))
            if axis.length < 1e-4:
                axis = Vector((0, 0, 1))
            child = direction.copy()
            child.rotate(Quaternion(axis.normalized(),
                                    rng.uniform(0.38, 0.78) * (0.55 + jitter)))
            outward = end - center
            outward.z *= 0.4
            if outward.length > 1e-4:
                child = (child + outward.normalized() * 0.22
                         + Vector((0, 0, 0.03))).normalized()
            grow(end, child, length * rng.uniform(0.66, 0.82),
                 radius * 0.62, depth - 1)

    mains = max(4, min(branch_count + 2, 9))
    depth = 2 if branch_levels <= 1 else 3
    for i in range(mains):
        ang = i / mains * math.tau + rng.uniform(-0.35, 0.35)
        elev = rng.uniform(-0.05, 0.62)  # 主枝更平展，冠底露骨架
        direction = Vector((math.cos(ang) * math.cos(elev),
                            math.sin(ang) * math.cos(elev), math.sin(elev)))
        # 低分叉粗主枝（Weber-Penn/skin modifier 经验：枝是干的
        # 延续，分叉越低越粗越不像西蓝花细柄）
        start = Vector((bend.x, bend.y, trunk_h * rng.uniform(0.40, 0.78)))
        asym = 1.0 + 0.28 * math.cos(ang - lobe_phase)  # 一侧冠更张
        grow(start, direction, crown_r * rng.uniform(0.85, 1.20) * asym,
             0.115 * scale * max(0.6, crown_r / 1.1), depth)

    def tier_of(point):
        offset = point - center
        frac = math.sqrt((offset.x / radii.x) ** 2 + (offset.y / radii.y) ** 2
                         + (offset.z / radii.z) ** 2)
        if frac < 0.52:
            return "dark"
        if frac > 0.86 or point.z > center.z + crown_r * 0.35:
            return "light"
        return "mid"

    # 枝端成簇：每锚点 2 个交叉卡点，偏移小、贴枝不悬空
    for anchor in anchors:
        if rng.random() < 0.14:
            continue  # 留透光缺口，冠不糊成一坨
        for _ in range(max(1, round(3 * density))):
            point = anchor + Vector((rng.gauss(0, 0.16), rng.gauss(0, 0.16),
                                     rng.gauss(0, 0.13))) * crown_r
            _off = point - center
            _frac = math.sqrt((_off.x / radii.x) ** 2 + (_off.y / radii.y) ** 2
                              + (_off.z / radii.z) ** 2)
            if _frac > 1.12:  # 叶卡不悬空飘出冠外
                point = center + _off * (1.12 / _frac)
            # 簇大小分级：大中小混排（Games Artist 大瓣中心小瓣外围）
            width = crown_r * rng.choice((rng.uniform(0.30, 0.44),
                                          rng.uniform(0.46, 0.66),
                                          rng.uniform(0.66, 0.88)))
            _cross_cards(cards[tier_of(point)], point, width,
                         width * rng.uniform(0.82, 1.05), rng)
            if variant == "snow" and point.z > center.z + crown_r * 0.30 \
                    and rng.random() < 0.55:
                _cross_cards(snow_cards, point + Vector((0, 0, width * 0.30)),
                             width * 0.8, width * 0.42, rng)
    # 冠内暗卡垫底：透过外层缝隙看到的是暗叶不是空心
    for _ in range(int(58 * density)):
        ang = rng.uniform(0, math.tau)
        dist = crown_r * rng.uniform(0.10, 0.62)
        point = center + Vector((dist * math.cos(ang), dist * math.sin(ang),
                                 crown_r * rng.uniform(-0.60, 0.20)))
        width = crown_r * rng.uniform(0.55, 0.85)
        _cross_cards(cards["dark"], point, width, width * 0.9, rng)
    for tier in ("dark", "mid", "light"):
        if cards[tier]:
            parts.append(_card_mesh(
                f"{name}_leafcards_{tier}", cards[tier],
                _leaf_card_material("broad", variant, tier, rng, explicit)))
    if snow_cards:
        parts.append(_card_mesh(
            f"{name}_snowcards", snow_cards,
            _leaf_card_material("broad", variant, "light", rng,
                                fixed_color="#f2f4f6")))
    return parts


def _pine_leaf_cards(name, variant, explicit, rng, scale, crown_r, trunk_h,
                     crown_base, lean, layers, total_h, jitter, density,
                     branch_mat):
    """松树叶卡版（v0.9）：每层轮生垂枝，枝上挂针叶卡。

    卡面沿枝向外下垂、双卡成角，层间留暗影缝；variant=snow
    上层枝面加白雪卡。单棵约 1200-1700 面。
    """
    parts = []
    cards = {"dark": [], "mid": [], "light": []}
    snow_cards = []
    # 非线性冠廓（Weber-Penn 冠形包络）：下部外张、中部收腰、
    # 上部渐收但不尖——线性收锥+等距轮生正是大葱感来源。
    profile = (1.08, 1.22, 1.08, 0.88, 0.68, 0.50, 0.36)
    for i in range(layers):
        t = i / max(1, layers - 1)
        pf = profile[min(len(profile) - 1,
                         round(t * (len(profile) - 1)))]
        radius = crown_r * pf * rng.uniform(0.86, 1.14)
        depth = total_h / layers * rng.uniform(1.25, 1.75)
        cz = trunk_h + total_h * (0.10 + 0.82 * (t ** 0.92)
                                  + rng.uniform(-0.025, 0.025))
        drift = lean * (0.5 + t)
        axis = Vector((drift.x, drift.y, cz))
        tier = "dark" if t < 0.3 else ("mid" if t < 0.85 else "light")
        whorl = rng.randint(5, 9)
        for k in range(whorl):
            if rng.random() < 0.16:
                continue  # 缺枝留缝，轮生不排队
            ang = k / whorl * math.tau + rng.uniform(-0.42, 0.42) + i * 0.45
            outward = Vector((math.cos(ang), math.sin(ang), 0))
            start = axis + Vector((0, 0, depth * 0.22))
            mid = axis + outward * radius * 0.55 + Vector((0, 0, depth * 0.02))
            # 下层枝长而垂、上层短而扬（针叶树轮生枝真实梯度）
            droop = rng.uniform(0.42, 0.62) * (1.0 - t) - 0.10 * t
            end = axis + outward * radius * rng.uniform(0.82, 1.16) \
                + Vector((0, 0, -depth * droop))
            parts.append(_branch(f"{name}_whorl{i}_{k}a", tuple(start),
                                 tuple(mid), 0.048 * scale, 0.030 * scale,
                                 branch_mat, vertices=5))
            parts.append(_branch(f"{name}_whorl{i}_{k}b", tuple(mid),
                                 tuple(end), 0.030 * scale, 0.012 * scale,
                                 branch_mat, vertices=5))
            for frac in (0.30, 0.55, 0.80, 1.0):
                if rng.random() > density:
                    continue
                point = start.lerp(mid, frac / 0.55) if frac <= 0.55 \
                    else mid.lerp(end, (frac - 0.55) / 0.45)
                point = point + Vector((rng.gauss(0, 0.05), rng.gauss(0, 0.05),
                                        rng.gauss(0, 0.04))) * scale
                width = max(0.34 * scale, radius * rng.choice((rng.uniform(0.42,0.58), rng.uniform(0.58,0.80), rng.uniform(0.80,1.0))))
                v_dir = (outward + Vector((0, 0, -0.38))).normalized()
                u_dir = Vector((-outward.y, outward.x, 0))
                normal = v_dir.cross(u_dir).normalized()
                card_tier = tier if frac > 0.45 else "dark"
                for roll in (0.0, 0.96):
                    u_axis = (u_dir * math.cos(roll)
                              + normal * math.sin(roll)) * width
                    cards[card_tier].append(
                        (point, u_axis, v_dir * width * 0.92, 0.0))
                if variant == "snow" and i >= layers - 3 and frac >= 0.55 \
                        and rng.random() < 0.7:
                    snow_cards.append(
                        (point + Vector((0, 0, width * 0.16)),
                         u_dir * width * 0.85,
                         outward * width * 0.62, 0.0))
        # 层内暗卡：贴干垫底，仰视不透空
        for _ in range(int(9 * density)):
            ang = rng.uniform(0, math.tau)
            point = axis + Vector((radius * 0.34 * math.cos(ang),
                                   radius * 0.34 * math.sin(ang),
                                   rng.uniform(-0.1, 0.25) * depth))
            width = max(0.4 * scale, radius * rng.uniform(0.55, 0.8))
            _cross_cards(cards["dark"], point, width, width * 0.85, rng)
    # 树梢针叶簇，不收尖锥
    top = Vector((lean.x * 1.6 + rng.uniform(-0.1, 0.1) * scale,
                  lean.y * 1.6, trunk_h + total_h * 0.96))
    for _ in range(int(10 * density) + 4):
        point = top + Vector((rng.gauss(0, 0.14), rng.gauss(0, 0.14),
                              rng.gauss(0, 0.16))) * scale
        width = crown_r * rng.uniform(0.42, 0.62)
        _cross_cards(cards["light"], point, width, width * 1.05, rng)
    for tier in ("dark", "mid", "light"):
        if cards[tier]:
            parts.append(_card_mesh(
                f"{name}_leafcards_{tier}", cards[tier],
                _leaf_card_material("needle", variant, tier, rng, explicit)))
    if snow_cards:
        parts.append(_card_mesh(
            f"{name}_snowcards", snow_cards,
            _leaf_card_material("needle", variant, "light", rng,
                                fixed_color="#f2f4f6")))
    return parts


def _tree(name, params, rng, scale):
    """树 v0.7.1 去假：噪声位移叶团/下垂裙边、弯曲主干+分枝+根外张、
    深浅三档叶色、seed 驱动剪影不对称。旧参数全保留，新增 jitter/branches。
    v0.8 新增 style=willow 柳树（见 _willow）与 branch_levels
    分叉层级（默认 1 = 现状不变，2 = 主枝再分细枝）。
    v0.9 leaf_cards 松/圆默认开：枝骨架+叶卡（枝叶分明，程序
    叶纹理 alpha 裁切），leaf_density 调密度；leaf_cards=false
    回退团块/裙边旧版。willow 例外默认旧柳丝垂帘（见 _willow），
    显式 leaf_cards=true 才挂柳叶卡。"""
    style = str(params.get("style") or "pine").lower()
    if style == "willow":
        return _willow(name, params, rng, scale)
    variant = str(params.get("variant") or "green").lower()
    if variant not in LEAF_TIERS:
        variant = "green"
    jitter = max(0.0, min(float(params.get("jitter") if params.get("jitter") is not None else 0.65), 1.0))
    branch_count = max(0, min(int(params.get("branches") if params.get("branches") is not None else 4), 8))
    branch_levels = max(1, min(int(params.get("branch_levels")
                                   if params.get("branch_levels") is not None else 1), 3))
    # 干冠比：圆树短粗干+宽冠、松干更短冠更宽（显式参数优先）
    trunk_h = float(params.get("trunk_height")
                    or (1.0 if style == "round" else 0.95)) \
        * scale * rng.uniform(0.85, 1.15)
    crown_r = float(params.get("crown_radius")
                    or (1.25 if style == "round" else 1.2)) * scale
    trunk_mat = _pool_material("Trunk", TRUNKS, rng, params.get("trunk_color"))
    branch_mat = _pool_material("Trunk", TRUNKS, rng, _shade_hex(params["trunk_color"], 1.25)
                                if params.get("trunk_color") else None)
    explicit = params.get("color")
    lean = Vector((rng.uniform(-0.16, 0.16), rng.uniform(-0.16, 0.16), 0)) * scale * (0.4 + jitter)
    parts = []
    # 主干两段微弯 + 根部外张（不再是直筒插地）
    bend = lean * 0.45 + Vector((rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), 0)) * scale
    trunk_r = (0.27 if style == "round" else 0.24) * scale
    parts.append(_branch(f"{name}_trunk0", (0, 0, -0.05 * scale),
                         (bend.x, bend.y, trunk_h * 0.55),
                         trunk_r, trunk_r * 0.72, trunk_mat))
    parts.append(_branch(f"{name}_trunk1", (bend.x, bend.y, trunk_h * 0.5),
                         (lean.x, lean.y, trunk_h + crown_r * 0.7),
                         trunk_r * 0.72, 0.06 * scale, trunk_mat))
    for i in range(rng.randint(4, 5)):
        ang = i / 5 * math.tau + rng.uniform(-0.3, 0.3)
        reach = rng.uniform(0.34, 0.48) * scale
        parts.append(_branch(f"{name}_root{i}", (0, 0, 0.16 * scale),
                             (reach * math.cos(ang), reach * math.sin(ang), -0.04 * scale),
                             0.09 * scale, 0.03 * scale, trunk_mat))
    crown_base = Vector((lean.x, lean.y, trunk_h))

    def leaf(tier):
        return _leaf_material(variant, tier, rng, explicit)

    if _leaf_cards_enabled(params):
        density = _leaf_density(params)
        if style == "round":
            parts.extend(_round_leaf_cards(
                name, variant, explicit, rng, scale, crown_r, trunk_h,
                crown_base, bend, branch_count, branch_levels, jitter,
                density, branch_mat))
        else:
            layers = max(3, min(int(params.get("layers")
                                    or rng.randint(5, 6)), 7))
            total_h = float(params.get("crown_height") or 2.9) * scale
            parts.extend(_pine_leaf_cards(
                name, variant, explicit, rng, scale, crown_r, trunk_h,
                crown_base, lean, layers, total_h, jitter, density,
                branch_mat))
        return parts, "vegetation"

    if style == "round":
        # 叶团簇：内层暗团垫底、外层亮团受光，大小/位置全随机
        blobs = [(crown_base.x, crown_base.y, trunk_h + crown_r * 1.02, crown_r * 0.95, "mid")]
        for _ in range(rng.randint(4, 6)):
            ang, dist = rng.uniform(0, math.tau), crown_r * rng.uniform(0.45, 0.95)
            bz = trunk_h + crown_r * rng.uniform(0.45, 1.3)
            tier = "light" if bz > trunk_h + crown_r * 1.0 else ("dark" if bz < trunk_h + crown_r * 0.72 else "mid")
            blobs.append((crown_base.x + dist * math.cos(ang), crown_base.y + dist * math.sin(ang),
                          bz, crown_r * rng.uniform(0.5, 0.8), tier))
        # 分枝伸进每个外层叶团，树冠不是浮在干顶上
        for i, (bx, by, bz, br, tier) in enumerate(blobs[1:1 + branch_count]):
            start = (bend.x, bend.y, trunk_h * rng.uniform(0.75, 0.95))
            end = (bx * 0.82, by * 0.82, bz - br * 0.35)
            parts.append(_branch(f"{name}_branch{i}", start, end,
                                 0.075 * scale, 0.03 * scale, branch_mat))
            if branch_levels >= 2:  # 二级细枝：主枝中段再分叉进叶团边缘
                for k in range(2):
                    base = Vector(start).lerp(Vector(end), rng.uniform(0.45, 0.8))
                    ang = rng.uniform(0, math.tau)
                    tip = (bx + br * 0.7 * math.cos(ang), by + br * 0.7 * math.sin(ang),
                           bz - br * rng.uniform(0.1, 0.5))
                    parts.append(_branch(f"{name}_twig{i}_{k}", tuple(base), tip,
                                         0.032 * scale, 0.012 * scale, branch_mat))
        for i, (bx, by, bz, br, tier) in enumerate(blobs):
            parts.append(_foliage_blob(f"{name}_crown{i}", (bx, by, bz), br, leaf(tier), rng, jitter))
            if variant == "snow" and i < 3:  # 团顶积雪：压扁白团
                snow = _foliage_blob(f"{name}_snow{i}", (bx, by, bz + br * 0.62), br * 0.72,
                                     _material("LP_SnowCap", "#f2f4f6"), rng, jitter * 0.6)
                snow.scale.z *= 0.32
                parts.append(snow)
        for i in range(3):
            ang = rng.uniform(0, math.tau)
            dist = crown_r * rng.uniform(0.55, 0.85)
            parts.append(_foliage_blob(
                f"{name}_under{i}",
                (crown_base.x + dist * math.cos(ang), crown_base.y + dist * math.sin(ang),
                 trunk_h + crown_r * rng.uniform(0.38, 0.58)),
                crown_r * rng.uniform(0.42, 0.55), leaf("dark"), rng, jitter))
        # 外围小叶簇打破轮廓
        for i in range(rng.randint(3, 5)):
            ang = rng.uniform(0, math.tau)
            dist = crown_r * rng.uniform(0.95, 1.2)
            parts.append(_foliage_blob(
                f"{name}_tuft{i}",
                (crown_base.x + dist * math.cos(ang), crown_base.y + dist * math.sin(ang),
                 trunk_h + crown_r * rng.uniform(0.5, 1.15)),
                crown_r * rng.uniform(0.22, 0.34), leaf(rng.choice(("mid", "light"))), rng, jitter,
                subdivisions=0))
    else:  # pine：下垂裙边层 + 层间暗影 + 垂枝叶簇
        layers = max(3, min(int(params.get("layers") or rng.randint(4, 5)), 7))
        total_h = float(params.get("crown_height") or 3.2) * scale
        for i in range(branch_count):  # 最低层下可见垂枝
            ang = i / max(1, branch_count) * math.tau + rng.uniform(-0.4, 0.4)
            reach = crown_r * rng.uniform(0.75, 1.0)
            end = (crown_base.x + reach * math.cos(ang), crown_base.y + reach * math.sin(ang),
                   trunk_h + total_h * rng.uniform(0.02, 0.10))
            branch_start = (bend.x, bend.y, trunk_h + total_h * 0.16)
            parts.append(_branch(f"{name}_branch{i}", branch_start, end,
                                 0.06 * scale, 0.025 * scale, branch_mat))
            if branch_levels >= 2:  # 二级细枝：垂枝再分叉，裙边下有骨架
                for k in range(2):
                    base = Vector(branch_start).lerp(Vector(end), rng.uniform(0.5, 0.85))
                    ang2 = ang + rng.uniform(-0.55, 0.55)
                    tip = (base.x + crown_r * rng.uniform(0.3, 0.45) * math.cos(ang2),
                           base.y + crown_r * rng.uniform(0.3, 0.45) * math.sin(ang2),
                           end[2] + rng.uniform(-0.06, 0.14) * scale)
                    parts.append(_branch(f"{name}_twig{i}_{k}", tuple(base), tip,
                                         0.026 * scale, 0.01 * scale, branch_mat))
            parts.append(_foliage_blob(f"{name}_droop{i}", end, crown_r * rng.uniform(0.26, 0.36),
                                       leaf("dark"), rng, jitter, subdivisions=0))
        for i in range(layers):
            t = i / max(1, layers - 1)
            radius = crown_r * (1.18 - 0.74 * t) * rng.uniform(0.88, 1.12)
            depth = total_h / layers * rng.uniform(1.45, 1.85)
            cz = trunk_h + total_h * (0.14 + 0.80 * t)
            drift = lean * (0.5 + t)  # 越往上越偏，剪影不对称
            center = (drift.x + rng.uniform(-0.07, 0.07) * scale,
                      drift.y + rng.uniform(-0.07, 0.07) * scale, cz)
            tier = "dark" if t < 0.3 else ("mid" if t < 0.85 else "light")
            parts.append(_pine_skirt(f"{name}_crown{i}", center, radius, depth, leaf(tier), rng, jitter))
            for k in range(2):
                ang = rng.uniform(0, math.tau)
                parts.append(_foliage_blob(
                    f"{name}_rim{i}_{k}",
                    (center[0] + radius * 0.92 * math.cos(ang),
                     center[1] + radius * 0.92 * math.sin(ang),
                     cz - depth * rng.uniform(0.42, 0.58)),
                    radius * rng.uniform(0.15, 0.21), leaf("dark" if tier != "dark" else "mid"),
                    rng, jitter, subdivisions=0))
            if variant == "snow" and i >= layers - 3:  # 上层裙面积雪
                cap = _pine_skirt(f"{name}_snow{i}", (center[0], center[1], cz + depth * 0.16),
                                  radius * 0.78, depth * 0.55,
                                  _material("LP_SnowCap", "#f2f4f6"), rng, jitter * 0.5)
                parts.append(cap)
        # 树梢小叶簇，不收成尖锥
        top_z = trunk_h + total_h * 0.98
        parts.append(_foliage_blob(f"{name}_tip", (lean.x * 1.6, lean.y * 1.6, top_z),
                                   crown_r * 0.30, leaf("light"), rng, jitter, subdivisions=0))
    return parts, "vegetation"


def _house(name, params, rng, scale):
    w = float(params.get("width") or 5.0) * scale
    d = float(params.get("depth") or 4.0) * scale
    wall_h = float(params.get("wall_height") or 2.8) * scale
    roof_h = float(params.get("roof_height") or 1.8) * scale
    details = params.get("details", True) is not False
    wall_mat = _pool_material("Wall", WALLS, rng, params.get("wall_color"))
    roof_mat = _pool_material("Roof", ROOFS, rng, params.get("roof_color"))
    trim_mat = _material("LP_Trim", str(params.get("trim_color") or "#ffffff"))
    stone_mat = _pool_material("Stone", ROCKS, rng)
    parts = []
    base_h = 0.35 * scale
    # 地基石座 + 墙体（墙体坐在地基上）
    parts.append(_box(f"{name}_foundation", (0, 0, base_h / 2), (w + 0.3 * scale, d + 0.3 * scale, base_h),
                      stone_mat, "building"))
    parts.append(_box(f"{name}_walls", (0, 0, base_h + wall_h / 2), (w, d, wall_h), wall_mat, "building"))
    top = base_h + wall_h
    # 屋顶三棱柱：屋檐四边出挑
    eave = 0.45 * scale
    hw, hd = w / 2 + eave, d / 2 + eave
    verts = [(-hw, -hd, 0), (hw, -hd, 0), (hw, hd, 0), (-hw, hd, 0), (-hw, 0, roof_h), (hw, 0, roof_h)]
    faces = [(0, 1, 5, 4), (3, 2, 5, 4), (0, 4, 3), (1, 2, 5), (0, 3, 2, 1)]
    mesh = bpy.data.meshes.new(f"{name}_roof")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    roof_obj = bpy.data.objects.new(f"{name}_roof", mesh)
    bpy.context.scene.collection.objects.link(roof_obj)
    roof_obj.location = (0, 0, top)
    mesh.materials.append(roof_mat)
    parts.append(_finish(_flat(roof_obj), "building"))
    if details:
        # 屋脊梁 + 山墙封板下沿横梁
        parts.append(_cylinder(f"{name}_ridge", (0, 0, top + roof_h), 0.09 * scale, w + 2 * eave,
                               roof_mat, "building", vertices=6, rotation=(0, math.pi / 2, 0)))
        # 烟囱（随机一侧）+ 顶盖
        cx = rng.choice((-1, 1)) * w * rng.uniform(0.22, 0.34)
        parts.append(_box(f"{name}_chimney", (cx, 0, top + roof_h * 0.72),
                          (0.5 * scale, 0.5 * scale, roof_h * 0.95), stone_mat, "building"))
        parts.append(_box(f"{name}_chimney_cap", (cx, 0, top + roof_h * 0.72 + roof_h * 0.52),
                          (0.66 * scale, 0.66 * scale, 0.12 * scale), roof_mat, "building"))
    # 正面朝 -Y：门框→门→把手→台阶；窗框→玻璃→十字棂→窗台→（可选百叶/雨棚）
    front_y = -d / 2
    door_mat = _material(f"LP_Door_{str(params.get('door_color') or '#6b4a2f').lstrip('#')}",
                         str(params.get("door_color") or "#6b4a2f"))
    glass_mat = _material("LP_WindowGlass", str(params.get("window_color") or "#9fd4e8"), roughness=0.25)
    door_x = rng.uniform(-0.12, 0.12) * w
    if details:
        parts.append(_box(f"{name}_doorframe", (door_x, front_y - 0.03, base_h + 1.05 * scale),
                          (1.14 * scale, 0.08, 2.24 * scale), trim_mat, "building"))
    parts.append(_box(f"{name}_door", (door_x, front_y - 0.06, base_h + 1.0 * scale),
                      (0.95 * scale, 0.07, 2.0 * scale), door_mat, "building"))
    if details:
        parts.append(_ico(f"{name}_knob", (door_x + 0.34 * scale, front_y - 0.13, base_h + 1.0 * scale),
                          0.045 * scale, _material("LP_Brass", "#c9a227"), "building"))
        for i, (sw, sz) in enumerate(((1.5, 0.12), (1.2, 0.24))):
            parts.append(_box(f"{name}_step{i}", (door_x, front_y - (0.42 - i * 0.16) * scale, sz * scale / 2 + 0.02),
                              (sw * scale, 0.42 * scale, sz * scale), stone_mat, "building"))
        if params.get("awning", rng.random() < 0.5):
            parts.append(_box(f"{name}_awning", (door_x, front_y - 0.42 * scale, base_h + 2.32 * scale),
                              (1.5 * scale, 0.85 * scale, 0.07 * scale), roof_mat, "building",
                              rotation=(math.radians(-18), 0, 0)))

    def window(cx, cy, cz, rot_z, label):
        """一组窗：框/玻璃/十字棂/窗台，rot_z 决定朝向（0=正面 -Y）。"""
        cos_r, sin_r = math.cos(rot_z), math.sin(rot_z)

        def place(dx, dy):
            return (cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r)

        group = []
        if details:
            px, py = place(0, -0.03)
            group.append(_box(f"{name}_{label}frame", (px, py, cz), (1.04 * scale, 0.08, 1.14 * scale),
                              trim_mat, "building", rotation=(0, 0, rot_z)))
        px, py = place(0, -0.06)
        group.append(_box(f"{name}_{label}", (px, py, cz), (0.88 * scale, 0.07, 0.98 * scale),
                          glass_mat, "building", rotation=(0, 0, rot_z)))
        if details:
            px, py = place(0, -0.10)
            group.append(_box(f"{name}_{label}mull_v", (px, py, cz), (0.06 * scale, 0.04, 0.98 * scale),
                              trim_mat, "building", rotation=(0, 0, rot_z)))
            group.append(_box(f"{name}_{label}mull_h", (px, py, cz), (0.88 * scale, 0.04, 0.06 * scale),
                              trim_mat, "building", rotation=(0, 0, rot_z)))
            px, py = place(0, -0.10)
            group.append(_box(f"{name}_{label}sill", (px, py, cz - 0.60 * scale),
                              (1.16 * scale, 0.18 * scale, 0.09 * scale), trim_mat, "building",
                              rotation=(0, 0, rot_z)))
            if rng.random() < 0.6:  # 百叶窗
                for side in (-1, 1):
                    px, py = place(side * 0.72 * scale, -0.04)
                    group.append(_box(f"{name}_{label}shutter{side}", (px, py, cz),
                                      (0.34 * scale, 0.05, 1.05 * scale), roof_mat, "building",
                                      rotation=(0, 0, rot_z)))
        return group

    win_z = base_h + wall_h * 0.58
    for side in (-1, 1):
        parts += window(side * w * 0.31, front_y, win_z, 0.0, f"window{side}")
    if details:  # 侧面各一扇，房子转到任何角度都有细节
        parts += window(-w / 2, 0, win_z, -math.pi / 2, "windowL")
        parts += window(w / 2, 0, win_z, math.pi / 2, "windowR")
        parts += window(0, d / 2, win_z, math.pi, "windowB")
    return parts, "building"


def _ribbon(name, pts, width, z_offset, colors, collection_key="terrain"):
    """沿折线生成带状面片，顶点色沿途渐变/斑驳。colors 与 pts 等长。"""
    verts, faces, vcolors = [], [], []
    for i, point in enumerate(pts):
        if i == 0:
            direction = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            direction = (pts[-1] - pts[-2]).normalized()
        else:
            direction = (pts[i + 1] - pts[i - 1]).normalized()
        side = Vector((-direction.y, direction.x, 0)).normalized() * (width / 2)
        verts.append(tuple(point + side + Vector((0, 0, z_offset))))
        verts.append(tuple(point - side + Vector((0, 0, z_offset))))
        vcolors.extend([colors[i], colors[i]])
        if i > 0:
            a = (i - 1) * 2
            faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    _set_vertex_colors(mesh, vcolors)
    mesh.materials.append(_vertex_color_material())
    return _finish(_flat(obj), collection_key, name)


# ------------------------------------------------------------------ 花海地铁（v0.5）
# 坐标约定：轨道/列车/站台长轴沿 X；站台正面朝 -Y（临轨道侧），
# 列车正面（车头）朝 +X。真实比例：轨距 1.435、车宽 2.8、车高 3.8、
# 站台面高出轨面约 1.05。track 原点在地面（轨面 z≈0.42），train 原点
# 在轨面（轮底 z=0），station_platform 原点在站台面下方地面、台面
# z=height（默认 1.47 ≈ 轨面 0.42 + 1.05）。


def _track(name, params, rng, scale):
    length = float(params.get("length") or 80.0) * scale
    gauge = float(params.get("gauge") or 1.435) * scale
    parts = []
    if params.get("ballast", True) is not False:
        # 道砟床：梯形棱柱，顶宽 3.2、底宽 4.2、高 0.15
        hw_t, hw_b, hl = 1.6 * scale, 2.1 * scale, length / 2
        verts = [(-hl, -hw_b, 0), (hl, -hw_b, 0), (hl, hw_b, 0), (-hl, hw_b, 0),
                 (-hl, -hw_t, 0.15 * scale), (hl, -hw_t, 0.15 * scale),
                 (hl, hw_t, 0.15 * scale), (-hl, hw_t, 0.15 * scale)]
        faces = [(0, 1, 5, 4), (3, 2, 6, 7), (4, 5, 6, 7), (0, 4, 7, 3), (1, 2, 6, 5)]
        parts.append(_mesh_obj(f"{name}_ballast", verts, faces,
                               _material("LP_Ballast", "#4a4540", roughness=1.0), "transit"))
        # 道砟碎石点缀
        for i in range(min(90, int(length))):
            r = rng.uniform(0.05, 0.13) * scale
            parts.append(_ico(f"{name}_stone{i}",
                              (rng.uniform(-hl, hl), rng.uniform(-1.7, 1.7) * scale, 0.15 * scale),
                              r, _pool_material("Rock", ROCKS, rng), "transit",
                              scale=(1.0, rng.uniform(0.8, 1.1), 0.6)))
    if params.get("sleepers", True) is not False:
        sleeper_mat = _material("LP_Sleeper", "#3d332a", roughness=1.0)
        count = max(2, int(length / (0.65 * scale)))
        for i in range(count):
            x = -length / 2 + length * (i + 0.5) / count
            parts.append(_box(f"{name}_sleeper{i}", (x, 0, 0.215 * scale),
                              (0.24 * scale, 2.5 * scale, 0.13 * scale), sleeper_mat, "transit",
                              rotation=(0, 0, rng.uniform(-0.01, 0.01))))
    rail_mat = _metal_material("#b8c0c8", roughness=0.25)
    for side in (-1, 1):  # 双钢轨：轨头亮面，轨面 z=0.42
        parts.append(_box(f"{name}_rail{side}", (0, side * gauge / 2, 0.35 * scale),
                          (length, 0.07 * scale, 0.14 * scale), rail_mat, "transit"))
        parts.append(_box(f"{name}_railfoot{side}", (0, side * gauge / 2, 0.29 * scale),
                          (length, 0.14 * scale, 0.02 * scale), rail_mat, "transit"))
    if params.get("third_rail"):
        parts.append(_box(f"{name}_thirdrail", (0, gauge / 2 + 0.55 * scale, 0.32 * scale),
                          (length, 0.09 * scale, 0.08 * scale),
                          _material("LP_ThirdRail", "#c9a227"), "transit"))
    return parts, "transit", {"rail_top_z": round(0.42 * scale, 3), "length": length, "gauge": gauge}


def _train(name, params, rng, scale):
    cars = max(1, min(int(params.get("cars") or 3), 8))
    car_len = float(params.get("car_length") or 18.0) * scale
    gap = 0.6 * scale
    total = cars * car_len + (cars - 1) * gap
    body_mat = _material(f"LP_TrainBody_{str(params.get('color') or '#dfe6ee').lstrip('#')}",
                         str(params.get("color") or "#dfe6ee"), roughness=0.35)
    accent = str(params.get("accent_color") or "#ff4fa3")
    accent_mat = _emissive_material(accent, 1.6, prefix="TrainStripe")
    dark_mat = _material("LP_TrainDark", "#23272e", roughness=0.7)
    window_mat = _emissive_material(str(params.get("window_color") or "#ffd9a0"), 1.8,
                                    prefix="TrainWindow")
    glass_dark = _glass_material("#1c2b3a", alpha=0.85)
    parts = []
    width, floor_z, roof_z = 2.8 * scale, 1.05 * scale, 3.8 * scale
    for car in range(cars):
        cx = -total / 2 + car_len / 2 + car * (car_len + gap)
        tag = f"{name}_car{car}"
        # 车体 + 椭圆车顶 + 下裙
        parts.append(_box(f"{tag}_body", (cx, 0, (floor_z + 3.25 * scale) / 2),
                          (car_len, width, 3.25 * scale - floor_z), body_mat, "transit"))
        roof = _cylinder(f"{tag}_roof", (cx, 0, 3.25 * scale), width / 2, car_len,
                         body_mat, "transit", vertices=16, rotation=(0, math.pi / 2, 0))
        # 圆柱绕 Y 转 90° 后局部 X 映射世界 Z：压 local X 才是压低车顶弧高
        roof.scale = (0.38, 1.0, 1.0)
        parts.append(roof)
        parts.append(_box(f"{tag}_skirt", (cx, 0, 0.72 * scale),
                          (car_len * 0.96, width * 0.88, 0.7 * scale), dark_mat, "transit"))
        for side in (-1, 1):
            sy = side * (width / 2 + 0.012 * scale)
            # 发光车窗带 + 窗柱分隔
            parts.append(_box(f"{tag}_windows{side}", (cx, sy, 2.45 * scale),
                              (car_len * 0.92, 0.03 * scale, 0.85 * scale), window_mat, "transit"))
            pillars = int(car_len / (1.8 * scale))
            for i in range(pillars + 1):
                px = cx - car_len * 0.46 + car_len * 0.92 * i / pillars
                parts.append(_box(f"{tag}_pillar{side}_{i}", (px, sy, 2.45 * scale),
                                  (0.14 * scale, 0.045 * scale, 0.9 * scale), body_mat, "transit"))
            # 霓虹色带（窗下）+ 车门（每节 4 对双开门）
            parts.append(_box(f"{tag}_stripe{side}", (cx, sy, 1.82 * scale),
                              (car_len * 0.96, 0.03 * scale, 0.22 * scale), accent_mat, "transit"))
            for d in range(4):
                dx = cx - car_len * 0.375 + d * car_len * 0.25
                parts.append(_box(f"{tag}_door{side}_{d}", (dx, sy, 2.02 * scale),
                                  (1.3 * scale, 0.035 * scale, 1.9 * scale), glass_dark, "transit"))
                parts.append(_box(f"{tag}_doorseam{side}_{d}", (dx, sy + side * 0.01, 2.02 * scale),
                                  (0.05 * scale, 0.04 * scale, 1.9 * scale), body_mat, "transit"))
        # 转向架 + 轮对（轮底 z=0 落在轨面）
        for bogie in (-1, 1):
            bx = cx + bogie * car_len * 0.34
            parts.append(_box(f"{tag}_bogie{bogie}", (bx, 0, 0.48 * scale),
                              (2.4 * scale, 2.0 * scale, 0.5 * scale), dark_mat, "transit"))
            for wx in (-0.85, 0.85):
                for side in (-1, 1):
                    parts.append(_cylinder(f"{tag}_wheel{bogie}_{wx}_{side}",
                                           (bx + wx * scale, side * 0.7175 * scale, 0.42 * scale),
                                           0.42 * scale, 0.1 * scale, _metal_material("#555c63"),
                                           "transit", vertices=14, rotation=(math.pi / 2, 0, 0)))
        if car < cars - 1:  # 车间风挡
            parts.append(_box(f"{tag}_gangway", (cx + car_len / 2 + gap / 2, 0, 2.1 * scale),
                              (gap, width * 0.8, 2.2 * scale), dark_mat, "transit"))
    # 车头（+X 端）：流线斜面 + 前挡风玻璃 + 车灯 + 目的地牌
    front_x = total / 2
    nose_verts = [(0, -width / 2, floor_z), (0, width / 2, floor_z),
                  (0, width / 2, 3.25 * scale), (0, -width / 2, 3.25 * scale),
                  (1.1 * scale, -width * 0.42, floor_z + 0.25 * scale),
                  (1.1 * scale, width * 0.42, floor_z + 0.25 * scale),
                  (0.55 * scale, width * 0.46, 3.1 * scale),
                  (0.55 * scale, -width * 0.46, 3.1 * scale)]
    nose_faces = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
                  (4, 5, 6, 7), (0, 3, 2, 1)]
    parts.append(_mesh_obj(f"{name}_nose", nose_verts, nose_faces, body_mat, "transit",
                           location=(front_x, 0, 0)))
    parts.append(_box(f"{name}_windshield", (front_x + 0.62 * scale, 0, 2.62 * scale),
                      (0.06 * scale, width * 0.78, 0.95 * scale), glass_dark, "transit",
                      rotation=(0, math.radians(-14), 0)))
    parts.append(_box(f"{name}_frontstripe", (front_x + 1.02 * scale, 0, 1.82 * scale),
                      (0.06 * scale, width * 0.84, 0.22 * scale), accent_mat, "transit"))
    for side in (-1, 1):
        parts.append(_cylinder(f"{name}_headlight{side}",
                               (front_x + 1.08 * scale, side * width * 0.32, 1.45 * scale),
                               0.14 * scale, 0.06 * scale,
                               _emissive_material("#fff3c4", 4.0, prefix="Headlight"),
                               "transit", vertices=12, rotation=(0, math.pi / 2, 0)))
        parts.append(_cylinder(f"{name}_taillight{side}",
                               (-front_x - 0.03 * scale, side * width * 0.32, 1.6 * scale),
                               0.11 * scale, 0.06 * scale,
                               _emissive_material("#ff2a3c", 3.0, prefix="Taillight"),
                               "transit", vertices=12, rotation=(0, math.pi / 2, 0)))
    sign = str(params.get("sign_text") or "BLOOMLINE")
    if sign:
        parts.append(_text_part(f"{name}_dest", sign,
                                (front_x + 0.72 * scale, 0, 3.32 * scale), 0.34 * scale,
                                _emissive_material(accent, 3.0, prefix="Neon"), "transit",
                                rotation=(math.pi / 2, 0, math.pi / 2), extrude=0.015 * scale))
    # 受电弓（中间车车顶）
    if params.get("pantograph", True) is not False:
        px = -total / 2 + car_len / 2 + (cars // 2) * (car_len + gap)
        for side in (-1, 1):
            parts.append(_box(f"{name}_panto_arm{side}", (px, side * 0.5 * scale, 4.05 * scale),
                              (1.5 * scale, 0.06 * scale, 0.06 * scale), dark_mat, "transit",
                              rotation=(0, math.radians(24 * side), 0)))
        parts.append(_box(f"{name}_panto_bar", (px, 0, 4.38 * scale),
                          (0.08 * scale, 1.9 * scale, 0.06 * scale), dark_mat, "transit"))
    return parts, "transit", {"cars": cars, "total_length": round(total, 2),
                              "hint_extra": "列车原点在轨面：放在 track 上时 location z=轨面高（默认轨道 0.42）。"}


def _station_platform(name, params, rng, scale):
    length = float(params.get("length") or 60.0) * scale
    depth = float(params.get("depth") or 6.0) * scale
    height = float(params.get("height") or 1.47) * scale  # 台面高（轨面 0.42 + 1.05）
    accent = str(params.get("accent_color") or "#ff4fa3")
    accent_mat = _emissive_material(accent, 2.2, prefix="Neon")
    concrete = _material("LP_Platform", str(params.get("color") or "#565d68"), roughness=0.85)
    dark_mat = _material("LP_StationDark", "#23272e", roughness=0.7)
    parts = []
    # 站台台体 + 台面铺装 + 黄色警戒线 + 盲道条
    parts.append(_box(f"{name}_slab", (0, 0, height / 2), (length, depth, height), concrete, "transit"))
    parts.append(_box(f"{name}_floor", (0, 0, height + 0.02 * scale),
                      (length, depth, 0.04 * scale),
                      _material("LP_PlatformFloor", "#3c424c", roughness=0.6), "transit"))
    front_y = -depth / 2
    parts.append(_box(f"{name}_warning", (0, front_y + 0.45 * scale, height + 0.05 * scale),
                      (length, 0.28 * scale, 0.02 * scale),
                      _emissive_material("#ffd23e", 0.7, prefix="Warning"), "transit"))
    parts.append(_box(f"{name}_tactile", (0, front_y + 0.95 * scale, height + 0.05 * scale),
                      (length, 0.3 * scale, 0.02 * scale),
                      _material("LP_Tactile", "#c9a227"), "transit"))
    # 屏蔽门：玻璃幕墙 + 立柱 + 顶部灯带，滑动门位置框线
    if params.get("screen_doors", True) is not False:
        door_y = front_y + 0.22 * scale
        glass = _glass_material("#7fd4e8", alpha=0.30)
        parts.append(_box(f"{name}_screen_glass", (0, door_y, height + 1.15 * scale),
                          (length * 0.98, 0.04 * scale, 2.3 * scale), glass, "transit"))
        parts.append(_box(f"{name}_screen_top", (0, door_y, height + 2.42 * scale),
                          (length * 0.98, 0.16 * scale, 0.24 * scale), dark_mat, "transit"))
        parts.append(_box(f"{name}_screen_light", (0, door_y - 0.1 * scale, height + 2.42 * scale),
                          (length * 0.98, 0.04 * scale, 0.1 * scale), accent_mat, "transit"))
        parts.append(_box(f"{name}_screen_base", (0, door_y, height + 0.12 * scale),
                          (length * 0.98, 0.14 * scale, 0.24 * scale), dark_mat, "transit"))
        segments = max(4, int(length / (3.0 * scale)))
        for i in range(segments + 1):
            x = -length * 0.49 + length * 0.98 * i / segments
            parts.append(_box(f"{name}_mullion{i}", (x, door_y, height + 1.27 * scale),
                              (0.12 * scale, 0.1 * scale, 2.54 * scale),
                              _metal_material("#aab4be"), "transit"))
    # 立柱 + 吊顶/雨棚 + 灯带
    canopy_z = height + 4.1 * scale
    if params.get("columns", True) is not False:
        col_count = max(2, int(length / (10.0 * scale)) + 1)
        for i in range(col_count):
            x = -length / 2 + length * i / (col_count - 1)
            parts.append(_cylinder(f"{name}_column{i}", (x, depth / 2 - 0.9 * scale, (height + canopy_z) / 2),
                                   0.26 * scale, canopy_z - height,
                                   _metal_material("#6b7682"), "transit", vertices=12))
            parts.append(_cylinder(f"{name}_column_ring{i}", (x, depth / 2 - 0.9 * scale, height + 1.6 * scale),
                                   0.30 * scale, 0.12 * scale, accent_mat, "transit", vertices=12))
    if params.get("canopy", True) is not False:
        parts.append(_box(f"{name}_canopy", (0, 0.3 * scale, canopy_z),
                          (length + 1.0 * scale, depth + 1.6 * scale, 0.18 * scale), dark_mat, "transit"))
        for strip_y in (-depth * 0.28, depth * 0.22):
            parts.append(_box(f"{name}_lightstrip{strip_y}", (0, strip_y, canopy_z - 0.12 * scale),
                              (length * 0.96, 0.18 * scale, 0.05 * scale),
                              _emissive_material("#cfeaff", 3.2, prefix="CeilingLight"), "transit"))
        parts.append(_box(f"{name}_canopy_edge", (0, -depth / 2 - 0.45 * scale, canopy_z - 0.05 * scale),
                          (length + 1.0 * scale, 0.08 * scale, 0.16 * scale), accent_mat, "transit"))
    # 后墙 + 广告灯箱
    wall_y = depth / 2 - 0.15 * scale
    parts.append(_box(f"{name}_backwall", (0, wall_y, height + 1.9 * scale),
                      (length, 0.3 * scale, 3.8 * scale),
                      _material("LP_StationWall", "#2c313a", roughness=0.8), "transit"))
    ad_count = max(0, int(params.get("ad_boxes") if params.get("ad_boxes") is not None else 6))
    ad_colors = ["#ff8fc7", "#38bdf8", "#a78bfa", "#ffd9a0", "#7dd8c3", "#f472b6"]
    for i in range(ad_count):
        x = -length / 2 + length * (i + 0.5) / max(1, ad_count)
        parts.append(_box(f"{name}_adframe{i}", (x, wall_y - 0.2 * scale, height + 1.9 * scale),
                          (3.4 * scale, 0.1 * scale, 2.1 * scale), dark_mat, "transit"))
        parts.append(_box(f"{name}_ad{i}", (x, wall_y - 0.27 * scale, height + 1.9 * scale),
                          (3.1 * scale, 0.06 * scale, 1.85 * scale),
                          _emissive_material(ad_colors[i % len(ad_colors)], 1.5, prefix="AdBox"),
                          "transit"))
    # 吊挂站名牌（双面发光字）
    sign_text = str(params.get("sign_text") or "花海站 BLOOMLINE")
    sign_color = str(params.get("sign_color") or accent)
    if sign_text:
        for sx in (-length * 0.28, 0.0, length * 0.28):
            sign_z = height + 3.1 * scale
            parts.append(_box(f"{name}_signbox{sx}", (sx, -depth * 0.12, sign_z),
                              (7.2 * scale, 0.22 * scale, 1.05 * scale), dark_mat, "transit"))
            parts.append(_box(f"{name}_signtrim{sx}", (sx, -depth * 0.12, sign_z - 0.58 * scale),
                              (7.2 * scale, 0.24 * scale, 0.07 * scale), accent_mat, "transit"))
            for side, rot in ((-1, (math.pi / 2, 0, 0)), (1, (math.pi / 2, 0, math.pi))):
                parts.append(_text_part(f"{name}_sign{sx}_{side}", sign_text,
                                        (sx, -depth * 0.12 + side * 0.15 * scale, sign_z),
                                        0.62 * scale,
                                        _emissive_material(sign_color, 3.2, prefix="Neon"),
                                        "transit", rotation=rot, extrude=0.02 * scale))
            for rod_x in (-2.6, 2.6):
                parts.append(_cylinder(f"{name}_signrod{sx}_{rod_x}",
                                       (sx + rod_x * scale, -depth * 0.12, (sign_z + canopy_z) / 2),
                                       0.03 * scale, canopy_z - sign_z, dark_mat, "transit", vertices=6))
    # 长椅
    for i in range(max(1, int(length / (12.0 * scale)))):
        bx = -length / 2 + length * (i + 0.5) / max(1, int(length / (12.0 * scale)))
        parts.append(_box(f"{name}_bench{i}", (bx, depth / 2 - 1.7 * scale, height + 0.45 * scale),
                          (2.6 * scale, 0.55 * scale, 0.1 * scale),
                          _material("LP_Bench", "#8a6a45"), "transit"))
        for leg_x in (-1.05, 1.05):
            parts.append(_box(f"{name}_benchleg{i}_{leg_x}",
                              (bx + leg_x * scale, depth / 2 - 1.7 * scale, height + 0.22 * scale),
                              (0.12 * scale, 0.5 * scale, 0.44 * scale), dark_mat, "transit"))
    return parts, "transit", {"length": length, "platform_height": height,
                              "hint_extra": "站台正面朝 -Y：临轨道时 location y=1.6+depth/2（默认 depth=6 → y=4.6），"
                                            "台面 z=1.47 与默认轨道+列车对齐。"}


def _neon_sign(name, params, rng, scale):
    text = str(params.get("text") or params.get("sign_text") or "BLOOMLINE")
    color = str(params.get("color") or "#ff4fa3")
    size = float(params.get("size") or 1.1) * scale
    parts = []
    # 估算牌面宽度：汉字约 1 字宽、拉丁字母约 0.62 字宽
    units = sum(1.0 if ord(ch) > 0x2E7F else 0.62 for ch in text)
    board_w = units * size + 0.7 * scale
    board_h = size * 1.55
    if params.get("backing", True) is not False:
        parts.append(_box(f"{name}_board", (0, 0.1 * scale, board_h / 2),
                          (board_w, 0.14 * scale, board_h),
                          _material("LP_NeonBoard", "#14161c", roughness=0.6), "transit"))
        frame_mat = _emissive_material(color, 2.6, prefix="Neon")
        for edge_z in (0.05 * scale, board_h - 0.05 * scale):
            parts.append(_box(f"{name}_frame_h{edge_z}", (0, 0.0, edge_z),
                              (board_w, 0.06 * scale, 0.07 * scale), frame_mat, "transit"))
        for edge_x in (-board_w / 2 + 0.05 * scale, board_w / 2 - 0.05 * scale):
            parts.append(_box(f"{name}_frame_v{edge_x}", (edge_x, 0.0, board_h / 2),
                              (0.07 * scale, 0.06 * scale, board_h), frame_mat, "transit"))
    parts.append(_text_part(f"{name}_text", text, (0, -0.06 * scale, board_h / 2), size,
                            _emissive_material(color, float(params.get("glow_strength") or 3.5),
                                               prefix="Neon"),
                            "transit", extrude=0.04 * scale))
    return parts, "transit", {"text": text, "board_width": round(board_w, 2)}


def _tunnel_arch(name, params, rng, scale):
    length = float(params.get("length") or 70.0) * scale
    radius = float(params.get("radius") or 7.0) * scale
    segments = 20
    verts, faces = [], []
    for x in (-length / 2, length / 2):
        for i in range(segments + 1):
            ang = math.pi * i / segments  # 0..pi：+Y 地面 → 拱顶 → -Y 地面
            verts.append((x, radius * math.cos(ang), radius * math.sin(ang)))
    for i in range(segments):
        a, b = i, segments + 1 + i
        faces.append((a, b, b + 1, a + 1))
    shell = _mesh_obj(f"{name}_shell", verts, faces,
                      _material("LP_Tunnel", str(params.get("color") or "#2a2e38"), roughness=0.9),
                      "transit")
    # 壳体加厚（solidify 后应用），内壁才有实体感
    modifier = shell.modifiers.new("thickness", type="SOLIDIFY")
    modifier.thickness = 0.25 * scale
    try:
        helpers.apply_modifier(shell, modifier)
    except Exception:
        pass
    parts = [shell]
    if params.get("rings", True) is not False:
        ring_mat = _emissive_material(str(params.get("accent_color") or "#22d3ee"), 2.4,
                                      prefix="Neon")
        ring_count = max(2, int(length / (8.0 * scale)))
        for i in range(ring_count + 1):
            x = -length / 2 + length * i / ring_count
            bpy.ops.mesh.primitive_torus_add(major_radius=radius - 0.12 * scale,
                                             minor_radius=0.055 * scale,
                                             major_segments=36, minor_segments=6,
                                             location=(x, 0, 0), rotation=(0, math.pi / 2, 0))
            ring = bpy.context.view_layer.objects.active
            ring.data.materials.append(ring_mat)
            parts.append(_finish(ring, "transit", f"{name}_ring{i}"))
    return parts, "transit", {"length": length, "radius": radius,
                              "hint_extra": "拱顶圆心在原点地面：罩住轨道+站台时 location y≈2、radius≥7。"}


# ------------------------------------------------------------------ 古典建筑（v0.7）
# 坐标约定：原点在底部中心，正面朝 -Y（与 house 一致），长轴沿 X。
# 构件都是风格化低多边形：柱式/穹顶/拱门只抓剪影与比例，不是测绘复刻。
# 石材走有限色板材质池，color 可覆盖主色；dome 壳体用 dome_color。

STONES = ["#e8dcc4", "#ded0b4", "#f0e6d2", "#d8c8a8", "#e2d4ba"]


def _stone_materials(params, rng):
    stone = _pool_material("StoneArch", STONES, rng, params.get("color"))
    trim = _material("LP_StoneTrim", str(params.get("trim_color") or "#f6efdd"))
    return stone, trim


def _beam(name, p1, p2, radius, material, collection_key="architecture", vertices=6):
    """两点间圆柱（穹顶肋、斜撑）：中点定位 + 四元数对齐 Z 轴到方向。"""
    a, b = Vector(p1), Vector(p2)
    direction = b - a
    length = direction.length
    if length < 1e-6:
        return None
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=length,
                                        location=tuple((a + b) / 2))
    obj = bpy.context.view_layer.objects.active
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(direction.normalized())
    obj.data.materials.append(material)
    return _finish(_flat(obj), collection_key, name)


def _smooth(obj):
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def _fluted_shaft(name, cx, cy, z0, z1, r_bottom, r_top, material, flutes=16):
    """凹槽柱身：半径随角度正弦调制的手工网格，上下封口藏在柱础/柱头里。"""
    segments = flutes * 5
    verts, faces = [], []
    for z, radius in ((z0, r_bottom), (z1, r_top)):
        for i in range(segments):
            ang = math.tau * i / segments
            r = radius * (0.965 + 0.035 * math.cos(flutes * ang))
            verts.append((cx + r * math.cos(ang), cy + r * math.sin(ang), z))
    for i in range(segments):
        a, b = i, segments + i
        faces.append((a, (i + 1) % segments, segments + (i + 1) % segments, b))
    faces.append(tuple(range(segments - 1, -1, -1)))
    faces.append(tuple(range(segments, 2 * segments)))
    return _smooth(_mesh_obj(name, verts, faces, material, "architecture"))


def _column_parts(prefix, cx, cy, height, radius, style, stone, trim):
    """一根柱的部件清单（柱础→柱身→柱头），总高恰为 height，底在 z=0。"""
    parts = []
    base_h = min(0.55 * radius + 0.12, height * 0.10)
    cap_h = min(0.85 * radius + 0.12, height * 0.13)
    if style == "plain":
        base_h = cap_h = min(0.3 * radius + 0.06, height * 0.05)
    # 柱础：方座 + 圆台
    parts.append(_box(f"{prefix}_plinth", (cx, cy, base_h * 0.28),
                      (radius * 2.7, radius * 2.7, base_h * 0.56), stone, "architecture"))
    parts.append(_cylinder(f"{prefix}_base", (cx, cy, base_h * 0.78), radius * 1.32,
                           base_h * 0.5, trim, "architecture", vertices=20,
                           radius_top=radius * 1.08))
    shaft_z0, shaft_z1 = base_h, height - cap_h
    if style == "plain":
        parts.append(_smooth(_cylinder(f"{prefix}_shaft", (cx, cy, (shaft_z0 + shaft_z1) / 2),
                                       radius, shaft_z1 - shaft_z0, stone, "architecture",
                                       vertices=24, radius_top=radius * 0.88)))
    else:
        parts.append(_fluted_shaft(f"{prefix}_shaft", cx, cy, shaft_z0, shaft_z1,
                                   radius, radius * 0.86, stone))
    cap_z = shaft_z1
    if style == "corinthian":
        # 钟形柱头 + 一圈叶饰小锥 + 顶板
        parts.append(_cylinder(f"{prefix}_bell", (cx, cy, cap_z + cap_h * 0.42),
                               radius * 0.88, cap_h * 0.84, trim, "architecture",
                               vertices=20, radius_top=radius * 1.38))
        for i in range(8):
            ang = math.tau * i / 8
            parts.append(_cone(f"{prefix}_leaf{i}",
                               (cx + radius * 1.02 * math.cos(ang),
                                cy + radius * 1.02 * math.sin(ang), cap_z + cap_h * 0.34),
                               radius * 0.30, cap_h * 0.62, trim, "architecture", vertices=5,
                               rotation=(0.5 * math.sin(ang), -0.5 * math.cos(ang), 0)))
    elif style == "ionic":
        # 涡卷：正面左右两个横置圆盘 + 薄顶板
        parts.append(_cylinder(f"{prefix}_echinus", (cx, cy, cap_z + cap_h * 0.30),
                               radius * 0.92, cap_h * 0.6, trim, "architecture",
                               vertices=20, radius_top=radius * 1.18))
        for side in (-1, 1):
            parts.append(_cylinder(f"{prefix}_volute{side}",
                                   (cx + side * radius * 0.95, cy - radius * 0.72,
                                    cap_z + cap_h * 0.62),
                                   radius * 0.42, radius * 0.34, trim, "architecture",
                                   vertices=14, rotation=(math.pi / 2, 0, 0)))
    elif style == "doric":
        parts.append(_cylinder(f"{prefix}_echinus", (cx, cy, cap_z + cap_h * 0.32),
                               radius * 0.90, cap_h * 0.64, trim, "architecture",
                               vertices=20, radius_top=radius * 1.30))
    # 顶板（abacus）：所有柱式都有，plain 更薄
    parts.append(_box(f"{prefix}_abacus", (cx, cy, height - cap_h * 0.10),
                      (radius * 2.75, radius * 2.75, cap_h * 0.20), trim, "architecture"))
    return parts


def _column(name, params, rng, scale):
    height = float(params.get("height") or 6.0) * scale
    radius = float(params.get("radius") or 0.45) * scale
    style = str(params.get("style") or "doric").lower()
    if style not in ("doric", "ionic", "corinthian", "plain"):
        style = "doric"
    stone, trim = _stone_materials(params, rng)
    parts = _column_parts(name, 0, 0, height, radius, style, stone, trim)
    return parts, "architecture", {"height": round(height, 3), "radius": round(radius, 3),
                                   "style": style}


def _entablature(parts, prefix, cx, cy, z, length, depth, stone, trim, rot_z=0.0):
    """檐部三层：额枋/中楣/檐口，rot_z 供弧形柱廊逐段转角。"""
    cos_r, sin_r = math.cos(rot_z), math.sin(rot_z)

    def place(dx, dy):
        return (cx + dx * cos_r - dy * sin_r, cy + dx * sin_r + dy * cos_r)

    for label, dz, h, extra, mat in (("architrave", 0.16, 0.32, 0.0, stone),
                                     ("frieze", 0.47, 0.30, 0.08, trim),
                                     ("cornice", 0.74, 0.24, 0.34, stone)):
        px, py = place(0, 0)
        parts.append(_box(f"{prefix}_{label}", (px, py, z + dz),
                          (length, depth + extra, h), mat, "architecture",
                          rotation=(0, 0, rot_z)))
    return z + 0.86


def _colonnade(name, params, rng, scale):
    count = max(2, min(int(params.get("count") or 8), 64))
    spacing = float(params.get("spacing") or 3.0) * scale
    height = float(params.get("height") or 6.0) * scale
    radius = float(params.get("radius") or 0.45) * scale
    style = str(params.get("style") or "corinthian").lower()
    if style not in ("doric", "ionic", "corinthian", "plain"):
        style = "corinthian"
    arc_radius = float(params.get("arc_radius") or 0.0) * scale
    stone, trim = _stone_materials(params, rng)
    parts = []
    step_h = 0.30 * scale
    if arc_radius > spacing:
        # 弧形柱廊（圣彼得广场式）：柱沿圆弧排布，檐部逐段连接柱顶。
        # 圆心在 +Y 方向 arc_radius 处，柱廊向 -Y 凸出，正面朝圆心外侧。
        arc_angle = math.radians(float(params.get("arc_angle") or 90.0))
        positions = []
        for i in range(count):
            ang = -arc_angle / 2 + arc_angle * i / (count - 1)
            x = arc_radius * math.sin(ang)
            y = arc_radius * (1 - math.cos(ang))
            positions.append((x, y, ang))
            col = _column_parts(f"{name}_col{i}", x, y, height, radius, style, stone, trim)
            for part in col:
                part.location.z += step_h
            parts += col
        for i in range(count - 1):
            (x1, y1, _), (x2, y2, _) = positions[i], positions[i + 1]
            # 段长只比弦长多一点：重叠太多相邻段顶面共面会 z-fighting 发黑
            seg_len = math.hypot(x2 - x1, y2 - y1) * 1.04
            rot = math.atan2(y2 - y1, x2 - x1)
            _entablature(parts, f"{name}_ent{i}", (x1 + x2) / 2, (y1 + y2) / 2,
                         step_h + height, seg_len, radius * 2.4, stone, trim, rot_z=rot)
            parts.append(_box(f"{name}_step{i}", ((x1 + x2) / 2, (y1 + y2) / 2, step_h / 2),
                              (seg_len, radius * 4.2, step_h), stone, "architecture",
                              rotation=(0, 0, rot)))
        length = arc_radius * arc_angle
        extra = {"count": count, "arc_radius": round(arc_radius, 3),
                 "hint_extra": "弧形柱廊圆心在 +Y 方向 arc_radius 处；围广场时把圆心对准广场中心再旋转整体。"}
    else:
        length = (count - 1) * spacing
        for i in range(count):
            x = -length / 2 + i * spacing
            col = _column_parts(f"{name}_col{i}", x, 0, height, radius, style, stone, trim)
            for part in col:
                part.location.z += step_h
            parts += col
        parts.append(_box(f"{name}_stylobate", (0, 0, step_h / 2),
                          (length + radius * 4.4, radius * 4.4, step_h), stone, "architecture"))
        _entablature(parts, name, 0, 0, step_h + height, length + radius * 3.4,
                     radius * 2.4, stone, trim)
        extra = {"count": count, "length": round(length + radius * 3.4, 3)}
    extra.update({"height": round(step_h + height + 0.86, 3), "style": style})
    return parts, "architecture", extra


def _earclip(points):
    """简单多边形耳切三角化（points 为 XZ 平面点列，返回三角形下标）。"""
    pts = list(points)
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
               for i in range(len(pts)))
    order = list(range(len(pts)))
    if area < 0:
        order.reverse()

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside(p, a, b, c):
        return cross(a, b, p) > 1e-9 and cross(b, c, p) > 1e-9 and cross(c, a, p) > 1e-9

    triangles, guard = [], 0
    while len(order) > 3 and guard < 10000:
        guard += 1
        clipped = False
        for i in range(len(order)):
            ia, ib, ic = order[i - 1], order[i], order[(i + 1) % len(order)]
            a, b, c = pts[ia], pts[ib], pts[ic]
            if cross(a, b, c) <= 1e-9:
                continue
            if any(inside(pts[j], a, b, c) for j in order if j not in (ia, ib, ic)):
                continue
            triangles.append((ia, ib, ic))
            order.pop(i)
            clipped = True
            break
        if not clipped:
            break
    if len(order) == 3:
        triangles.append(tuple(order))
    return triangles


def _extrude_profile(name, points_xz, depth, material, y_center=0.0):
    """XZ 平面轮廓沿 Y 挤出（拱门/三角楣）：前后盖面耳切 + 侧壁。"""
    n = len(points_xz)
    verts = [(x, y_center - depth / 2, z) for x, z in points_xz]
    verts += [(x, y_center + depth / 2, z) for x, z in points_xz]
    faces = []
    for a, b, c in _earclip(points_xz):
        faces.append((a, c, b))            # 前盖面朝 -Y
        faces.append((a + n, b + n, c + n))  # 后盖面朝 +Y
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, j + n, i + n))
    return _mesh_obj(name, verts, faces, material, "architecture")


def _arch(name, params, rng, scale):
    width = float(params.get("width") or 7.0) * scale
    height = float(params.get("height") or 8.0) * scale
    depth = float(params.get("depth") or 1.4) * scale
    opening_w = float(params.get("opening_width") or width * 0.46)
    opening_w = min(opening_w * (scale if params.get("opening_width") else 1.0), width * 0.8)
    spring = float(params.get("spring_height") or height * 0.52)
    spring = min(spring * (scale if params.get("spring_height") else 1.0),
                 height - opening_w / 2 - 0.4 * scale)
    stone, trim = _stone_materials(params, rng)
    ow, hw = opening_w / 2, width / 2
    profile = [(-hw, 0), (-ow, 0), (-ow, spring)]
    segments = 14
    for i in range(1, segments):
        ang = math.pi - math.pi * i / segments
        profile.append((ow * math.cos(ang), spring + ow * math.sin(ang)))
    profile += [(ow, spring), (ow, 0), (hw, 0), (hw, height), (-hw, height)]
    parts = [_extrude_profile(f"{name}_body", profile, depth, stone)]
    # 拱券面砖带：沿拱弧一圈小盒（voussoir），正面凸出
    for i in range(segments + 1):
        ang = math.pi - math.pi * i / segments
        r = ow + 0.22 * scale
        parts.append(_box(f"{name}_voussoir{i}",
                          (r * math.cos(ang), -depth / 2 - 0.05 * scale,
                           spring + r * math.sin(ang)),
                          (0.34 * scale, 0.12 * scale, 0.5 * scale),
                          trim if i % 2 else stone, "architecture",
                          rotation=(0, ang - math.pi / 2, 0)))
    # 拱心石 + 两侧壁柱 + 柱础 + 顶部檐口/阁楼层
    parts.append(_box(f"{name}_keystone", (0, -depth / 2 - 0.10 * scale, spring + ow + 0.28 * scale),
                      (0.5 * scale, 0.22 * scale, 0.95 * scale), trim, "architecture"))
    for side in (-1, 1):
        px = side * (ow + (hw - ow) / 2)
        parts.append(_box(f"{name}_pilaster{side}", (px, -depth / 2 - 0.06 * scale, spring * 0.52),
                          (0.55 * scale, 0.14 * scale, spring * 1.04), trim, "architecture"))
        parts.append(_box(f"{name}_plinth{side}", (px, 0, 0.22 * scale),
                          ((hw - ow) * 0.92, depth + 0.3 * scale, 0.44 * scale),
                          stone, "architecture"))
    parts.append(_box(f"{name}_cornice", (0, 0, height + 0.16 * scale),
                      (width + 0.5 * scale, depth + 0.44 * scale, 0.32 * scale),
                      trim, "architecture"))
    parts.append(_box(f"{name}_attic", (0, 0, height + 0.62 * scale),
                      (width * 0.82, depth * 0.86, 0.62 * scale), stone, "architecture"))
    return parts, "architecture", {"width": round(width, 3), "height": round(height + 0.93 * scale, 3),
                                   "opening_width": round(opening_w, 3),
                                   "opening_height": round(spring + ow, 3)}


def _dome(name, params, rng, scale):
    radius = float(params.get("radius") or 6.0) * scale
    drum_h = float(params.get("drum_height") or radius * 0.52)
    if params.get("drum_height"):
        drum_h *= scale
    dome_h = float(params.get("dome_height") or radius * 1.18)
    if params.get("dome_height"):
        dome_h *= scale
    ribs = max(0, min(int(params.get("ribs") if params.get("ribs") is not None else 16), 32))
    stone, trim = _stone_materials(params, rng)
    shell_mat = _material(f"LP_Dome_{str(params.get('dome_color') or '#64857a').lstrip('#')}",
                          str(params.get("dome_color") or "#64857a"), roughness=0.55)
    parts = []
    # 鼓座 + 上下檐环 + 一圈拱窗与壁柱
    parts.append(_smooth(_cylinder(f"{name}_drum", (0, 0, drum_h / 2), radius, drum_h,
                                   stone, "architecture", vertices=32)))
    for label, z in (("drum_base", 0.16 * scale), ("drum_cornice", drum_h - 0.05 * scale)):
        parts.append(_cylinder(f"{name}_{label}", (0, 0, z), radius * 1.07, 0.34 * scale,
                               trim, "architecture", vertices=32))
    win_mat = (_emissive_material("#ffd9a0", 1.6, prefix="ArchGlow") if params.get("glow")
               else _material("LP_ArchGlass", "#33475e", roughness=0.25))
    bays = 12
    for i in range(bays):
        ang = math.tau * i / bays
        wx, wy = radius * 0.995 * math.cos(ang), radius * 0.995 * math.sin(ang)
        parts.append(_box(f"{name}_drumwin{i}", (wx, wy, drum_h * 0.52),
                          (radius * 0.20, 0.14 * scale, drum_h * 0.52), win_mat,
                          "architecture", rotation=(0, 0, ang + math.pi / 2)))
        pang = ang + math.pi / bays
        parts.append(_box(f"{name}_drumpil{i}",
                          (radius * 1.01 * math.cos(pang), radius * 1.01 * math.sin(pang),
                           drum_h / 2),
                          (radius * 0.13, 0.18 * scale, drum_h * 0.92), trim,
                          "architecture", rotation=(0, 0, pang + math.pi / 2)))
    # 穹顶壳：椭圆偏尖剖面回转（圣彼得式双层壳剪影）
    rings, segments = 12, 36
    profile = []
    for i in range(rings + 1):
        t = i / rings
        profile.append((radius * 1.02 * (math.cos(t * math.pi / 2) ** 0.78),
                        drum_h + dome_h * (math.sin(t * math.pi / 2) ** 1.12)))
    verts, faces = [], []
    for r, z in profile:
        for i in range(segments):
            ang = math.tau * i / segments
            verts.append((r * math.cos(ang), r * math.sin(ang), z))
    for ring in range(rings):
        for i in range(segments):
            a = ring * segments + i
            b = ring * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    parts.append(_smooth(_mesh_obj(f"{name}_shell", verts, faces, shell_mat, "architecture")))
    # 肋：沿剖面逐段圆柱，贴在壳外
    if ribs:
        rib_profile = profile[::2]
        for k in range(ribs):
            ang = math.tau * k / ribs
            pts = [((r + 0.05 * scale) * math.cos(ang), (r + 0.05 * scale) * math.sin(ang), z)
                   for r, z in rib_profile]
            for i in range(len(pts) - 1):
                beam = _beam(f"{name}_rib{k}_{i}", pts[i], pts[i + 1],
                             max(0.07 * scale, radius * 0.018), trim)
                if beam is not None:
                    parts.append(beam)
    top_z = drum_h + dome_h
    if params.get("lantern", True) is not False:
        lr = radius * 0.20
        parts.append(_cylinder(f"{name}_lantern_base", (0, 0, top_z + 0.10 * scale),
                               lr * 1.25, 0.24 * scale, trim, "architecture", vertices=20))
        for i in range(8):
            ang = math.tau * i / 8
            parts.append(_cylinder(f"{name}_lantern_col{i}",
                                   (lr * math.cos(ang), lr * math.sin(ang),
                                    top_z + lr * 0.95),
                                   lr * 0.13, lr * 1.55, stone, "architecture", vertices=8))
        parts.append(_cylinder(f"{name}_lantern_ring", (0, 0, top_z + lr * 1.82),
                               lr * 1.22, 0.20 * scale, trim, "architecture", vertices=20))
        parts.append(_cone(f"{name}_spire", (0, 0, top_z + lr * 2.75), lr * 1.05,
                           lr * 1.9, shell_mat, "architecture", vertices=20))
        ball_z = top_z + lr * 3.85
        parts.append(_ico(f"{name}_ball", (0, 0, ball_z), lr * 0.34,
                          _material("LP_Brass", "#c9a227"), "architecture"))
        top_z = ball_z + lr * 0.34
        if params.get("cross", True) is not False:
            gold = _material("LP_Brass", "#c9a227")
            parts.append(_box(f"{name}_cross_v", (0, 0, top_z + lr * 0.55),
                              (0.07 * scale, 0.07 * scale, lr * 1.25), gold, "architecture"))
            parts.append(_box(f"{name}_cross_h", (0, 0, top_z + lr * 0.78),
                              (lr * 0.85, 0.07 * scale, 0.07 * scale), gold, "architecture"))
            top_z += lr * 1.18
    return parts, "architecture", {"radius": round(radius, 3),
                                   "total_height": round(top_z, 3),
                                   "hint_extra": "原点在鼓座底部中心：架到中殿屋顶时 location z = 屋顶高，鼓座会坐在屋面上。"}


def _pediment(name, params, rng, scale):
    width = float(params.get("width") or 12.0) * scale
    height = float(params.get("height") or width * 0.19)
    if params.get("height"):
        height *= scale
    depth = float(params.get("depth") or 1.0) * scale
    stone, trim = _stone_materials(params, rng)
    hw = width / 2
    parts = [_extrude_profile(f"{name}_tympanum",
                              [(-hw, 0), (hw, 0), (0, height)], depth * 0.72, stone,
                              y_center=depth * 0.10)]
    parts.append(_box(f"{name}_base", (0, 0, 0.14 * scale),
                      (width + 0.5 * scale, depth + 0.36 * scale, 0.30 * scale),
                      trim, "architecture"))
    slope_len = math.hypot(hw, height) + 0.35 * scale
    ang = math.atan2(height, hw)
    for side in (-1, 1):
        parts.append(_box(f"{name}_rake{side}",
                          (side * hw / 2, -depth * 0.06, height / 2 + 0.16 * scale),
                          (slope_len, depth + 0.30 * scale, 0.26 * scale), trim,
                          "architecture", rotation=(0, side * ang, 0)))
        parts.append(_cone(f"{name}_acroterion{side}",
                           (side * (hw - 0.1 * scale), 0, 0.55 * scale),
                           0.22 * scale, 0.7 * scale, trim, "architecture", vertices=6))
    parts.append(_cone(f"{name}_acroterion_top", (0, 0, height + 0.42 * scale),
                       0.26 * scale, 0.85 * scale, trim, "architecture", vertices=6))
    if params.get("medallion", True) is not False:
        parts.append(_cylinder(f"{name}_medallion", (0, -depth * 0.30, height * 0.34),
                               min(height * 0.30, 0.8 * scale), 0.12 * scale, trim,
                               "architecture", vertices=20, rotation=(math.pi / 2, 0, 0)))
    return parts, "architecture", {"width": round(width, 3),
                                   "height": round(height + 0.85 * scale, 3)}


def _stairs(name, params, rng, scale):
    steps = max(1, min(int(params.get("steps") or 6), 60))
    width = float(params.get("width") or 10.0) * scale
    if params.get("height"):
        rise = float(params["height"]) * scale / steps
    else:
        rise = float(params.get("step_height") or 0.18) * scale
    if params.get("depth"):
        tread = float(params["depth"]) * scale / steps
    else:
        tread = float(params.get("step_depth") or 0.45) * scale
    stone, trim = _stone_materials(params, rng)
    total_depth = tread * steps
    parts = []
    for i in range(steps):
        front_y = -total_depth / 2 + i * tread
        box_depth = total_depth - i * tread
        parts.append(_box(f"{name}_step{i}", (0, front_y + box_depth / 2, rise * (i + 1) / 2),
                          (width, box_depth, rise * (i + 1)),
                          trim if i == steps - 1 else stone, "architecture"))
    if params.get("side_walls"):
        for side in (-1, 1):
            parts.append(_box(f"{name}_cheek{side}",
                              (side * (width / 2 + 0.22 * scale), 0,
                               rise * steps / 2 + 0.25 * scale),
                              (0.44 * scale, total_depth, rise * steps + 0.5 * scale),
                              stone, "architecture"))
    return parts, "architecture", {"steps": steps, "total_height": round(rise * steps, 3),
                                   "total_depth": round(total_depth, 3),
                                   "hint_extra": "正面（低端）朝 -Y，高端在 +Y：贴建筑正门时高端靠墙，location z=地面。"}


def _balustrade(name, params, rng, scale):
    length = float(params.get("length") or 10.0) * scale
    height = float(params.get("height") or 1.0) * scale
    stone, trim = _stone_materials(params, rng)
    parts = [
        _box(f"{name}_bottom_rail", (0, 0, height * 0.10), (length, 0.30 * scale, height * 0.20),
             stone, "architecture"),
        _box(f"{name}_top_rail", (0, 0, height * 0.93), (length, 0.38 * scale, height * 0.15),
             trim, "architecture"),
    ]
    count = max(2, int(length / (0.45 * scale)))
    for i in range(count):
        x = -length / 2 + length * (i + 0.5) / count
        parts.append(_cylinder(f"{name}_baluster{i}", (x, 0, height * 0.52),
                               0.075 * scale, height * 0.68, stone, "architecture",
                               vertices=8, radius_top=0.05 * scale))
        parts.append(_ico(f"{name}_bulb{i}", (x, 0, height * 0.42), 0.10 * scale,
                          stone, "architecture", scale=(1, 1, 1.35)))
    for side in (-1, 1):
        px = side * (length / 2 - 0.16 * scale)
        parts.append(_box(f"{name}_post{side}", (px, 0, height * 0.55),
                          (0.34 * scale, 0.34 * scale, height * 1.1), stone, "architecture"))
        parts.append(_ico(f"{name}_finial{side}", (px, 0, height * 1.22), 0.17 * scale,
                          trim, "architecture"))
    return parts, "architecture", {"length": round(length, 3), "balusters": count}


def _obelisk(name, params, rng, scale):
    """方尖碑（v0.7.1）：台阶基座 + 四棱锥台柱身 + 金字塔尖。

    v0.7.0 配方拿 column style=plain 圆柱冒充，实测不像；方尖碑
    必须是方截面收分。height 为总高，base_width 为柱身底宽。
    """
    height = float(params.get("height") or 12.0) * scale
    base_w = float(params.get("base_width") or max(0.8, height / scale * 0.13)) * scale
    stone, trim = _stone_materials(params, rng)
    pedestal_h = min(1.7 * scale, height * 0.15)
    pyramid_h = base_w * 0.95
    shaft_z0 = pedestal_h
    shaft_z1 = max(shaft_z0 + 0.5 * scale, height - pyramid_h)
    parts = [
        _box(f"{name}_step", (0, 0, 0.16 * scale),
             (base_w * 2.5, base_w * 2.5, 0.32 * scale), trim, "architecture"),
        _box(f"{name}_pedestal", (0, 0, pedestal_h / 2 + 0.1 * scale),
             (base_w * 1.85, base_w * 1.85, pedestal_h), stone, "architecture"),
        _box(f"{name}_collar", (0, 0, shaft_z0 + 0.14 * scale),
             (base_w * 1.22, base_w * 1.22, 0.28 * scale), trim, "architecture"),
    ]
    # 四棱锥台柱身：底宽 base_w 收分到顶宽 0.62*base_w
    hb, ht = base_w / 2, base_w * 0.31
    verts = [(-hb, -hb, shaft_z0), (hb, -hb, shaft_z0), (hb, hb, shaft_z0),
             (-hb, hb, shaft_z0), (-ht, -ht, shaft_z1), (ht, -ht, shaft_z1),
             (ht, ht, shaft_z1), (-ht, ht, shaft_z1)]
    faces = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7),
             (3, 2, 1, 0), (4, 5, 6, 7)]
    parts.append(_mesh_obj(f"{name}_shaft", verts, faces, stone, "architecture"))
    # 金字塔尖（pyramidion）：底面与柱身顶同宽，顶点在总高处
    apex_z = shaft_z1 + pyramid_h
    verts = [(-ht, -ht, shaft_z1), (ht, -ht, shaft_z1), (ht, ht, shaft_z1),
             (-ht, ht, shaft_z1), (0, 0, apex_z)]
    faces = [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)]
    parts.append(_mesh_obj(f"{name}_pyramidion", verts, faces, trim, "architecture"))
    return parts, "architecture", {"height": round(apex_z, 3),
                                   "base_width": round(base_w, 3),
                                   "hint_extra": "方尖碑原点底部中心；放广场中心时 location 的 y 偏移别忘"
                                                 "（大教堂配方 y=-42），否则会跑进主体里被吞掉。"}


def _half_disc(name, cx, cy, cz, radius, depth, material, segments=14):
    """半圆盘（拱顶/拱券饰条）：只做上半圆。

    v0.7.0 用整圆柱冒充，下半圆在窗侧露暗色月牙、门上留整圆
    轮廓线，近景破碎（v0.7.1 近景复现后改真半圆）。
    """
    y0, y1 = cy - depth / 2, cy + depth / 2
    verts = [(cx, y0, cz), (cx, y1, cz)]
    for y in (y0, y1):
        for i in range(segments + 1):
            ang = math.pi * i / segments
            verts.append((cx + radius * math.cos(ang), y, cz + radius * math.sin(ang)))
    faces = []
    front = 2
    back = 2 + segments + 1
    for i in range(segments):
        faces.append((0, front + i + 1, front + i))          # 正面扇面 (-Y)
        faces.append((1, back + i, back + i + 1))            # 背面扇面
        faces.append((front + i, front + i + 1, back + i + 1, back + i))  # 弧面
    faces.append((front, back, back + segments, front + segments))  # 底面
    return _mesh_obj(name, verts, faces, material, "architecture")


def _facade(name, params, rng, scale):
    width = float(params.get("width") or 24.0) * scale
    height = float(params.get("height") or 14.0) * scale
    depth = float(params.get("depth") or 1.2) * scale
    floors = max(1, min(int(params.get("floors") or 2), 8))
    bays = max(1, min(int(params.get("bays") or 5), 15))
    window_style = str(params.get("window_style") or "arch").lower()
    stone, trim = _stone_materials(params, rng)
    glass = (_emissive_material("#ffd9a0", 1.8, prefix="ArchGlow") if params.get("glow")
             else _material("LP_ArchGlass", str(params.get("window_color") or "#33475e"),
                            roughness=0.25))
    front_y = -depth / 2
    parts = [
        _box(f"{name}_wall", (0, 0, height / 2), (width, depth, height), stone, "architecture"),
        _box(f"{name}_plinth", (0, -0.08 * scale, 0.35 * scale),
             (width + 0.4 * scale, depth + 0.5 * scale, 0.7 * scale), trim, "architecture"),
        _box(f"{name}_cornice", (0, -0.12 * scale, height + 0.22 * scale),
             (width + 0.7 * scale, depth + 0.8 * scale, 0.45 * scale), trim, "architecture"),
        _box(f"{name}_parapet", (0, 0.1 * scale, height + 0.72 * scale),
             (width * 0.98, depth * 0.7, 0.55 * scale), stone, "architecture"),
    ]
    floor_h = height / floors
    for f in range(1, floors):
        # 层间线脚宽度不超墙宽：v0.7.0 width+0.2 在转角处探出墙外，
        # 近景看像破碎饰条（v0.7.1 修）
        parts.append(_box(f"{name}_string{f}", (0, front_y - 0.05 * scale, floor_h * f),
                          (width, 0.16 * scale, 0.28 * scale), trim,
                          "architecture"))
    bay_w = width / bays
    for b in range(bays + 1):  # 开间之间的壁柱
        x = -width / 2 + b * bay_w
        pil_w = min(0.7 * scale, bay_w * 0.22)
        cap_w = min(0.95 * scale, bay_w * 0.3)
        # 两端壁柱/柱头内收进墙面：v0.7.0 以墙边为中心，半截悬在
        # 转角外，近景破碎（v0.7.1 修）
        pil_x = max(-width / 2 + pil_w / 2, min(width / 2 - pil_w / 2, x))
        cap_x = max(-width / 2 + cap_w / 2, min(width / 2 - cap_w / 2, x))
        parts.append(_box(f"{name}_pilaster{b}", (pil_x, front_y - 0.07 * scale, height / 2),
                          (pil_w, 0.18 * scale, height * 0.96),
                          trim, "architecture"))
        parts.append(_box(f"{name}_pilcap{b}", (cap_x, front_y - 0.09 * scale, height - 0.35 * scale),
                          (cap_w, 0.24 * scale, 0.4 * scale),
                          trim, "architecture"))
    win_w = min(bay_w * 0.42, 1.9 * scale)
    for f in range(floors):
        win_h = min(floor_h * 0.58, 3.4 * scale)
        cz = floor_h * f + floor_h * 0.54
        for b in range(bays):
            x = -width / 2 + bay_w * (b + 0.5)
            if f == 0 and b == bays // 2 and params.get("door", True) is not False:
                continue  # 中央大门占位
            # 窗框只到拱脚（spring line）：v0.7.0 方框高 win_h+0.3，
            # 半圆拱玻璃高出框顶 win_w/2-0.15 且无拱券饰条包裹，
            # 近景看拱顶破碎；拱玻璃正面还与方玻璃正面共面 z-fighting。
            # v0.7.1：方框收至拱脚 + 大一圈的拱券饰条圆盘垫底 +
            # 拱玻璃前移 0.015 错开共面。
            if window_style == "arch":
                parts.append(_box(f"{name}_winframe{f}_{b}",
                                  (x, front_y - 0.05 * scale, cz - 0.075 * scale),
                                  (win_w + 0.34 * scale, 0.14 * scale, win_h + 0.15 * scale),
                                  trim, "architecture"))
                parts.append(_half_disc(f"{name}_winarchtrim{f}_{b}", x,
                                        front_y - 0.05 * scale, cz + win_h / 2,
                                        win_w / 2 + 0.17 * scale, 0.14 * scale, trim))
            else:
                parts.append(_box(f"{name}_winframe{f}_{b}", (x, front_y - 0.05 * scale, cz),
                                  (win_w + 0.34 * scale, 0.14 * scale, win_h + 0.3 * scale),
                                  trim, "architecture"))
            parts.append(_box(f"{name}_win{f}_{b}", (x, front_y - 0.10 * scale, cz),
                              (win_w, 0.12 * scale, win_h), glass, "architecture"))
            if window_style == "arch":
                parts.append(_half_disc(f"{name}_winarch{f}_{b}", x,
                                        front_y - 0.115 * scale, cz + win_h / 2,
                                        win_w / 2, 0.12 * scale, glass))
                mull_h = win_h + win_w * 0.4
                parts.append(_box(f"{name}_winmull{f}_{b}",
                                  (x, front_y - 0.185 * scale, cz + win_w * 0.2),
                                  (0.07 * scale, 0.06 * scale, mull_h), trim, "architecture"))
            parts.append(_box(f"{name}_sill{f}_{b}", (x, front_y - 0.14 * scale, cz - win_h / 2 - 0.22 * scale),
                              (win_w + 0.5 * scale, 0.3 * scale, 0.16 * scale), trim,
                              "architecture"))
    if params.get("door", True) is not False:
        door_w, door_h = min(bay_w * 0.55, 3.2 * scale), min(floor_h * 0.82, 5.2 * scale)
        door_mat = _material("LP_ArchDoor", str(params.get("door_color") or "#4a3220"))
        # 门框同窗框：方框收至拱脚 + 拱券饰条垫底 + 拱面错开共面（v0.7.1）
        parts.append(_box(f"{name}_doorframe", (0, front_y - 0.06 * scale, door_h / 2 - 0.1 * scale),
                          (door_w + 0.6 * scale, 0.18 * scale, door_h + 0.2 * scale),
                          trim, "architecture"))
        parts.append(_half_disc(f"{name}_doorarchtrim", 0, front_y - 0.06 * scale, door_h,
                                door_w / 2 + 0.3 * scale, 0.18 * scale, trim))
        parts.append(_box(f"{name}_door", (0, front_y - 0.13 * scale, door_h / 2),
                          (door_w, 0.14 * scale, door_h), door_mat, "architecture"))
        parts.append(_half_disc(f"{name}_doorarch", 0, front_y - 0.145 * scale, door_h,
                                door_w / 2, 0.14 * scale, door_mat))
        split_h = door_h + door_w * 0.4
        parts.append(_box(f"{name}_door_split", (0, front_y - 0.235 * scale, split_h / 2),
                          (0.08 * scale, 0.06 * scale, split_h), trim, "architecture"))
    return parts, "architecture", {"width": round(width, 3), "height": round(height + 1.0 * scale, 3),
                                   "floors": floors, "bays": bays,
                                   "hint_extra": "正面朝 -Y，窗/门在 -Y 面；背后是实墙，贴中殿或单独作背景墙都行。"}


# ------------------------------------------------------------------ 国风庭院（v0.8）
# 参考国风庭院白模/渲染对照：飞檐楼亭、月洞门、假山、莲池、石灯笼。
# 约定同古典建筑：原点底部中心、正面朝 -Y、进 Architecture 集合
# （莲池/假山进 Vegetation/Props）。诚实边界：叶片是低多边形团块、
# 材质是纯色程序色板，追的是构图与氛围，不是资产级叶片/贴图。

CN_ROOFS = ["#4a5d5a", "#54655e", "#42534f", "#5d6d5a"]      # 青灰瓦
CN_COLUMNS = ["#8c3b2e", "#7d3527", "#96503a"]               # 朱红柱
CN_WALLS = ["#f2ede0", "#efe8d8", "#f6f1e4"]                 # 粉墙
CN_MOSS = ["#5d7350", "#6b8260", "#4f6650"]                  # 苔藓


def _cn_materials(params, rng):
    roof = _pool_material("CnRoof", CN_ROOFS, rng, params.get("roof_color"))
    column = _pool_material("CnColumn", CN_COLUMNS, rng, params.get("column_color"))
    trim = _material("LP_CnTrim", str(params.get("trim_color") or "#e8dcc4"))
    stone = _pool_material("StoneArch", STONES, rng, params.get("color"))
    return roof, column, trim, stone


def _roof_z(u, v, ridge_half_ratio):
    """中式屋面高度比（0=檐口 1=屋脊）：凹曲面 + 四角起翘。

    u/v 为 |x|/(w/2)、|y|/(d/2)；s 是到屋脊的归一化距离，
    剖面 1-s^0.65 让近脊陡、近檐缓（举折感）；(u*v)^5 只在
    四角起翘，檐口整体微抬。"""
    u2 = max(0.0, u - ridge_half_ratio) / max(0.05, 1.0 - ridge_half_ratio)
    s = min(1.0, max(v, u2))
    return (1.0 - s ** 0.65) + 0.34 * (u * v) ** 5 + 0.05 * s ** 10


def _chinese_roof_parts(prefix, cx, cy, z_base, width, depth, height, style,
                        roof_mat, trim_mat, scale):
    """一顶中式瓦顶（庑殿 wudian / 歇山 xieshan）：凹曲面网格+屋脊+
    垂脊+瓦垄线+脊端饰。原点在檐口底面中心，z_base 为檐口高度。"""
    hw, hd = width / 2, depth / 2
    ridge_half = max(0.0, (width - depth) / 2)
    if style == "xieshan":
        ridge_half *= 0.55
    elif width <= depth * 1.15:  # 方亭攒尖倾向：留短脊放宝顶
        ridge_half = width * 0.10
    rhr = ridge_half / hw if hw > 0 else 0.0
    nx, ny = 16, 12
    verts, faces = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = -hw + width * i / nx
            y = -hd + depth * j / ny
            z = z_base + height * _roof_z(abs(x) / hw, abs(y) / hd, rhr)
            verts.append((cx + x, cy + y, z))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    bottom = len(verts)  # 檐口底面封口（仰视不露空心）
    thick = 0.10 * scale
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = -hw + width * i / nx
            y = -hd + depth * j / ny
            verts.append((cx + x, cy + y, z_base - thick))
    for j in range(ny):
        for i in range(nx):
            a = bottom + j * (nx + 1) + i
            faces.append((a, a + nx + 1, a + nx + 2, a + 1))
    edge = ([i for i in range(nx + 1)]
            + [(j + 1) * (nx + 1) - 1 for j in range(1, ny)]
            + [ny * (nx + 1) + i for i in range(nx, -1, -1)]
            + [j * (nx + 1) for j in range(ny - 1, 0, -1)])
    for k in range(len(edge)):
        a, b = edge[k], edge[(k + 1) % len(edge)]
        faces.append((a, b, bottom + b, bottom + a))
    parts = [_smooth(_mesh_obj(f"{prefix}_roof", verts, faces, roof_mat, "architecture"))]
    ridge_z = z_base + height
    # 正脊 + 脊端鸱吻（小锥上翘）
    parts.append(_box(f"{prefix}_ridge", (cx, cy, ridge_z + 0.07 * scale),
                      (ridge_half * 2 + 0.5 * scale, 0.22 * scale, 0.18 * scale),
                      trim_mat, "architecture"))
    for side in (-1, 1):
        parts.append(_cone(f"{prefix}_chiwen{side}",
                           (cx + side * (ridge_half + 0.22 * scale), cy,
                            ridge_z + 0.30 * scale),
                           0.13 * scale, 0.5 * scale, trim_mat, "architecture",
                           vertices=6, rotation=(0, side * 0.35, 0)))
    # 垂脊：脊端到四角起翘处，分段贴合曲面
    for sx in (-1, 1):
        for sy in (-1, 1):
            prev = None
            for t in (0.0, 0.35, 0.65, 0.85, 1.0):
                x = sx * (ridge_half + (hw - ridge_half) * t)
                y = sy * hd * t
                z = z_base + height * _roof_z(abs(x) / hw, abs(y) / hd, rhr) + 0.04 * scale
                point = (cx + x, cy + y, z)
                if prev is not None:
                    beam = _beam(f"{prefix}_hip{sx}{sy}_{t}", prev, point,
                                 0.055 * scale, trim_mat)
                    if beam is not None:
                        parts.append(beam)
                prev = point
            parts.append(_cone(f"{prefix}_corner{sx}{sy}",
                               (cx + sx * hw, cy + sy * hd,
                                z_base + height * 0.42),
                               0.09 * scale, 0.42 * scale, trim_mat, "architecture",
                               vertices=6, rotation=(sy * 0.3, -sx * 0.3, 0)))
    # 瓦垄线：前后坡竖向细线，给纯色瓦面一点节奏（不冒充瓦片贴图）
    tile_mat = _material(f"LP_CnTile_{roof_mat.name[-6:]}", "#3d4a47")
    for i in range(-4, 5):
        if i == 0:
            continue
        x = i * width / 10
        for sy in (-1, 1):
            prev = None
            for t in (0.15, 0.45, 0.75, 1.0):
                y = sy * hd * t
                z = z_base + height * _roof_z(abs(x) / hw, t, rhr) + 0.015 * scale
                point = (cx + x, cy + y, z)
                if prev is not None:
                    beam = _beam(f"{prefix}_tile{i}_{sy}_{t}", prev, point,
                                 0.022 * scale, tile_mat, vertices=5)
                    if beam is not None:
                        parts.append(beam)
                prev = point
    if style == "xieshan":  # 山花板：脊端下方的三角墙面
        for side in (-1, 1):
            gx = cx + side * ridge_half
            tri = [(gx, cy - hd * 0.55, z_base + height * 0.30),
                   (gx, cy + hd * 0.55, z_base + height * 0.30),
                   (gx, cy, ridge_z - 0.05 * scale)]
            parts.append(_mesh_obj(f"{prefix}_gable{side}", tri, [(0, 1, 2)],
                                   trim_mat, "architecture"))
    return parts


def _chinese_roof(name, params, rng, scale):
    width = float(params.get("width") or 8.0) * scale
    depth = float(params.get("depth") or 5.0) * scale
    height = float(params.get("height") or 2.2) * scale
    style = str(params.get("style") or "xieshan").lower()
    if style not in ("xieshan", "wudian"):
        style = "xieshan"
    roof, _column, trim, _stone = _cn_materials(params, rng)
    parts = _chinese_roof_parts(name, 0, 0, 0.10 * scale, width, depth, height,
                                style, roof, trim, scale)
    return parts, "architecture", {
        "width": round(width, 3), "depth": round(depth, 3),
        "height": round(height + 0.6 * scale, 3), "style": style,
        "hint_extra": "原点在檐口底面中心；盖 facade 时 location z=墙顶，"
                      "width/depth 比墙体各多出 0.8~1.2m 做挑檐。"}


def _pavilion(name, params, rng, scale):
    """中式亭：台基+朱红柱+额枋+美人靠座椅+飞檐瓦顶（单/双层檐）。"""
    size = float(params.get("size") or 4.2) * scale
    height = float(params.get("height") or 5.4) * scale
    layers = max(1, min(int(params.get("layers") or 1), 2))
    roof, column, trim, stone = _cn_materials(params, rng)
    parts = []
    plat_h = 0.35 * scale
    parts.append(_box(f"{name}_platform", (0, 0, plat_h / 2),
                      (size, size, plat_h), stone, "architecture"))
    parts.append(_box(f"{name}_platform_trim", (0, 0, plat_h + 0.05 * scale),
                      (size + 0.24 * scale, size + 0.24 * scale, 0.10 * scale),
                      trim, "architecture"))
    for i in range(3):  # 正面台阶（-Y）
        parts.append(_box(f"{name}_step{i}",
                          (0, -size / 2 - (2.5 - i) * 0.30 * scale,
                           plat_h * (i + 1) / 6),
                          (size * 0.45, 0.32 * scale, plat_h * (i + 1) / 3),
                          stone, "architecture"))
    inset = size / 2 - 0.45 * scale
    col_h = height * (0.50 if layers == 1 else 0.42)
    col_z0 = plat_h + 0.10 * scale
    col_top = col_z0 + col_h
    corners = [(-inset, -inset), (inset, -inset), (inset, inset), (-inset, inset)]
    for i, (x, y) in enumerate(corners):
        parts.append(_cylinder(f"{name}_colbase{i}", (x, y, col_z0 + 0.09 * scale),
                               0.20 * scale, 0.18 * scale, stone, "architecture",
                               vertices=10))
        parts.append(_smooth(_cylinder(f"{name}_column{i}",
                                       (x, y, col_z0 + col_h / 2), 0.14 * scale,
                                       col_h, column, "architecture", vertices=12)))
    # 额枋：柱顶四边横梁
    for i in range(4):
        x1, y1 = corners[i]
        x2, y2 = corners[(i + 1) % 4]
        length = math.hypot(x2 - x1, y2 - y1)
        parts.append(_box(f"{name}_beam{i}", ((x1 + x2) / 2, (y1 + y2) / 2,
                                              col_top - 0.14 * scale),
                          (length, 0.16 * scale, 0.28 * scale), column,
                          "architecture",
                          rotation=(0, 0, math.atan2(y2 - y1, x2 - x1))))
    # 美人靠：左右+背面座椅栏杆（正面留入口）
    for i in (1, 2, 3):
        x1, y1 = corners[i]
        x2, y2 = corners[(i + 1) % 4]
        length = math.hypot(x2 - x1, y2 - y1)
        ang = math.atan2(y2 - y1, x2 - x1)
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        parts.append(_box(f"{name}_bench{i}", (mx, my, col_z0 + 0.45 * scale),
                          (length - 0.2 * scale, 0.34 * scale, 0.09 * scale),
                          column, "architecture", rotation=(0, 0, ang)))
        parts.append(_box(f"{name}_rail{i}", (mx, my, col_z0 + 0.92 * scale),
                          (length - 0.2 * scale, 0.10 * scale, 0.09 * scale),
                          column, "architecture", rotation=(0, 0, ang)))
        for k in range(5):
            t = (k + 0.5) / 5
            parts.append(_cylinder(f"{name}_bal{i}_{k}",
                                   (x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                                    col_z0 + 0.68 * scale),
                                   0.035 * scale, 0.45 * scale, column,
                                   "architecture", vertices=6))
    if layers == 1:
        roof_h = height - col_top
        parts += _chinese_roof_parts(name, 0, 0, col_top, size * 1.28,
                                     size * 1.28, roof_h, "wudian",
                                     roof, trim, scale)
        top_z = col_top + roof_h
    else:
        lower_h = height * 0.20
        parts += _chinese_roof_parts(f"{name}_lower", 0, 0, col_top,
                                     size * 1.30, size * 1.30, lower_h,
                                     "wudian", roof, trim, scale)
        upper_base = col_top + lower_h * 0.72
        post_inset = inset * 0.55
        for i, (x, y) in enumerate(((-post_inset, -post_inset),
                                    (post_inset, -post_inset),
                                    (post_inset, post_inset),
                                    (-post_inset, post_inset))):
            parts.append(_cylinder(f"{name}_post{i}",
                                   (x, y, upper_base + 0.25 * scale),
                                   0.09 * scale, 0.5 * scale, column,
                                   "architecture", vertices=8))
        upper_h = height - (upper_base + 0.5 * scale)
        parts += _chinese_roof_parts(f"{name}_upper", 0, 0,
                                     upper_base + 0.5 * scale,
                                     size * 0.82, size * 0.82, upper_h,
                                     "wudian", roof, trim, scale)
        top_z = upper_base + 0.5 * scale + upper_h
    # 宝顶
    parts.append(_ico(f"{name}_finial", (0, 0, top_z + 0.28 * scale),
                      0.17 * scale, trim, "architecture", scale=(1, 1, 1.25)))
    parts.append(_cone(f"{name}_spire", (0, 0, top_z + 0.62 * scale),
                       0.10 * scale, 0.45 * scale, trim, "architecture",
                       vertices=8))
    return parts, "architecture", {
        "size": round(size, 3), "height": round(top_z + 0.85 * scale, 3),
        "layers": layers,
        "hint_extra": "正面（台阶/入口）朝 -Y；layers=2 为重檐。屋面是凹曲面"
                      "网格+瓦垄线，不是瓦片贴图，近景别怼。"}


def _moon_gate(name, params, rng, scale):
    """月洞门：粉墙+圆形门洞+瓦压顶，径向网格开洞（不用布尔）。"""
    width = float(params.get("width") or 6.0) * scale
    height = float(params.get("height") or 3.6) * scale
    depth = float(params.get("depth") or 0.35) * scale
    gate_r = float(params.get("gate_radius") or 1.25) * scale
    gate_r = min(gate_r, width / 2 - 0.4 * scale, height - 0.7 * scale)
    roof, _column, trim, stone = _cn_materials(params, rng)
    wall = _pool_material("CnWall", CN_WALLS, rng, params.get("wall_color"))
    cz = gate_r + 0.12 * scale
    segments = 44
    hw = width / 2
    verts, faces = [], []
    for y in (-depth / 2, depth / 2):  # 前/后两层：内圈门洞 + 外圈墙边
        for i in range(segments):
            ang = math.tau * i / segments
            verts.append((gate_r * math.cos(ang), y, cz + gate_r * math.sin(ang)))
        for i in range(segments):
            ang = math.tau * i / segments
            dx, dz = math.cos(ang), math.sin(ang)
            t = min(hw / abs(dx) if abs(dx) > 1e-6 else 1e9,
                    (height - cz) / dz if dz > 1e-6 else 1e9,
                    cz / -dz if dz < -1e-6 else 1e9)
            verts.append((dx * t, y, cz + dz * t))
    seg = segments
    for layer in (0, 2 * seg):  # 正/背面径向四边形
        for i in range(seg):
            j = (i + 1) % seg
            if layer == 0:
                faces.append((layer + i, layer + seg + i, layer + seg + j, layer + j))
            else:
                faces.append((layer + i, layer + j, layer + seg + j, layer + seg + i))
    for i in range(seg):  # 门洞内壁 + 墙外边
        j = (i + 1) % seg
        faces.append((i, j, 2 * seg + j, 2 * seg + i))
        faces.append((seg + i, 2 * seg + seg + i, 2 * seg + seg + j, seg + j))
    parts = [_mesh_obj(f"{name}_wall", verts, faces, wall, "architecture")]
    # 门洞饰边：两面各一圈细环（分段小梁）
    for y in (-depth / 2 - 0.02 * scale, depth / 2 + 0.02 * scale):
        prev = None
        for i in range(25):
            ang = math.tau * i / 24
            point = ((gate_r + 0.05 * scale) * math.cos(ang), y,
                     cz + (gate_r + 0.05 * scale) * math.sin(ang))
            if prev is not None:
                beam = _beam(f"{name}_ring{y}_{i}", prev, point, 0.045 * scale, trim)
                if beam is not None:
                    parts.append(beam)
            prev = point
    parts.append(_box(f"{name}_plinth", (0, 0, 0.09 * scale),
                      (width + 0.3 * scale, depth + 0.35 * scale, 0.18 * scale),
                      stone, "architecture"))
    parts += _chinese_roof_parts(f"{name}_cap", 0, 0, height + 0.04 * scale,
                                 width + 0.7 * scale, depth + 0.85 * scale,
                                 0.55 * scale, "wudian", roof, trim, scale)
    return parts, "architecture", {
        "width": round(width, 3), "height": round(height + 0.75 * scale, 3),
        "gate_radius": round(gate_r, 3),
        "hint_extra": "正面朝 -Y；门洞底距地约 0.12m，配 stepping 石板路穿门。"}


def _rockery(name, params, rng, scale):
    """假山：太湖石式竖石堆叠（噪声位移）+ 苔藓色层 + 顶部小叶团。"""
    size = float(params.get("size") or 3.0) * scale
    height = float(params.get("height") or 2.6) * scale
    count = max(3, min(int(params.get("count") or 7), 20))
    parts = []
    for i in range(count):
        main = i == 0
        ang = rng.uniform(0, math.tau)
        dist = 0.0 if main else rng.uniform(0.25, 0.5) * size
        x, y = dist * math.cos(ang), dist * math.sin(ang) * 0.8
        rock_h = height if main else height * rng.uniform(0.35, 0.75)
        radius = size * (0.30 if main else rng.uniform(0.16, 0.26))
        mossy = rng.random() < 0.45
        mat = (_pool_material("CnMoss", CN_MOSS, rng) if mossy
               else _pool_material("Rock", ROCKS, rng, params.get("color")))
        rock = _ico(f"{name}_rock{i}", (x, y, rock_h * 0.42), radius, mat,
                    "prop", subdivisions=2,
                    scale=(rng.uniform(0.75, 1.0), rng.uniform(0.7, 0.95),
                           rock_h / max(0.01, radius * 2)))
        for vert in rock.data.vertices:
            vert.co *= rng.uniform(0.78, 1.24)
        rock.rotation_euler = (rng.uniform(-0.12, 0.12), rng.uniform(-0.12, 0.12),
                               rng.uniform(0, math.tau))
        parts.append(rock)
        if rng.random() < 0.6:  # 石上苔藓叶团
            parts.append(_foliage_blob(
                f"{name}_moss{i}", (x + rng.uniform(-0.2, 0.2) * scale, y,
                                    rock_h * rng.uniform(0.75, 0.95)),
                radius * rng.uniform(0.45, 0.7),
                _leaf_material("green", rng.choice(("dark", "mid")), rng),
                rng, 0.7))
    return parts, "prop", {"size": round(size, 3), "height": round(height, 3),
                           "count": count,
                           "hint_extra": "假山无真孔洞（太湖石透漏需布尔手修）；"
                                         "换 seed 换堆法。"}


def _lotus_flower(prefix, x, y, z, scale, rng, petal_mat, center_mat):
    """一朵莲花：两层花瓣（压扁叶团倾斜排布）+ 莲蓬/花心。"""
    parts = []
    for layer, (count, tilt, dist, pscale) in enumerate(
            ((8, 0.85, 0.16, 1.0), (6, 0.45, 0.09, 0.78))):
        for i in range(count):
            ang = math.tau * i / count + layer * 0.4 + rng.uniform(-0.08, 0.08)
            petal = _ico(f"{prefix}_petal{layer}_{i}",
                         (x + dist * scale * math.cos(ang),
                          y + dist * scale * math.sin(ang),
                          z + (0.10 - layer * 0.03) * scale),
                         0.16 * scale * pscale, petal_mat, "vegetation",
                         scale=(1.5, 0.62, 0.42))
            petal.rotation_euler = (tilt * math.sin(ang), -tilt * math.cos(ang), ang)
            parts.append(petal)
    parts.append(_cone(f"{prefix}_pod", (x, y, z + 0.14 * scale),
                       0.09 * scale, 0.16 * scale, center_mat, "vegetation",
                       vertices=9))
    return parts


def _lotus_pond(name, params, rng, scale):
    """莲池：反射水面+石沿+荷叶（缺口圆盘）+莲花+莲蓬，种子排布。"""
    radius = float(params.get("radius") or 4.5) * scale
    lotus_count = max(0, min(int(params.get("lotus_count")
                                 if params.get("lotus_count") is not None else 6), 40))
    leaf_count = max(0, min(int(params.get("leaf_count")
                                if params.get("leaf_count") is not None else 26), 120))
    parts = []
    water = _material("LP_CnWater", str(params.get("water_color") or "#2e5f5a"),
                      roughness=0.06)
    bsdf = water.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None and "Metallic" in bsdf.inputs:
        bsdf.inputs["Metallic"].default_value = 0.55  # 低粗糙+微金属=假反射
    parts.append(_smooth(_cylinder(f"{name}_water", (0, 0, 0.06 * scale),
                                   radius, 0.12 * scale, water, "prop",
                                   vertices=40)))
    parts.append(_cylinder(f"{name}_basin", (0, 0, 0.02 * scale),
                           radius + 0.35 * scale, 0.10 * scale,
                           _pool_material("Rock", ROCKS, rng), "prop",
                           vertices=40))
    for i in range(26):  # 石沿
        ang = math.tau * i / 26 + rng.uniform(-0.05, 0.05)
        r = radius + rng.uniform(0.18, 0.42) * scale
        stone_r = rng.uniform(0.22, 0.42) * scale
        rock = _ico(f"{name}_rim{i}", (r * math.cos(ang), r * math.sin(ang),
                                       stone_r * 0.4), stone_r,
                    _pool_material("Rock", ROCKS, rng), "prop",
                    scale=(1.1, 0.9, 0.65))
        for vert in rock.data.vertices:
            vert.co *= rng.uniform(0.8, 1.2)
        parts.append(rock)
    leaf_mats = [_leaf_material("green", tier, rng) for tier in ("dark", "mid", "light")]
    stem_mat = _material("LP_CnStem", "#4a7a4a")
    for i in range(leaf_count):
        ang, dist = rng.uniform(0, math.tau), radius * 0.88 * math.sqrt(rng.random())
        x, y = dist * math.cos(ang), dist * math.sin(ang)
        leaf_r = rng.uniform(0.32, 0.62) * scale
        stem_h = rng.uniform(0.10, 0.42) * scale
        parts.append(_cylinder(f"{name}_stem{i}", (x, y, 0.10 * scale + stem_h / 2),
                               0.022 * scale, stem_h, stem_mat, "vegetation",
                               vertices=5))
        # 荷叶：缺口扇形盘，边缘微卷
        segs, notch = 13, rng.uniform(0, math.tau)
        verts = [(x, y, 0.12 * scale + stem_h)]
        for k in range(segs + 1):
            a = notch + (math.tau - 0.55) * k / segs
            verts.append((x + leaf_r * math.cos(a), y + leaf_r * math.sin(a),
                          0.12 * scale + stem_h + leaf_r * 0.16))
        faces = [(0, k + 1, k + 2) for k in range(segs)]
        leaf = _mesh_obj(f"{name}_leaf{i}", verts, faces,
                         rng.choice(leaf_mats), "vegetation")
        leaf.rotation_euler = (rng.uniform(-0.10, 0.10), rng.uniform(-0.10, 0.10), 0)
        parts.append(leaf)
    petal_mat = _pool_material("CnLotus", ["#f2a7c3", "#ee8fb5", "#f7c3d4"],
                               rng, params.get("color"))
    center_mat = _material("LP_CnPod", "#7a9a4a")
    for i in range(lotus_count):
        ang, dist = rng.uniform(0, math.tau), radius * 0.78 * math.sqrt(rng.random())
        x, y = dist * math.cos(ang), dist * math.sin(ang)
        stem_h = rng.uniform(0.35, 0.65) * scale
        parts.append(_cylinder(f"{name}_fstem{i}", (x, y, 0.10 * scale + stem_h / 2),
                               0.025 * scale, stem_h, stem_mat, "vegetation",
                               vertices=5))
        parts += _lotus_flower(f"{name}_lotus{i}", x, y, 0.14 * scale + stem_h,
                               scale * rng.uniform(0.85, 1.2), rng,
                               petal_mat, center_mat)
    return parts, "vegetation", {
        "radius": round(radius, 3), "lotus_count": lotus_count,
        "leaf_count": leaf_count,
        "hint_extra": "水面是低粗糙假反射（无真实折射/涟漪）；原点池心地面，"
                      "水面 z≈0.12。散布 grass/flower 贴池边补细节。"}


def _stone_lantern(name, params, rng, scale):
    """石灯笼：底座+柱+中台+火袋（发光芯）+笠顶+宝珠。"""
    height = float(params.get("height") or 1.6) * scale
    roof, _column, trim, stone = _cn_materials(params, rng)
    u = height / 2.23  # height 为含宝珠总高（部件按 1.6 基准排布后整体缩放）
    parts = [
        _box(f"{name}_base", (0, 0, 0.10 * u), (0.52 * u, 0.52 * u, 0.20 * u),
             stone, "architecture"),
        _cylinder(f"{name}_pillar", (0, 0, 0.52 * u), 0.11 * u, 0.66 * u,
                  stone, "architecture", vertices=10),
        _box(f"{name}_platform", (0, 0, 0.90 * u), (0.56 * u, 0.56 * u, 0.12 * u),
             trim, "architecture"),
    ]
    glow = _emissive_material("#ffd98a", 2.2, prefix="LanternGlow")
    parts.append(_box(f"{name}_core", (0, 0, 1.14 * u),
                      (0.34 * u, 0.34 * u, 0.36 * u), glow, "architecture"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            parts.append(_box(f"{name}_post{sx}{sy}",
                              (sx * 0.20 * u, sy * 0.20 * u, 1.14 * u),
                              (0.07 * u, 0.07 * u, 0.40 * u), stone,
                              "architecture"))
    parts.append(_box(f"{name}_lintel", (0, 0, 1.36 * u),
                      (0.56 * u, 0.56 * u, 0.09 * u), trim, "architecture"))
    parts += _chinese_roof_parts(f"{name}_cap", 0, 0, 1.40 * u, 0.92 * u,
                                 0.92 * u, 0.30 * u, "wudian", roof, trim, u)
    parts.append(_ico(f"{name}_jewel", (0, 0, height + 0.12 * u), 0.09 * u,
                      trim, "architecture", scale=(1, 1, 1.3)))
    return parts, "architecture", {
        "height": round(height + 0.25 * u, 3),
        "hint_extra": "火袋发光芯+真实点光（light=false 可关）；沿路成对散布。"}



ARCH_BUILDERS = {
    "column": _column,
    "colonnade": _colonnade,
    "arch": _arch,
    "dome": _dome,
    "pediment": _pediment,
    "stairs": _stairs,
    "balustrade": _balustrade,
    "facade": _facade,
    "obelisk": _obelisk,
    "pavilion": _pavilion,
    "chinese_roof": _chinese_roof,
    "moon_gate": _moon_gate,
    "rockery": _rockery,
    "lotus_pond": _lotus_pond,
    "stone_lantern": _stone_lantern,
}


# ------------------------------------------------------------------ 坐标标尺/标记（v0.7）
# 视频作者技巧：说不清改哪里时先放坐标标尺，把点选位置坐标给 AI。
# 标记 = 发光小球 + XYZ 三色轴 + 坐标文字 + 1m 刻度；同时回报半径内
# 物体（到包围盒最近距离），AI 据此精准修局部。action=clear 一键清掉。

MARKER_PREFIX = "DSH_Marker"


def _marker_objects():
    return [obj for obj in bpy.context.scene.objects
            if obj.get("dsh_marker") or obj.name.startswith(MARKER_PREFIX)]


@registry.command("game.marker")
def game_marker(server, params):
    """坐标标尺/定位标记：place 放标记并回报附近物体，clear 清除，list 列标记。"""
    action = str(params.get("action") or "place").lower()
    if action == "clear":
        markers = _marker_objects()
        for obj in markers:
            bpy.data.objects.remove(obj, do_unlink=True)
        return {"action": "clear", "removed": len(markers),
                "hint": "标记已清除，场景恢复干净后再渲染/导出。"}
    if action == "list":
        return {"action": "list",
                "markers": [{"name": obj.name,
                             "location": [round(v, 3) for v in obj.location]}
                            for obj in _marker_objects() if obj.name == MARKER_PREFIX
                            or obj.get("dsh_marker_root")]}
    if action != "place":
        raise protocol.CommandError(f"未知 marker action：{action}", code="BAD_REQUEST",
                                    hint="可用：place / clear / list")
    loc = helpers.as_vector(params.get("location"))
    radius = float(params.get("radius") or 5.0)
    label = str(params.get("label") or f"({loc[0]:.2f}, {loc[1]:.2f}, {loc[2]:.2f})")
    # 同名旧标记先清掉，避免叠一堆
    for obj in _marker_objects():
        bpy.data.objects.remove(obj, do_unlink=True)
    collection = helpers.ensure_collection("Markers")
    parts = []
    ball = _ico(MARKER_PREFIX, tuple(loc), 0.18,
                _emissive_material("#ff3b30", 3.0, prefix="Marker"), "prop")
    helpers.move_to_collection(ball, collection)
    ball["dsh_marker"] = True
    ball["dsh_marker_root"] = True
    parts.append(ball)
    axis_len = min(max(radius, 1.0), 3.0)
    for axis, direction, hex_color in (("X", (1, 0, 0), "#ff3b30"),
                                       ("Y", (0, 1, 0), "#34c759"),
                                       ("Z", (0, 0, 1), "#0a84ff")):
        end = tuple(loc[i] + direction[i] * axis_len for i in range(3))
        beam = _beam(f"{MARKER_PREFIX}_axis{axis}", tuple(loc), end, 0.035,
                     _emissive_material(hex_color, 2.2, prefix="Marker"))
        if beam is not None:
            helpers.move_to_collection(beam, collection)
            beam["dsh_marker"] = True
            parts.append(beam)
        # 1m 刻度小方块（标尺感）
        tick_mat = _emissive_material(hex_color, 1.6, prefix="Marker")
        for step in range(1, int(axis_len) + 1):
            pos = tuple(loc[i] + direction[i] * step for i in range(3))
            tick = _box(f"{MARKER_PREFIX}_tick{axis}{step}", pos, (0.16, 0.16, 0.16),
                        tick_mat, "prop")
            helpers.move_to_collection(tick, collection)
            tick["dsh_marker"] = True
            parts.append(tick)
    text = _text_part(f"{MARKER_PREFIX}_label", label,
                      (loc[0], loc[1], loc[2] + axis_len * 0.45 + 0.5), 0.55,
                      _emissive_material("#ffffff", 2.0, prefix="Marker"),
                      collection_key="prop")
    helpers.move_to_collection(text, collection)
    text["dsh_marker"] = True
    parts.append(text)

    nearby = []
    point = Vector(loc)
    for obj in bpy.context.scene.objects:
        if obj.get("dsh_marker") or obj.name.startswith(MARKER_PREFIX):
            continue
        corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box] \
            if getattr(obj, "bound_box", None) else [Vector(obj.location)]
        lo = Vector((min(c.x for c in corners), min(c.y for c in corners),
                     min(c.z for c in corners)))
        hi = Vector((max(c.x for c in corners), max(c.y for c in corners),
                     max(c.z for c in corners)))
        closest = Vector((min(max(point.x, lo.x), hi.x),
                          min(max(point.y, lo.y), hi.y),
                          min(max(point.z, lo.z), hi.z)))
        distance = (point - closest).length
        if distance <= radius:
            # center_distance：到包围盒中心的距离。prop 是 joined 单
            # 对象、包围盒巨大，distance 常为 0 分不出远近（v0.7.0
            # 实测 radius=8 在穹顶处只回报穹顶一个），中心距离
            # 才能排序判断谁真在标记附近（v0.7.1）。
            center = (lo + hi) / 2
            nearby.append({
                "name": obj.name, "type": obj.type,
                "distance": round(distance, 3),
                "center_distance": round((point - center).length, 3),
                "location": [round(v, 3) for v in obj.location],
                "dimensions": [round(v, 3) for v in obj.dimensions],
                "collection": obj.users_collection[0].name if obj.users_collection else None,
            })
    nearby.sort(key=lambda item: item["center_distance"])
    hint = ("distance 是标记点到物体包围盒的最近距离（0=点在盒内），"
            "center_distance 是到包围盒中心的距离，已按它排序；"
            "修完局部用 action=clear 清标记再渲染。地形等大物体包围盒会罩住标记点，属正常。")
    if len(nearby) <= 1:
        hint += (f" 本次 radius={radius:g} 内只有 {len(nearby)} 个物体：prop 是 joined "
                 "单对象、包围盒巨大（如穹顶），小半径只会回报它自己；"
                 "把 radius 放大到 22 左右再查，才能看到基座/屋脊/中殿等周边件。")
    return {"action": "place", "marker": MARKER_PREFIX,
            "location": [round(v, 3) for v in loc], "label": label,
            "radius": radius, "nearby": nearby[:20], "nearby_total": len(nearby),
            "hint": hint}


@registry.command("game.prop")
def game_prop(server, params):
    """低多边形游戏资产：tree/rock/house/lamp/fence/road/grass/flower +
    花海地铁 station_platform/train/track/neon_sign/tunnel_arch，
    古典建筑 column/colonnade/arch/dome/pediment/stairs/balustrade/facade/obelisk（v0.7），
    国风庭院 pavilion/chinese_roof/moon_gate/rockery/lotus_pond/stone_lantern/reed/shrub/bamboo_fence（v0.8）。

    通用 location/rotation_z/scale/seed/name；seed 决定配色与形态扰动，
    每栋房子/每棵树换个 seed 就不一样。details=false 可关房子细节件。
    flower glow=true 为发光花瓣（赛博花海）；地铁资产坐标约定见上方注释。
    """
    kind = str(params.get("kind") or "").lower()
    loc = helpers.as_vector(params.get("location"))
    scale = float(params.get("scale") or 1.0)
    rot = math.radians(float(params.get("rotation_z") or 0.0))
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed * 7919 + sum(ord(c) for c in kind))
    name = str(params.get("name") or kind.capitalize() or "Prop")
    parts, collection, extra = [], "prop", {}

    if kind == "tree":
        parts, collection = _tree(name, params, rng, scale)
    elif kind == "house":
        parts, collection = _house(name, params, rng, scale)
    elif kind == "rock":
        radius = float(params.get("radius") or 0.8) * scale
        bury = float(params.get("bury") if params.get("bury") is not None else 0.35)
        rock = _ico(name, (0, 0, radius * (1 - bury) * 0.8), radius,
                    _pool_material("Rock", ROCKS, rng, params.get("color")), "prop")
        for vert in rock.data.vertices:
            vert.co *= rng.uniform(0.72, 1.28)
        rock.scale = (rng.uniform(0.9, 1.25), rng.uniform(0.8, 1.1), rng.uniform(0.55, 0.85))
        parts, collection = [rock], "prop"
    elif kind == "grass":
        # 草丛：一簇倾斜小锥，散布几百株做点缀层
        blades = max(3, min(int(params.get("blades") or 7), 15))
        h = float(params.get("height") or 0.45) * scale
        for i in range(blades):
            ang, dist = rng.uniform(0, math.tau), rng.uniform(0, 0.16) * scale
            tilt = rng.uniform(0.08, 0.35)
            parts.append(_cone(f"{name}_blade{i}",
                               (dist * math.cos(ang), dist * math.sin(ang), h * rng.uniform(0.4, 0.55)),
                               0.07 * scale, h * rng.uniform(0.8, 1.25),
                               _pool_material("Grass", GRASSES, rng, params.get("color")),
                               "vegetation", vertices=5,
                               rotation=(tilt * math.cos(ang), tilt * math.sin(ang), 0)))
        collection = "vegetation"
    elif kind == "flower":
        h = float(params.get("height") or 0.4) * scale
        glow = params.get("glow") is True
        glow_strength = float(params.get("glow_strength") or 1.4)
        parts.append(_cylinder(f"{name}_stem", (0, 0, h / 2), 0.02 * scale, h,
                               _pool_material("Grass", GRASSES, rng), "vegetation", vertices=5))
        if glow:  # 发光花瓣：粉/紫/白色板 + Emission，散布换色仍走发光池
            petal_color = str(params.get("color") or rng.choice(FLOWER_GLOW))
            petal_mat = _emissive_material(petal_color, glow_strength, prefix="PetalGlow")
            center_mat = _emissive_material("#ffe9a8", glow_strength, prefix="PetalGlow")
        else:
            petal_mat = _pool_material("Petal", FLOWER_PETALS, rng, params.get("color"))
            center_mat = _material("LP_FlowerCenter", "#f5c542")
        for i in range(5):
            ang = math.tau * i / 5 + rng.uniform(-0.1, 0.1)
            parts.append(_ico(f"{name}_petal{i}",
                              (0.09 * scale * math.cos(ang), 0.09 * scale * math.sin(ang), h),
                              0.075 * scale, petal_mat, "vegetation", scale=(1.0, 1.0, 0.45)))
        parts.append(_ico(f"{name}_center", (0, 0, h + 0.03 * scale), 0.05 * scale,
                          center_mat, "vegetation", scale=(1.0, 1.0, 0.7)))
        collection = "vegetation"
    elif kind == "lamp":
        h = float(params.get("height") or 3.2) * scale
        metal = _material("LP_LampMetal", "#3a3f44")
        parts.append(_cylinder(f"{name}_base", (0, 0, 0.18 * scale), 0.16 * scale, 0.36 * scale,
                               metal, "prop", vertices=8, radius_top=0.09 * scale))
        parts.append(_cylinder(f"{name}_pole", (0, 0, h / 2), 0.055 * scale, h, metal, "prop", vertices=6))
        arm = float(params.get("arm") if params.get("arm") is not None else 0.7) * scale
        bulb_x = arm
        if arm > 0.01:  # 横臂 + 斜撑
            parts.append(_cylinder(f"{name}_arm", (arm / 2, 0, h - 0.05 * scale), 0.04 * scale, arm,
                                   metal, "prop", vertices=6, rotation=(0, math.pi / 2, 0)))
            parts.append(_cylinder(f"{name}_brace", (arm * 0.32, 0, h - 0.32 * scale), 0.025 * scale,
                                   arm * 0.85, metal, "prop", vertices=5,
                                   rotation=(0, math.radians(52), 0)))
        parts.append(_cylinder(f"{name}_shade", (bulb_x, 0, h + 0.10 * scale), 0.30 * scale, 0.22 * scale,
                               metal, "prop", vertices=8, radius_top=0.10 * scale))
        mat = _material("LP_LampGlow", "#ffd98a")
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            for key in ("Emission Color", "Emission"):
                if key in bsdf.inputs:
                    bsdf.inputs[key].default_value = (1.0, 0.75, 0.35, 1.0)
                    break
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = 2.5
        parts.append(_ico(f"{name}_bulb", (bulb_x, 0, h - 0.06 * scale), 0.15 * scale, mat, "prop"))
        collection = "prop"
        obj = _join(parts, name, collection)
        obj.location, obj.rotation_euler = loc, (0.0, 0.0, rot)
        if params.get("light", True):
            light_data = bpy.data.lights.new(f"{name}_light", type="POINT")
            light_data.energy = float(params.get("light_energy") or 30.0)
            light_data.color = (1.0, 0.8, 0.55)
            light_data.shadow_soft_size = 0.25
            light_obj = bpy.data.objects.new(f"{name}_light", light_data)
            bpy.context.scene.collection.objects.link(light_obj)
            light_obj.location = (loc[0] + bulb_x * math.cos(rot), loc[1] + bulb_x * math.sin(rot),
                                  loc[2] + h - 0.06 * scale)
            _finish(light_obj, "lighting")
        helpers.select_only([obj], active=obj)
        return {**helpers.describe_object(obj), "kind": kind, "collection": COLLECTIONS[collection]}
    elif kind == "reed":
        # 芦苇/水草丛：细长茎 + 棕色穗头 + 长叶，池边前景层
        stalks = max(5, min(int(params.get("count") or 14), 40))
        h = float(params.get("height") or 1.5) * scale
        stem_mat = _pool_material("Grass", ["#5d7d4a", "#6b8a52", "#4f6f42"], rng,
                                  params.get("color"))
        head_mat = _material("LP_ReedHead", "#7a5a38")
        for i in range(stalks):
            ang, dist = rng.uniform(0, math.tau), rng.uniform(0, 0.34) * scale
            x, y = dist * math.cos(ang), dist * math.sin(ang)
            sh = h * rng.uniform(0.75, 1.2)
            tilt = rng.uniform(0.03, 0.16)
            parts.append(_cylinder(f"{name}_stalk{i}", (x, y, sh / 2),
                                   0.016 * scale, sh, stem_mat, "vegetation",
                                   vertices=5,
                                   rotation=(tilt * math.cos(ang),
                                             tilt * math.sin(ang), 0)))
            if rng.random() < 0.75:  # 穗头
                parts.append(_cone(f"{name}_head{i}",
                                   (x + tilt * sh * 0.4 * math.sin(ang),
                                    y - tilt * sh * 0.4 * math.cos(ang),
                                    sh + 0.14 * scale),
                                   0.045 * scale, 0.34 * scale, head_mat,
                                   "vegetation", vertices=6))
            for j in range(2):  # 长叶
                lang = rng.uniform(0, math.tau)
                parts.append(_cone(f"{name}_leaf{i}_{j}",
                                   (x, y, sh * rng.uniform(0.3, 0.45)),
                                   0.035 * scale, sh * rng.uniform(0.7, 1.0),
                                   stem_mat, "vegetation", vertices=4,
                                   rotation=(rng.uniform(0.35, 0.6) * math.cos(lang),
                                             rng.uniform(0.35, 0.6) * math.sin(lang), 0)))
        collection = "vegetation"
    elif kind == "shrub":
        # 灌木丛：v0.9 默认细枝+阔叶卡簇，leaf_cards=false 回退叶团；
        # 点缀小花，中景填充
        radius = float(params.get("radius") or 0.8) * scale
        variant = str(params.get("variant") or "green").lower()
        if variant not in LEAF_TIERS:
            variant = "green"
        if _leaf_cards_enabled(params):
            twig_mat = _pool_material("Trunk", TRUNKS, rng)
            shrub_cards = {"dark": [], "mid": [], "light": []}
            for i in range(rng.randint(7, 10)):
                ang = rng.uniform(0, math.tau)
                reach = radius * rng.uniform(0.45, 0.95)
                tip = Vector((reach * math.cos(ang), reach * math.sin(ang),
                              radius * rng.uniform(0.55, 1.15)))
                parts.append(_branch(f"{name}_twig{i}", (0, 0, 0.05 * scale),
                                     tuple(tip), 0.035 * scale, 0.012 * scale,
                                     twig_mat, vertices=5))
                for _ in range(max(2, round(4 * _leaf_density(params)))):
                    point = tip + Vector((rng.gauss(0, 0.22), rng.gauss(0, 0.22),
                                          rng.gauss(0, 0.16))) * radius
                    tier = "light" if point.z > radius * 0.85 else \
                        rng.choice(("dark", "mid", "mid"))
                    width = radius * rng.choice((rng.uniform(0.38,0.55), rng.uniform(0.55,0.80), rng.uniform(0.80,1.0)))
                    _cross_cards(shrub_cards[tier], point, width,
                                 width * 0.9, rng)
            for tier in ("dark", "mid", "light"):
                if shrub_cards[tier]:
                    parts.append(_card_mesh(
                        f"{name}_leafcards_{tier}", shrub_cards[tier],
                        _leaf_card_material("broad", variant, tier, rng,
                                            params.get("color"))))
        for i in range(rng.randint(4, 6) if not _leaf_cards_enabled(params) else 0):
            ang, dist = rng.uniform(0, math.tau), rng.uniform(0, 0.55) * radius
            tier = rng.choice(("dark", "mid", "mid", "light"))
            blob = _foliage_blob(
                f"{name}_blob{i}",
                (dist * math.cos(ang), dist * math.sin(ang),
                 radius * rng.uniform(0.45, 0.8)),
                radius * rng.uniform(0.5, 0.78),
                _leaf_material(variant, tier, rng, params.get("color")),
                rng, 0.7, subdivisions=1)
            blob.scale.z *= 0.72
            parts.append(blob)
        if params.get("flowers", True):
            for i in range(rng.randint(5, 9)):
                ang, dist = rng.uniform(0, math.tau), rng.uniform(0.5, 0.95) * radius
                parts.append(_ico(f"{name}_bloom{i}",
                                  (dist * math.cos(ang), dist * math.sin(ang),
                                   radius * rng.uniform(0.7, 1.25)),
                                  0.07 * scale,
                                  _pool_material("Petal", FLOWER_PETALS, rng),
                                  "vegetation"))
        collection = "vegetation"
    elif kind == "bamboo_fence":
        # 竹篱：竖竹竿密排 + 横绑杆，庭院背景边界
        length = float(params.get("length") or 8.0) * scale
        h = float(params.get("height") or 1.7) * scale
        poles = max(4, min(int(length / (0.22 * scale)), 90))
        bamboo = _pool_material("Bamboo", ["#a8a06a", "#97955e", "#b5ac76",
                                           "#8a8f56"], rng, params.get("color"))
        dark = _material("LP_BambooTie", "#5d5138")
        for i in range(poles):
            x = -length / 2 + length * i / max(1, poles - 1)
            ph = h * rng.uniform(0.92, 1.05)
            parts.append(_cylinder(f"{name}_pole{i}",
                                   (x, rng.uniform(-0.02, 0.02) * scale, ph / 2),
                                   0.035 * scale, ph, bamboo, "prop",
                                   vertices=6,
                                   rotation=(rng.uniform(-0.02, 0.02),
                                             rng.uniform(-0.03, 0.03), 0)))
        for rail_z in (0.35, 0.72):
            parts.append(_cylinder(f"{name}_rail{rail_z}",
                                   (0, 0.06 * scale, h * rail_z),
                                   0.03 * scale, length, dark, "prop",
                                   vertices=6, rotation=(0, math.pi / 2, 0)))
        collection = "prop"
    elif kind == "fence":
        length = float(params.get("length") or 6.0) * scale
        posts = max(2, int(params.get("posts") or round(length / 1.4) + 1))
        for i in range(posts):
            t = -length / 2 + length * i / (posts - 1)
            post_h = 1.1 * scale * rng.uniform(0.94, 1.06)
            mat = _pool_material("FenceWood", ["#8a6a45", "#7d5f3d", "#97754e"], rng, params.get("color"))
            parts.append(_box(f"{name}_post{i}", (t, 0, post_h / 2),
                              (0.13 * scale, 0.13 * scale, post_h), mat, "prop",
                              rotation=(rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03), 0)))
            parts.append(_cone(f"{name}_cap{i}", (t, 0, post_h + 0.07 * scale), 0.12 * scale,
                               0.15 * scale, mat, "prop", vertices=4, rotation=(0, 0, math.pi / 4)))
        for rail_z in (0.42, 0.82):
            mat = _pool_material("FenceWood", ["#8a6a45", "#7d5f3d"], rng, params.get("color"))
            parts.append(_box(f"{name}_rail{rail_z}", (0, 0.05 * scale, rail_z * scale),
                              (length, 0.05 * scale, 0.15 * scale), mat, "prop"))
        collection = "prop"
    elif kind == "road":
        points = params.get("points") or [[-15, 0, 0.02], [15, 0, 0.02]]
        width = float(params.get("width") or 3.0)
        pts = [Vector((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.02)) for p in points]
        if len(pts) < 2:
            raise protocol.CommandError("road 需要至少 2 个 points。", code="BAD_REQUEST")
        base = _hex_linear(str(params.get("color") or "#b09a72"))
        shoulder = _hex_linear("#8f7c5c")
        track = tuple(c * 0.78 for c in base)
        # 路肩（宽、深）→ 路面（顶点色斑驳）→ 两条车辙（深色窄带）
        parts.append(_ribbon(f"{name}_shoulder", pts, width + 0.7, 0.0, [shoulder] * len(pts)))
        road_colors = [tuple(min(1.0, c * rng.uniform(0.9, 1.1)) for c in base) for _ in pts]
        parts.append(_ribbon(name, pts, width, 0.015, road_colors))
        for side_sign in (-1, 1):
            offset_pts = []
            for i, point in enumerate(pts):
                if i == 0:
                    direction = (pts[1] - pts[0]).normalized()
                elif i == len(pts) - 1:
                    direction = (pts[-1] - pts[-2]).normalized()
                else:
                    direction = (pts[i + 1] - pts[i - 1]).normalized()
                side = Vector((-direction.y, direction.x, 0)).normalized()
                offset_pts.append(point + side * side_sign * width * 0.26)
            parts.append(_ribbon(f"{name}_track{side_sign}", offset_pts, width * 0.2, 0.03,
                                 [track] * len(pts)))
        # 路边石：沿两侧随机小石头
        if params.get("edge_stones", True):
            total_len = sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))
            stone_count = min(120, int(total_len * 1.2))
            for i in range(stone_count):
                seg = rng.randrange(len(pts) - 1)
                t = rng.random()
                point = pts[seg].lerp(pts[seg + 1], t)
                direction = (pts[seg + 1] - pts[seg]).normalized()
                side = Vector((-direction.y, direction.x, 0)).normalized()
                pos = point + side * rng.choice((-1, 1)) * (width / 2 + rng.uniform(0.25, 0.55))
                radius = rng.uniform(0.10, 0.26)
                parts.append(_ico(f"{name}_stone{i}", (pos.x, pos.y, pos.z + radius * 0.35), radius,
                                  _pool_material("Rock", ROCKS, rng), "terrain",
                                  scale=(1.0, rng.uniform(0.8, 1.1), 0.65)))
        collection = "terrain"
        obj = _join(parts, name, collection)
        helpers.select_only([obj], active=obj)
        return {**helpers.describe_object(obj), "kind": kind, "collection": COLLECTIONS[collection]}
    elif kind == "track":
        parts, collection, extra = _track(name, params, rng, scale)
    elif kind == "train":
        parts, collection, extra = _train(name, params, rng, scale)
    elif kind == "station_platform":
        parts, collection, extra = _station_platform(name, params, rng, scale)
    elif kind == "neon_sign":
        parts, collection, extra = _neon_sign(name, params, rng, scale)
    elif kind == "tunnel_arch":
        parts, collection, extra = _tunnel_arch(name, params, rng, scale)
    elif kind in ARCH_BUILDERS:
        parts, collection, extra = ARCH_BUILDERS[kind](name, params, rng, scale)
    else:
        raise protocol.CommandError(
            f"未知 prop kind：{kind}", code="BAD_REQUEST",
            hint="可用：tree / rock / house / lamp / fence / road / grass / flower / "
                 "station_platform / train / track / neon_sign / tunnel_arch / "
                 "column / colonnade / arch / dome / pediment / stairs / balustrade / facade / obelisk / "
                 "pavilion / chinese_roof / moon_gate / rockery / lotus_pond / stone_lantern / reed / shrub / bamboo_fence",
        )

    obj = _join(parts, name, collection) if len(parts) > 1 else _reset_origin(parts[0])
    obj.location, obj.rotation_euler = loc, (0.0, 0.0, rot)
    if params.get("sway") and obj.data.shape_keys and "Sway" in obj.data.shape_keys.key_blocks:
        block = obj.data.shape_keys.key_blocks["Sway"]
        for frame, value in ((1, 0.0), (30, 1.0), (60, 0.0), (90, -0.6), (120, 0.0)):
            block.value = value
            block.keyframe_insert("value", frame=frame)
        block.value = 0.0
    if len(parts) == 1 and obj.name != name:
        obj.name = name
    # 霓虹/站台配真实点光源（Emission 本身不照亮周围，Eevee 需光源补氛围）
    if params.get("light", True) and kind in ("neon_sign", "station_platform", "stone_lantern"):
        cos_r, sin_r = math.cos(rot), math.sin(rot)

        def world_offset(dx, dy, dz):
            return (loc[0] + dx * cos_r - dy * sin_r,
                    loc[1] + dx * sin_r + dy * cos_r, loc[2] + dz)

        if kind == "neon_sign":
            glow_hex = str(params.get("color") or "#ff4fa3")
            _point_light(f"{name}_light", world_offset(0, -1.2 * scale, 0.8 * scale),
                         _hex_linear(glow_hex), float(params.get("light_energy") or 60.0))
        elif kind == "stone_lantern":
            lantern_h = float(params.get("height") or 1.6) * scale
            _point_light(f"{name}_light", world_offset(0, 0, lantern_h * 0.72),
                         (1.0, 0.78, 0.45),
                         float(params.get("light_energy") or 18.0))
        else:
            length = float(params.get("length") or 60.0) * scale
            for i, (lx, hex_color) in enumerate(((-length * 0.3, "#ff6fae"),
                                                 (0.0, "#cfeaff"),
                                                 (length * 0.3, "#38bdf8"))):
                _point_light(f"{name}_light{i}", world_offset(lx, -1.0 * scale, 4.6 * scale),
                             _hex_linear(hex_color),
                             float(params.get("light_energy") or 500.0))
    helpers.select_only([obj], active=obj)
    result = {**helpers.describe_object(obj), "kind": kind, "collection": COLLECTIONS[collection]}
    hint_extra = extra.pop("hint_extra", None)
    result.update(extra)
    if hint_extra:
        result["hint"] = hint_extra
    return result


# ------------------------------------------------------------------ 散布


def _vary_copy_colors(copy, rng):
    """linked 副本逐个换色：材质槽切到 OBJECT 链接，叶/岩/草/瓣从色板重抽。"""
    pools = tuple(
        (f"Leaves{tier.capitalize()}Willow", WILLOW_TIERS[tier])
        for tier in ("dark", "light", "mid")
    ) + tuple(
        (f"Leaves{tier.capitalize()}{variant.capitalize()}", LEAF_TIERS[variant][tier])
        for variant in LEAF_TIERS for tier in ("dark", "light", "mid")
    ) + (("LeavesDark", LEAF_TIERS["green"]["dark"]),
         ("LeavesLight", LEAF_TIERS["green"]["light"]),
         ("Leaves", LEAF_GREENS), ("Rock", ROCKS), ("Grass", GRASSES),
         ("Petal", FLOWER_PETALS), ("Trunk", TRUNKS))
    for slot in copy.material_slots:
        original = slot.material
        if original is None:
            continue
        if "PetalGlow" in original.name:  # 发光花瓣换色仍保持发光
            slot.link = "OBJECT"
            slot.material = _emissive_material(rng.choice(FLOWER_GLOW), 1.4, prefix="PetalGlow")
            continue
        for prefix, palette in pools:
            if prefix in original.name:
                slot.link = "OBJECT"
                color = rng.choice(palette)
                if "_Card" in original.name:
                    # 叶卡材质换色：重建带纹理的叶卡材质，不退回纯色
                    kind = next((k for k in ("broad", "needle", "willow")
                                 if f"_Card{k.capitalize()}_" in original.name),
                                "broad")
                    slot.material = _leaf_card_material(
                        kind, "green", "mid", rng, fixed_color=color,
                        name_prefix=prefix)
                else:
                    slot.material = _material(
                        f"LP_{prefix}_{color.lstrip('#')}", color)
                break


@registry.command("game.scatter")
def game_scatter(server, params):
    """把源对象随机散布 N 个：位置/朝向/缩放/倾斜/颜色都有变化。

    source/count/center/area_radius|area_size/avoid_radius/seed 同前；
    scale_range 默认 [0.7,1.45]；tilt 随机倾斜弧度上限（默认 0.05）；
    vary_color=true（默认）linked 副本也逐个换色（色板池，材质不爆炸）。
    """
    source = helpers.get_object(params.get("source"))
    # 上限 5000：花海可密铺；但每个副本是一个对象，>2000 视口会明显变卡，
    # 常规花海 800–1500 株已足够密（见 recipes 花海地铁配方）。
    count = max(1, min(int(params.get("count") or 50), 5000))
    center = helpers.as_vector(params.get("center"))
    avoid = float(params.get("avoid_radius") or 0.0)
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed)
    linked = params.get("linked", True) is not False
    align_ground = params.get("align_ground", True) is not False
    vary_color = params.get("vary_color", True) is not False
    tilt = float(params.get("tilt") if params.get("tilt") is not None else 0.05)
    scale_range = params.get("scale_range") or [0.7, 1.45]
    s_min, s_max = float(scale_range[0]), float(scale_range[1])
    area_size = params.get("area_size")
    area_radius = float(params.get("area_radius") or 25.0)
    collection_name = str(params.get("collection") or "Vegetation")
    collection = helpers.ensure_collection(collection_name)

    created, attempts = [], 0
    while len(created) < count and attempts < count * 30:
        attempts += 1
        if area_size:
            px = center[0] + rng.uniform(-float(area_size[0]) / 2, float(area_size[0]) / 2)
            py = center[1] + rng.uniform(-float(area_size[1]) / 2, float(area_size[1]) / 2)
        else:
            angle, radius = rng.uniform(0, math.tau), area_radius * math.sqrt(rng.random())
            px, py = center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle)
        if math.hypot(px - center[0], py - center[1]) < avoid:
            continue
        pz = _ground_height(px, py) if align_ground else center[2]
        copy = source.copy()
        if not linked and source.data is not None:
            copy.data = source.data.copy()
        copy.name = f"{source.name}_scatter{len(created)}"
        copy.location = (px, py, pz)
        s = rng.uniform(s_min, s_max)
        copy.scale = (source.scale.x * s * rng.uniform(0.9, 1.1),
                      source.scale.y * s * rng.uniform(0.9, 1.1),
                      source.scale.z * s * rng.uniform(0.85, 1.2))
        copy.rotation_euler = (source.rotation_euler.x + rng.uniform(-tilt, tilt),
                               source.rotation_euler.y + rng.uniform(-tilt, tilt),
                               source.rotation_euler.z + rng.uniform(0, math.tau))
        collection.objects.link(copy)
        if vary_color:
            _vary_copy_colors(copy, rng)
        created.append(copy.name)
    bpy.context.view_layer.update()
    return {
        "source": source.name, "created": len(created), "seed": seed,
        "linked": linked, "collection": collection_name, "names": created[:20],
        "hint": "副本已做缩放/倾斜/换色变化；linked 共享网格省内存，导出 GLB 展开为独立节点。",
    }


# ------------------------------------------------------------------ 氛围


ATMOSPHERE = {
    "day": {"sun_energy": 4.5, "sun_color": (1.0, 0.96, 0.9), "sun_elevation": 52, "sun_angle": 0.6,
            "world": (0.42, 0.63, 0.95), "world_strength": 0.55, "fog": None},
    "sunset": {"sun_energy": 3.6, "sun_color": (1.0, 0.52, 0.28), "sun_elevation": 9, "sun_angle": 1.2,
               "world": (0.92, 0.5, 0.38), "world_strength": 0.42,
               "fog": {"color": (0.92, 0.56, 0.42), "density": 0.0035}},
    "night": {"sun_energy": 0.4, "sun_color": (0.6, 0.7, 1.0), "sun_elevation": 38, "sun_angle": 0.8,
              "world": (0.04, 0.07, 0.17), "world_strength": 0.32,
              "fog": {"color": (0.07, 0.09, 0.19), "density": 0.005}},
    "overcast": {"sun_energy": 1.7, "sun_color": (0.9, 0.92, 0.95), "sun_elevation": 62, "sun_angle": 4.0,
                 "world": (0.68, 0.72, 0.79), "world_strength": 0.75,
                 "fog": {"color": (0.73, 0.76, 0.81), "density": 0.0028}},
    # 赛博朋克：深蓝紫环境 + 粉/青/紫霓虹点光 + 紫雾（花海地铁夜景）
    # v0.5.1 实测调亮：太阳 0.25→0.7、雾 0.0055→0.0032、曝光 +0.22，
    # 霓虹点光从轨道外侧/后墙外扩到站台侧+列车侧各三盏（原三盏照不到
    # 列车朝站台那侧，整面全黑，需用户手加补光）。
    "cyberpunk": {"sun_energy": 0.7, "sun_color": (0.55, 0.6, 1.0), "sun_elevation": 30, "sun_angle": 1.0,
                  "world": (0.07, 0.06, 0.20), "world_strength": 0.65, "exposure": 0.22,
                  "fog": {"color": (0.16, 0.08, 0.30), "density": 0.0032},
                  "neon_lights": [("GameNeonPink", (-18, -7, 5), "#ff4fa3", 900),
                                  ("GameNeonCyan", (18, -7, 5), "#22d3ee", 900),
                                  ("GameNeonViolet", (0, -9, 7), "#8b5cf6", 700),
                                  ("GameNeonPlatformPink", (-16, 6.5, 4.5), "#ff4fa3", 650),
                                  ("GameNeonPlatformWhite", (0, 6.5, 4.8), "#cfe6ff", 550),
                                  ("GameNeonPlatformCyan", (16, 6.5, 4.5), "#22d3ee", 650)]},
    "neon": None,  # cyberpunk 别名（下方解析）
    # 花海黄昏：粉橙晚霞 + 玫瑰雾 + 一盏粉霓虹补光（Bloomline 黄昏版）
    # 国风清晨：暖阳低角度长影 + 青绿暗部环境 + 薄雾（庭院晨光）
    "morning_garden": {"sun_energy": 4.2, "sun_color": (1.0, 0.82, 0.58),
                       "sun_elevation": 14, "sun_angle": 1.6,
                       "world": (0.55, 0.72, 0.66), "world_strength": 0.5,
                       "fog": {"color": (0.72, 0.80, 0.72), "density": 0.0022}},
    "bloom_dusk": {"sun_energy": 2.6, "sun_color": (1.0, 0.45, 0.42), "sun_elevation": 6, "sun_angle": 1.4,
                   "world": (0.85, 0.42, 0.52), "world_strength": 0.5,
                   "fog": {"color": (0.88, 0.48, 0.58), "density": 0.003},
                   "neon_lights": [("GameNeonPink", (0, -8, 4), "#ff6fae", 450),
                                  ("GameNeonPlatformPink", (0, 6.5, 4.5), "#ff8fbe", 350)]},
}
ATMOSPHERE["neon"] = ATMOSPHERE["cyberpunk"]


def _resolve_fog(value, preset):
    """fog 参数归一化：None/True=预设雾，False=关雾，dict=自定义。

    dict 可只给 density 或 color（缺项用预设/默认补齐）；color 接受
    [r,g,b] 或 #rrggbb。非法类型给中文友好报错（v0.5.0 传 fog=true
    会把 bool 当 dict 下标，报 'bool' object is not subscriptable）。
    """
    if value is None or value is True:
        return preset["fog"]
    if value is False:
        return None
    if isinstance(value, dict):
        base = preset["fog"] or {"color": (0.5, 0.5, 0.6), "density": 0.003}
        color = value.get("color", base["color"])
        if isinstance(color, str):
            color = _hex_linear(color)
        try:
            density = float(value.get("density", base["density"]))
            color = tuple(float(c) for c in color[:3])
        except (TypeError, ValueError, IndexError):
            raise protocol.CommandError(
                "fog 字典格式不对：density 要数字，color 要 [r,g,b] 或 #rrggbb",
                code="BAD_REQUEST", hint='例：fog={"density": 0.003, "color": "#2a1445"}，或 fog=true/false')
        return {"color": color, "density": density}
    raise protocol.CommandError(
        f"fog 参数类型不对（收到 {type(value).__name__}）：要 true/false 或字典",
        code="BAD_REQUEST", hint='fog=true 用预设雾，fog=false 关雾，fog={"density":0.003} 自定义')


@registry.command("game.atmosphere")
def game_atmosphere(server, params):
    """一键氛围：太阳（低角度长阴影）+ 天空 + 雾 + 出片色彩管理。

    preset=day/sunset/night/overcast/cyberpunk（别名 neon）/bloom_dusk/morning_garden。
    god_rays=true 开真体积丁达尔（高密度体积+前向散射）：Cycles CPU 极慢，
    推荐本机 Eevee/GPU；无头预览可用假光束示意，别冒充真体积。
    cyberpunk/bloom_dusk 额外放粉/青/紫霓虹点光，切回其它预设自动移除。
    默认把 view_transform 设为 Standard（low-poly 色板在 AgX 下会发灰），
    standard_color=false 可关。
    """
    preset_name = str(params.get("preset") or "day").lower()
    preset = ATMOSPHERE.get(preset_name)
    if preset is None:
        raise protocol.CommandError(f"未知氛围 preset：{preset_name}", code="BAD_REQUEST",
                                    hint="可用：day / sunset / night / overcast / cyberpunk / bloom_dusk / morning_garden")
    scene = bpy.context.scene
    azimuth = math.radians(float(params.get("sun_azimuth") or 35.0))
    elevation = math.radians(float(params.get("sun_elevation") or preset["sun_elevation"]))

    sun = bpy.data.objects.get("GameSun")
    if sun is None:
        sun_data = bpy.data.lights.new("GameSun", type="SUN")
        sun = bpy.data.objects.new("GameSun", sun_data)
        scene.collection.objects.link(sun)
    sun.data.energy = float(params.get("sun_energy") or preset["sun_energy"])
    sun.data.color = preset["sun_color"]
    if hasattr(sun.data, "angle"):
        sun.data.angle = math.radians(preset["sun_angle"])  # 软阴影
    sun.rotation_euler = (math.pi / 2 - elevation, 0.0, azimuth)
    helpers.move_to_collection(sun, helpers.ensure_collection("Lighting"))

    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (*preset["world"], 1.0)
        bg.inputs[1].default_value = preset["world_strength"]

    fog = _resolve_fog(params.get("fog", None), preset)
    god_rays = params.get("god_rays") is True
    if god_rays:  # 真体积光束：密度拉高 + 前向散射，太阳低角度才出柱
        base = fog or {"color": (0.85, 0.82, 0.70), "density": 0.0}
        fog = {"color": base["color"],
               "density": max(float(base["density"]), 0.012)}
    for node in list(world.node_tree.nodes):
        if node.name == "GameFog":
            world.node_tree.nodes.remove(node)
    if fog:
        output = world.node_tree.nodes.get("World Output")
        volume = world.node_tree.nodes.new("ShaderNodeVolumePrincipled")
        volume.name = "GameFog"
        volume.inputs["Color"].default_value = (*fog["color"], 1.0)
        volume.inputs["Density"].default_value = float(fog["density"])
        if god_rays and "Anisotropy" in volume.inputs:
            volume.inputs["Anisotropy"].default_value = 0.65
        if output is not None:
            world.node_tree.links.new(volume.outputs[0], output.inputs["Volume"])

    # 霓虹点光：先清掉上一预设的，再按本预设放（切回白天不留粉光）
    for obj in list(bpy.data.objects):
        if obj.name.startswith("GameNeon"):
            bpy.data.objects.remove(obj, do_unlink=True)
    neon_count = 0
    for light_name, light_loc, hex_color, energy in preset.get("neon_lights", []):
        _point_light(light_name, light_loc, _hex_linear(hex_color), energy)
        neon_count += 1

    exposure = params.get("exposure", preset.get("exposure"))
    if exposure is not None:
        try:
            scene.view_settings.exposure = float(exposure)
        except Exception:
            pass
    if params.get("standard_color", True):
        try:
            scene.view_settings.view_transform = "Standard"
        except Exception:
            pass
    # Eevee 阴影友好：开阴影与环境光遮蔽（属性存在才设，兼容各版本）
    eevee = getattr(scene, "eevee", None)
    if eevee is not None:
        for attr, value in (("use_shadows", True), ("use_gtao", True),
                            ("shadow_cube_size", "1024"), ("shadow_cascade_size", "1024")):
            if hasattr(eevee, attr):
                try:
                    setattr(eevee, attr, value)
                except Exception:
                    pass

    return {"preset": preset_name, "sun": "GameSun", "sun_energy": sun.data.energy,
            "fog": bool(fog), "god_rays": god_rays, "neon_lights": neon_count,
            "hint": "已设 Standard 色彩管理保饱和 + Eevee 阴影/AO；视口切到材质预览（Z→Material Preview）"
                    "才能看到光影与霓虹，实色模式永远是平的。雾/天空/霓虹光导出引擎后需重设。"}
