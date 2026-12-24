"""游戏场景命令：地形、散布、低多边形资产、氛围预设（v0.4 精致化）。

目标是「一句话搭一个精致的 low-poly 游戏场景」。精致感来自四件事：
变化（每棵树/每栋房子大小、色相、朝向都不同）、细节件（烟囱、窗框、
台阶、屋檐）、地面过渡（顶点色按高度+坡度平滑混合，不硬分色）、
点缀层（草丛、小花、路边石）。所有随机带 seed 可复现；颜色走有限
色板材质池，同色复用，材质数量不随散布数量爆炸。
对象按集合归类（Terrain/Buildings/Props/Vegetation/Lighting）。
"""

import math
import random

import bpy  # type: ignore[import-not-found]
from mathutils import Vector  # type: ignore[import-not-found]

import dsh_helpers as helpers
import dsh_protocol as protocol
import dsh_registry as registry

COLLECTIONS = {
    "terrain": "Terrain",
    "building": "Buildings",
    "prop": "Props",
    "vegetation": "Vegetation",
    "lighting": "Lighting",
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
FLOWER_PETALS = ["#e88bb0", "#f2c14e", "#ffffff", "#b388eb", "#f28b82"]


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


def _tree(name, params, rng, scale):
    style = str(params.get("style") or "pine").lower()
    variant = str(params.get("variant") or "green").lower()
    palette = {"autumn": LEAF_AUTUMN, "spring": LEAF_SPRING}.get(variant, LEAF_GREENS)
    trunk_h = float(params.get("trunk_height") or 1.2) * scale * rng.uniform(0.85, 1.2)
    crown_r = float(params.get("crown_radius") or 1.1) * scale
    trunk_mat = _pool_material("Trunk", TRUNKS, rng, params.get("trunk_color"))
    parts = [_cylinder(f"{name}_trunk", (0, 0, trunk_h / 2), 0.20 * scale, trunk_h,
                       trunk_mat, "vegetation", vertices=7, radius_top=0.11 * scale)]
    # 根部小隆起，落地不悬空感
    parts.append(_cylinder(f"{name}_roots", (0, 0, 0.09 * scale), 0.34 * scale, 0.18 * scale,
                           trunk_mat, "vegetation", vertices=7, radius_top=0.20 * scale))
    if style == "round":
        # 多球簇：主冠 + 3-5 个错落小球，每球色相微差
        blobs = [(0, 0, trunk_h + crown_r * 0.95, crown_r)]
        for _ in range(rng.randint(3, 5)):
            ang, dist = rng.uniform(0, math.tau), crown_r * rng.uniform(0.45, 0.8)
            blobs.append((dist * math.cos(ang), dist * math.sin(ang),
                          trunk_h + crown_r * rng.uniform(0.55, 1.25), crown_r * rng.uniform(0.5, 0.75)))
        for i, (bx, by, bz, br) in enumerate(blobs):
            mat = _pool_material("Leaves", palette, rng, params.get("color"))
            parts.append(_ico(f"{name}_crown{i}", (bx, by, bz), br, mat, "vegetation",
                              scale=(1.0, rng.uniform(0.85, 1.0), rng.uniform(0.8, 0.95))))
    else:  # pine：4-5 层错落锥，层间半径/高度/偏移/色相都扰动
        layers = max(3, min(int(params.get("layers") or rng.randint(4, 5)), 7))
        total_h = float(params.get("crown_height") or 3.2) * scale
        for i in range(layers):
            t = i / max(1, layers - 1)
            radius = crown_r * (1.15 - 0.72 * t) * rng.uniform(0.9, 1.1)
            depth = total_h / layers * rng.uniform(1.5, 1.9)
            cz = trunk_h + (total_h * (0.12 + 0.82 * t))
            mat = _pool_material("Leaves", palette, rng, params.get("color"))
            if variant == "snow" and i >= layers - 2:
                mat = _material("LP_SnowCap", "#f2f4f6")
            parts.append(_cone(f"{name}_crown{i}",
                               (rng.uniform(-0.06, 0.06) * scale, rng.uniform(-0.06, 0.06) * scale, cz),
                               radius, depth, mat, vertices=rng.choice((7, 8, 9))))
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


@registry.command("game.prop")
def game_prop(server, params):
    """低多边形游戏资产：tree/rock/house/lamp/fence/road/grass/flower。

    通用 location/rotation_z/scale/seed/name；seed 决定配色与形态扰动，
    每栋房子/每棵树换个 seed 就不一样。details=false 可关房子细节件。
    """
    kind = str(params.get("kind") or "").lower()
    loc = helpers.as_vector(params.get("location"))
    scale = float(params.get("scale") or 1.0)
    rot = math.radians(float(params.get("rotation_z") or 0.0))
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed * 7919 + sum(ord(c) for c in kind))
    name = str(params.get("name") or kind.capitalize() or "Prop")
    parts, collection = [], "prop"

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
        parts.append(_cylinder(f"{name}_stem", (0, 0, h / 2), 0.02 * scale, h,
                               _pool_material("Grass", GRASSES, rng), "vegetation", vertices=5))
        petal_mat = _pool_material("Petal", FLOWER_PETALS, rng, params.get("color"))
        for i in range(5):
            ang = math.tau * i / 5 + rng.uniform(-0.1, 0.1)
            parts.append(_ico(f"{name}_petal{i}",
                              (0.09 * scale * math.cos(ang), 0.09 * scale * math.sin(ang), h),
                              0.075 * scale, petal_mat, "vegetation", scale=(1.0, 1.0, 0.45)))
        parts.append(_ico(f"{name}_center", (0, 0, h + 0.03 * scale), 0.05 * scale,
                          _material("LP_FlowerCenter", "#f5c542"), "vegetation", scale=(1.0, 1.0, 0.7)))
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
    else:
        raise protocol.CommandError(
            f"未知 prop kind：{kind}", code="BAD_REQUEST",
            hint="可用：tree / rock / house / lamp / fence / road / grass / flower",
        )

    obj = _join(parts, name, collection) if len(parts) > 1 else _reset_origin(parts[0])
    obj.location, obj.rotation_euler = loc, (0.0, 0.0, rot)
    if len(parts) == 1 and obj.name != name:
        obj.name = name
    helpers.select_only([obj], active=obj)
    return {**helpers.describe_object(obj), "kind": kind, "collection": COLLECTIONS[collection]}


# ------------------------------------------------------------------ 散布


def _vary_copy_colors(copy, rng):
    """linked 副本逐个换色：材质槽切到 OBJECT 链接，叶/岩/草/瓣从色板重抽。"""
    pools = (("Leaves", LEAF_GREENS), ("Rock", ROCKS), ("Grass", GRASSES),
             ("Petal", FLOWER_PETALS), ("Trunk", TRUNKS))
    for slot in copy.material_slots:
        original = slot.material
        if original is None:
            continue
        for prefix, palette in pools:
            if prefix in original.name:
                slot.link = "OBJECT"
                slot.material = _pool_material(prefix, palette, rng)
                break


@registry.command("game.scatter")
def game_scatter(server, params):
    """把源对象随机散布 N 个：位置/朝向/缩放/倾斜/颜色都有变化。

    source/count/center/area_radius|area_size/avoid_radius/seed 同前；
    scale_range 默认 [0.7,1.45]；tilt 随机倾斜弧度上限（默认 0.05）；
    vary_color=true（默认）linked 副本也逐个换色（色板池，材质不爆炸）。
    """
    source = helpers.get_object(params.get("source"))
    count = max(1, min(int(params.get("count") or 50), 3000))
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
}


@registry.command("game.atmosphere")
def game_atmosphere(server, params):
    """一键氛围：太阳（低角度长阴影）+ 天空 + 雾 + 出片色彩管理。

    preset=day/sunset/night/overcast。默认把 view_transform 设为 Standard
    （low-poly 色板在 AgX 下会发灰），standard_color=false 可关。
    """
    preset_name = str(params.get("preset") or "day").lower()
    preset = ATMOSPHERE.get(preset_name)
    if preset is None:
        raise protocol.CommandError(f"未知氛围 preset：{preset_name}", code="BAD_REQUEST",
                                    hint="可用：day / sunset / night / overcast")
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

    fog = params.get("fog", preset["fog"])
    for node in list(world.node_tree.nodes):
        if node.name == "GameFog":
            world.node_tree.nodes.remove(node)
    if fog:
        output = world.node_tree.nodes.get("World Output")
        volume = world.node_tree.nodes.new("ShaderNodeVolumePrincipled")
        volume.name = "GameFog"
        volume.inputs["Color"].default_value = (*fog["color"], 1.0)
        volume.inputs["Density"].default_value = float(fog["density"])
        if output is not None:
            world.node_tree.links.new(volume.outputs[0], output.inputs["Volume"])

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
            "fog": bool(fog),
            "hint": "已设 Standard 色彩管理保饱和 + Eevee 阴影/AO；视口切到材质预览（Z→Material Preview）"
                    "才能看到光影，实色模式永远是平的。雾/天空导出引擎后需重设。"}
