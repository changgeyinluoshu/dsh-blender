"""游戏场景命令：地形、散布、低多边形资产、氛围预设。

目标是「一句话搭一个 low-poly 游戏场景」：地形打底、道路穿村、
房子/树/石头/路灯参数化生成、随机散布植被、黄昏光照一键到位，
最后用 blender_export preset=godot/unity/unreal 导出。
所有随机都带 seed，可复现；对象按集合归类（Terrain/Buildings/Props/
Vegetation/Lighting），方便在引擎里分层管理。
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


def _material(name, hex_color, roughness=0.9):
    """取/建一个纯色低多边形材质（同名复用，避免材质爆炸）。"""
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        h = str(hex_color).lstrip("#")
        rgb = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)) if len(h) == 6 else (0.8, 0.8, 0.8)
        # sRGB → 线性近似
        linear = tuple(c ** 2.2 for c in rgb)
        bsdf.inputs["Base Color"].default_value = (*linear, 1.0)
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _finish(obj, collection_key, name=None):
    if name:
        obj.name = name
    helpers.move_to_collection(obj, helpers.ensure_collection(COLLECTIONS[collection_key]))
    return obj


def _box(name, location, dimensions, hex_color, collection_key="prop", rotation_z=0.0):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.view_layer.objects.active
    obj.dimensions = dimensions
    obj.rotation_euler = (0.0, 0.0, rotation_z)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(_material(f"LP_{name}", hex_color))
    return _finish(obj, collection_key, name)


def _cylinder(name, location, radius, depth, hex_color, collection_key="prop", vertices=8):
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices, radius=radius, depth=depth, location=location)
    obj = bpy.context.view_layer.objects.active
    obj.data.materials.append(_material(f"LP_{name}", hex_color))
    return _finish(obj, collection_key, name)


def _cone(name, location, radius, depth, hex_color, collection_key="vegetation", vertices=8):
    bpy.ops.mesh.primitive_cone_add(vertices=vertices, radius1=radius, radius2=0.0, depth=depth, location=location)
    obj = bpy.context.view_layer.objects.active
    obj.data.materials.append(_material(f"LP_{name}", hex_color))
    return _finish(obj, collection_key, name)


def _join(objects, name, collection_key):
    helpers.select_only(objects, active=objects[0])
    helpers.set_mode("OBJECT")
    bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    return _finish(obj, collection_key, name)


def _ground_height(x, y):
    """在 (x,y) 处向下射线求地面高度；没有地形时返回 0。"""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    hit, location, *_ = bpy.context.scene.ray_cast(depsgraph, Vector((x, y, 200.0)), Vector((0, 0, -1)))
    return location.z if hit else 0.0


# ------------------------------------------------------------------ 地形


@registry.command("game.terrain")
def game_terrain(server, params):
    """低多边形地形：网格平面 + 值噪声位移，中心压平方便放村庄。

    size 边长（米），resolution 网格分辨率，height 起伏幅度，
    flat_radius 中心平坦半径，seed 随机种子，color_by_height 按高度分色
    （沙/草/岩/雪四档材质按面分配）。
    """
    size = float(params.get("size") or 60.0)
    resolution = max(4, min(int(params.get("resolution") or 48), 256))
    height = float(params.get("height") if params.get("height") is not None else 4.0)
    flat_radius = float(params.get("flat_radius") if params.get("flat_radius") is not None else size * 0.22)
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed)

    # 值噪声：粗网格随机值 + 双线性插值，多倍频叠加
    octaves = []
    for freq, amp in ((4, 1.0), (8, 0.5), (16, 0.25)):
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

    verts, faces = [], []
    for j in range(resolution + 1):
        for i in range(resolution + 1):
            u, v = i / resolution, j / resolution
            x, y = (u - 0.5) * size, (v - 0.5) * size
            dist = math.hypot(x, y)
            falloff = 0.0 if dist <= flat_radius else min(1.0, (dist - flat_radius) / max(1.0, size * 0.18))
            falloff = falloff * falloff * (3 - 2 * falloff)
            z = (noise(u, v) - 0.35) * height * falloff
            verts.append((x, y, z))
    for j in range(resolution):
        for i in range(resolution):
            a = j * (resolution + 1) + i
            faces.append((a, a + 1, a + resolution + 2, a + resolution + 1))

    mesh = bpy.data.meshes.new("Terrain")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(str(params.get("name") or "Terrain"), mesh)
    bpy.context.scene.collection.objects.link(obj)

    if params.get("color_by_height", True):
        palette = [("LP_Sand", "#d9c27a"), ("LP_Grass", "#6fae4e"),
                   ("LP_Rock", "#8a8378"), ("LP_Snow", "#f2f4f6")]
        for mat_name, hex_color in palette:
            mesh.materials.append(_material(mat_name, hex_color))
        z_values = [v[2] for v in verts]
        z_min, z_max = min(z_values), max(z_values)
        span = max(0.001, z_max - z_min)
        for poly in mesh.polygons:
            z = sum(verts[i][2] for i in poly.vertices) / len(poly.vertices)
            t = (z - z_min) / span
            poly.material_index = 0 if t < 0.18 else 1 if t < 0.62 else 2 if t < 0.85 else 3
            poly.use_smooth = False
    else:
        mesh.materials.append(_material("LP_Grass", str(params.get("color") or "#6fae4e")))
        for poly in mesh.polygons:
            poly.use_smooth = False

    _finish(obj, "terrain")
    helpers.select_only([obj], active=obj)
    return {
        **helpers.describe_object(obj),
        "size": size, "resolution": resolution, "height": height, "seed": seed,
        "hint": "地形中心已压平，可直接放房子/道路；散布时用 blender_scatter 并设 avoid_radius 避开村庄中心。",
    }


# ------------------------------------------------------------------ 参数化资产


@registry.command("game.prop")
def game_prop(server, params):
    """低多边形游戏资产生成器：tree/rock/house/lamp/fence/road。

    通用参数 location/rotation_z/scale/seed/name；各 kind 有自己的尺寸参数，
    见 lib/tools/game.js 的描述。部件 join 成单个对象（材质保留多槽位），
    方便导出到引擎当一个 prefab。
    """
    kind = str(params.get("kind") or "").lower()
    loc = helpers.as_vector(params.get("location"))
    scale = float(params.get("scale") or 1.0)
    rot = math.radians(float(params.get("rotation_z") or 0.0))
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed)
    name = str(params.get("name") or kind.capitalize() or "Prop")
    x, y, z = loc
    parts = []

    if kind == "tree":
        trunk_h = float(params.get("trunk_height") or 1.2) * scale
        crown_r = float(params.get("crown_radius") or 1.1) * scale
        style = str(params.get("style") or "pine").lower()
        parts.append(_cylinder(f"{name}_trunk", (x, y, z + trunk_h / 2), 0.14 * scale, trunk_h,
                               str(params.get("trunk_color") or "#7a5230"), "vegetation", vertices=6))
        green = str(params.get("color") or "#3e7d3a")
        if style == "round":
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=crown_r,
                                                  location=(x, y, z + trunk_h + crown_r * 0.8))
            crown = bpy.context.view_layer.objects.active
            crown.data.materials.append(_material("LP_Leaves", green))
            parts.append(_finish(crown, "vegetation", f"{name}_crown"))
        else:  # pine：三层锥
            for i, (r, h, cz) in enumerate(((1.0, 1.6, 0.7), (0.75, 1.3, 1.5), (0.5, 1.0, 2.2))):
                parts.append(_cone(f"{name}_crown{i}", (x, y, z + trunk_h + cz * scale),
                                   crown_r * r, h * scale, green))
        collection = "vegetation"
    elif kind == "rock":
        radius = float(params.get("radius") or 0.8) * scale
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=radius, location=(x, y, z + radius * 0.55))
        rock = bpy.context.view_layer.objects.active
        for vert in rock.data.vertices:
            vert.co *= rng.uniform(0.75, 1.25)
        rock.scale = (1.0, rng.uniform(0.8, 1.1), rng.uniform(0.6, 0.9))
        rock.rotation_euler = (0.0, 0.0, rot + rng.uniform(0, math.tau))
        rock.data.materials.append(_material("LP_Rock", str(params.get("color") or "#8a8378")))
        parts.append(_finish(rock, "prop", name))
        collection = "prop"
    elif kind == "house":
        w = float(params.get("width") or 5.0) * scale
        d = float(params.get("depth") or 4.0) * scale
        wall_h = float(params.get("wall_height") or 2.8) * scale
        roof_h = float(params.get("roof_height") or 1.8) * scale
        wall = str(params.get("wall_color") or "#e8dcc4")
        roof = str(params.get("roof_color") or "#b5523c")
        parts.append(_box(f"{name}_walls", (x, y, z + wall_h / 2), (w, d, wall_h), wall, "building", rot))
        # 屋顶：三棱柱（手工网格，屋脊沿 X）
        hw, hd = w / 2 + 0.35 * scale, d / 2 + 0.35 * scale
        verts = [(-hw, -hd, 0), (hw, -hd, 0), (hw, hd, 0), (-hw, hd, 0),
                 (-hw, 0, roof_h), (hw, 0, roof_h)]
        faces = [(0, 1, 5, 4), (3, 2, 5, 4), (0, 4, 3), (1, 2, 5), (0, 3, 2, 1)]
        mesh = bpy.data.meshes.new(f"{name}_roof")
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        roof_obj = bpy.data.objects.new(f"{name}_roof", mesh)
        bpy.context.scene.collection.objects.link(roof_obj)
        roof_obj.location = (x, y, z + wall_h)
        roof_obj.rotation_euler = (0.0, 0.0, rot)
        mesh.materials.append(_material("LP_Roof", roof))
        parts.append(_finish(roof_obj, "building"))
        # 门 + 两扇窗（贴在正面墙外 2cm，避免布尔）
        cos_r, sin_r = math.cos(rot), math.sin(rot)

        def front(dx, dz, dims, color, label):
            px, py = x + dx * cos_r + (d / 2 + 0.02) * sin_r, y + dx * sin_r - (d / 2 + 0.02) * cos_r
            # 正面朝 -Y 旋转 rot 后的位置
            px = x + dx * cos_r - (-(d / 2 + 0.02)) * sin_r
            py = y + dx * sin_r + (-(d / 2 + 0.02)) * cos_r
            return _box(f"{name}_{label}", (px, py, z + dz), dims, color, "building", rot)

        parts.append(front(0.0, 1.0 * scale, (0.95 * scale, 0.06, 2.0 * scale),
                           str(params.get("door_color") or "#6b4a2f"), "door"))
        for side in (-1, 1):
            parts.append(front(side * w * 0.3, 1.7 * scale, (0.9 * scale, 0.06, 0.9 * scale),
                               str(params.get("window_color") or "#9fd4e8"), f"window{side}"))
        collection = "building"
    elif kind == "lamp":
        h = float(params.get("height") or 3.2) * scale
        parts.append(_cylinder(f"{name}_pole", (x, y, z + h / 2), 0.06 * scale, h, "#3a3f44", "prop", vertices=6))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.22 * scale, location=(x, y, z + h + 0.15 * scale))
        bulb = bpy.context.view_layer.objects.active
        mat = _material("LP_LampGlow", "#ffd98a")
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is not None:
            for key in ("Emission Color", "Emission"):
                if key in bsdf.inputs:
                    bsdf.inputs[key].default_value = (1.0, 0.75, 0.35, 1.0)
                    break
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = 2.0
        bulb.data.materials.append(mat)
        parts.append(_finish(bulb, "prop", f"{name}_bulb"))
        if params.get("light", True):
            light_data = bpy.data.lights.new(f"{name}_light", type="POINT")
            light_data.energy = float(params.get("light_energy") or 30.0)
            light_data.color = (1.0, 0.8, 0.55)
            light_obj = bpy.data.objects.new(f"{name}_light", light_data)
            bpy.context.scene.collection.objects.link(light_obj)
            light_obj.location = (x, y, z + h + 0.15 * scale)
            _finish(light_obj, "lighting")
        collection = "prop"
    elif kind == "fence":
        length = float(params.get("length") or 6.0) * scale
        posts = max(2, int(params.get("posts") or round(length / 1.5) + 1))
        color = str(params.get("color") or "#8a6a45")
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        for i in range(posts):
            t = -length / 2 + length * i / (posts - 1)
            parts.append(_box(f"{name}_post{i}", (x + t * cos_r, y + t * sin_r, z + 0.55 * scale),
                              (0.12 * scale, 0.12 * scale, 1.1 * scale), color, "prop", rot))
        for rail_z in (0.45, 0.9):
            parts.append(_box(f"{name}_rail{rail_z}", (x, y, z + rail_z * scale),
                              (length, 0.06 * scale, 0.14 * scale), color, "prop", rot))
        collection = "prop"
    elif kind == "road":
        points = params.get("points") or [[-15, 0, 0.02], [15, 0, 0.02]]
        width = float(params.get("width") or 3.0)
        pts = [Vector((float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.02)) for p in points]
        if len(pts) < 2:
            raise protocol.CommandError("road 需要至少 2 个 points。", code="BAD_REQUEST")
        verts, faces = [], []
        for i, point in enumerate(pts):
            if i == 0:
                direction = (pts[1] - pts[0]).normalized()
            elif i == len(pts) - 1:
                direction = (pts[-1] - pts[-2]).normalized()
            else:
                direction = (pts[i + 1] - pts[i - 1]).normalized()
            side = Vector((-direction.y, direction.x, 0)).normalized() * (width / 2)
            verts.append(tuple(point + side))
            verts.append(tuple(point - side))
            if i > 0:
                a = (i - 1) * 2
                faces.append((a, a + 1, a + 3, a + 2))
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        road = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(road)
        mesh.materials.append(_material("LP_Road", str(params.get("color") or "#9b8f7a")))
        parts.append(_finish(road, "terrain"))
        collection = "terrain"
    else:
        raise protocol.CommandError(
            f"未知 prop kind：{kind}", code="BAD_REQUEST",
            hint="可用：tree / rock / house / lamp / fence / road",
        )

    obj = _join(parts, name, collection) if len(parts) > 1 else parts[0]
    if len(parts) == 1 and obj.name != name:
        obj.name = name
    helpers.select_only([obj], active=obj)
    return {**helpers.describe_object(obj), "kind": kind, "collection": COLLECTIONS[collection]}


# ------------------------------------------------------------------ 散布


@registry.command("game.scatter")
def game_scatter(server, params):
    """把源对象在圆/矩形区域内随机散布 N 个（linked 复制，共享网格省内存）。

    source 源对象名；count 数量；area_radius 圆形半径或 area_size=[w,d]；
    center 中心；avoid_radius 避开中心半径（村庄/道路）；seed 可复现；
    scale_range/rotation 随机范围；align_ground=true 时射线贴地（需先有地形）。
    linked=true（默认）共享网格：改源对象全部跟着变，导出时引擎侧是实例；
    要逐个改形状设 linked=false（单用户复制，更占内存）。
    """
    source = helpers.get_object(params.get("source"))
    count = max(1, min(int(params.get("count") or 50), 2000))
    center = helpers.as_vector(params.get("center"))
    avoid = float(params.get("avoid_radius") or 0.0)
    seed = int(params.get("seed") or 1)
    rng = random.Random(seed)
    linked = params.get("linked", True) is not False
    align_ground = params.get("align_ground", True) is not False
    scale_range = params.get("scale_range") or [0.8, 1.3]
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
        copy.scale = (source.scale.x * s, source.scale.y * s, source.scale.z * s)
        copy.rotation_euler = (source.rotation_euler.x, source.rotation_euler.y,
                               source.rotation_euler.z + rng.uniform(0, math.tau))
        collection.objects.link(copy)
        created.append(copy.name)
    bpy.context.view_layer.update()
    return {
        "source": source.name, "created": len(created), "seed": seed,
        "linked": linked, "collection": collection_name,
        "names": created[:20],
        "hint": "linked 散布共享网格（省内存、引擎实例化）；导出 GLB 时会展开为独立节点，数量大时注意文件体积。",
    }


# ------------------------------------------------------------------ 氛围


ATMOSPHERE = {
    "day": {"sun_energy": 4.5, "sun_color": (1.0, 0.96, 0.9), "sun_elevation": 55,
            "world": (0.45, 0.65, 0.95), "world_strength": 0.6, "fog": None},
    "sunset": {"sun_energy": 3.2, "sun_color": (1.0, 0.55, 0.3), "sun_elevation": 12,
               "world": (0.95, 0.55, 0.4), "world_strength": 0.45,
               "fog": {"color": (0.95, 0.6, 0.45), "density": 0.004}},
    "night": {"sun_energy": 0.35, "sun_color": (0.6, 0.7, 1.0), "sun_elevation": 40,
              "world": (0.05, 0.08, 0.18), "world_strength": 0.35,
              "fog": {"color": (0.08, 0.1, 0.2), "density": 0.006}},
    "overcast": {"sun_energy": 1.6, "sun_color": (0.9, 0.92, 0.95), "sun_elevation": 65,
                 "world": (0.7, 0.74, 0.8), "world_strength": 0.8,
                 "fog": {"color": (0.75, 0.78, 0.82), "density": 0.003}},
}


@registry.command("game.atmosphere")
def game_atmosphere(server, params):
    """一键氛围：太阳光（角度/颜色/强度）+ 世界背景色 + 体积雾。preset=day/sunset/night/overcast。"""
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
    # 清掉旧雾节点再按需添加（体积散射）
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

    return {"preset": preset_name, "sun": "GameSun", "sun_energy": sun.data.energy,
            "fog": bool(fog),
            "hint": "雾是体积渲染，Eevee 下需开启体积；导出到引擎时雾/天空要在引擎里重设，这里只影响 Blender 预览。"}
