"""成品工序命令：网格体检（QA）、减面、UV 展开、装配对齐/枢轴。

对应「粗模 → 可导出成品」的后半程：拼装完先体检，再减面到预算、
展开 UV，最后导出回导验证（回导在 dsh_ops_io 的 export.file 里）。
"""

import math

import bmesh  # type: ignore[import-not-found]
import bpy  # type: ignore[import-not-found]
import mathutils  # type: ignore[import-not-found]

import dsh_helpers as helpers
import dsh_protocol as protocol
import dsh_registry as registry


# ------------------------------------------------------------------ 通用


def _targets(params):
    """names/name → 选择 → 全部网格对象（QA 场景默认查全部网格）。"""
    names = helpers.as_name_list(params)
    if names:
        return [helpers.require_mesh(helpers.get_object(name)) for name in names]
    selected = [obj for obj in helpers.selected_objects() if obj.type == "MESH"]
    if selected:
        return selected
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise protocol.CommandError("场景里没有网格对象。", code="NO_MESH")
    return meshes


def _triangles(mesh):
    return sum(max(0, len(poly.vertices) - 2) for poly in mesh.polygons)


def _world_bbox(obj):
    corners = [obj.matrix_world @ mathutils.Vector(corner) for corner in obj.bound_box]
    mins = [min(corner[i] for corner in corners) for i in range(3)]
    maxs = [max(corner[i] for corner in corners) for i in range(3)]
    return mins, maxs


def _evaluated_mesh(obj):
    """带修改器的评估网格（临时数据，调用方负责 to_mesh_clear）。"""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    return evaluated, evaluated.to_mesh()


# ------------------------------------------------------------------ QA 体检


def _qa_one(obj, evaluated):
    if evaluated:
        eval_obj, mesh = _evaluated_mesh(obj)
    else:
        eval_obj, mesh = obj, obj.data
    try:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        try:
            boundary = sum(1 for edge in bm.edges if len(edge.link_faces) == 1)
            wire = sum(1 for edge in bm.edges if len(edge.link_faces) == 0)
            over = sum(1 for edge in bm.edges if len(edge.link_faces) > 2)
            loose_verts = sum(1 for vert in bm.verts if not vert.link_edges)
            zero_area = sum(1 for face in bm.faces if face.calc_area() < 1e-10)
            # 法线一致性：内部边两侧面的环绕方向应相反，同向即翻转
            inconsistent = 0
            for edge in bm.edges:
                if len(edge.link_faces) != 2:
                    continue
                directions = []
                for face in edge.link_faces:
                    for loop in face.loops:
                        if loop.edge == edge:
                            directions.append(loop.vert == edge.verts[0])
                            break
                if len(directions) == 2 and directions[0] == directions[1]:
                    inconsistent += 1
        finally:
            bm.free()
        mins, maxs = _world_bbox(obj)
        ngons = sum(1 for poly in mesh.polygons if len(poly.vertices) > 4)
        quads = sum(1 for poly in mesh.polygons if len(poly.vertices) == 4)
        tris = _triangles(mesh)
        uv_layers = [layer.name for layer in mesh.uv_layers]
        issues = []
        if over:
            issues.append(f"{over} 条边被 3 个以上面共用（非流形），布尔/导出易出错：检查内部面并删除")
        if inconsistent:
            issues.append(f"{inconsistent} 条边两侧法线方向不一致：blender_mesh_edit action=flip_normals 或重算法线")
        if zero_area:
            issues.append(f"{zero_area} 个零面积面：merge_by_distance 后删除退化面")
        if loose_verts:
            issues.append(f"{loose_verts} 个松散顶点：删除或合并")
        if wire:
            issues.append(f"{wire} 条无面边（线框残留）：导出前删除")
        if boundary:
            issues.append(f"{boundary} 条边界边（开放曲面）：若应为封闭实体需补面/加厚 solidify")
        if ngons:
            issues.append(f"{ngons} 个 n-gon 面：游戏导出建议三角化或切成四边面")
        if not uv_layers:
            issues.append("没有 UV 层：贴图/烘焙前先 blender_uv_unwrap")
        if not obj.material_slots or all(not slot.material for slot in obj.material_slots):
            issues.append("没有材质：导出到引擎会是默认灰")
        scale = obj.scale
        if max(scale) - min(scale) > 1e-6 or any(abs(s - 1.0) > 1e-6 for s in scale):
            issues.append(f"缩放未应用 {list(scale)}：导出前 apply_transform，避免引擎里比例/法线异常")
        return {
            "name": obj.name,
            "vertices": len(mesh.vertices),
            "edges": len(mesh.edges),
            "polygons": len(mesh.polygons),
            "triangles": tris,
            "quads": quads,
            "ngons": ngons,
            "non_manifold_edges": over + wire,
            "boundary_edges": boundary,
            "wire_edges": wire,
            "loose_vertices": loose_verts,
            "zero_area_faces": zero_area,
            "inconsistent_normal_edges": inconsistent,
            "dimensions": [round(maxs[i] - mins[i], 5) for i in range(3)],
            "bbox_min": [round(v, 5) for v in mins],
            "bbox_max": [round(v, 5) for v in maxs],
            "materials": [slot.material.name for slot in obj.material_slots if slot.material],
            "uv_layers": uv_layers,
            "modifiers": [mod.name for mod in obj.modifiers],
            "issues": issues,
            "ok": not issues,
        }
    finally:
        if evaluated:
            eval_obj.to_mesh_clear()


@registry.command("mesh.qa")
def mesh_qa(server, params):
    """网格体检：面数/非流形/松散/零面积/法线/UV/材质/包围盒 + 问题清单。"""
    evaluated = params.get("evaluated", True) is not False
    budget = params.get("triangle_budget")
    reports = [_qa_one(obj, evaluated) for obj in _targets(params)]
    total_tris = sum(report["triangles"] for report in reports)
    result = {
        "objects": reports,
        "object_count": len(reports),
        "total_triangles": total_tris,
        "total_vertices": sum(report["vertices"] for report in reports),
        "problem_objects": [r["name"] for r in reports if not r["ok"]],
        "evaluated": evaluated,
    }
    if budget:
        budget = int(budget)
        result["triangle_budget"] = budget
        result["over_budget"] = total_tris > budget
        result["hint"] = (
            f"总三角面 {total_tris} 超出预算 {budget}，用 blender_decimate 减面到预算内。"
            if total_tris > budget
            else f"总三角面 {total_tris} 在预算 {budget} 内。"
        )
    else:
        result["hint"] = "有问题的对象见 problem_objects；减面用 blender_decimate，UV 用 blender_uv_unwrap，导出带 verify_roundtrip=true 回导验证。"
    return result


# ------------------------------------------------------------------ 减面


def _decimated_tris(obj, ratio, triangulate):
    """在评估副本上试减面比例，不动原网格，返回三角面数。"""
    modifier = obj.modifiers.new(name="__dsh_decimate_probe", type="DECIMATE")
    try:
        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = ratio
        if hasattr(modifier, "use_collapse_triangulate"):
            modifier.use_collapse_triangulate = triangulate
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            return _triangles(mesh)
        finally:
            evaluated.to_mesh_clear()
    finally:
        obj.modifiers.remove(modifier)


@registry.command("mesh.decimate")
def mesh_decimate(server, params):
    """按目标三角面数或比例减面（Collapse），报告减面前后与降幅。"""
    obj = helpers.require_mesh(helpers.get_object(params.get("name")))
    if len(obj.data.polygons) == 0:
        raise protocol.CommandError(f"对象 {obj.name} 没有面，无法减面。", code="EMPTY_MESH")
    triangulate = params.get("triangulate", True) is not False
    apply_it = params.get("apply", True) is not False
    mode = str(params.get("mode") or "collapse").lower()
    before = _triangles(obj.data)
    target = params.get("target_triangles")
    ratio = params.get("ratio")
    if target:
        target = int(target)
        if target >= before:
            return {"name": obj.name, "before_triangles": before, "after_triangles": before,
                    "target_triangles": target, "ratio": 1.0, "applied": False,
                    "hint": "当前面数已在目标内，未减面。"}
        # 二分搜索比例（评估副本试算，原网格只动最后一次）
        low, high, best = 0.001, 1.0, max(0.001, target / before)
        for _ in range(10):
            mid = (low + high) / 2
            tris = _decimated_tris(obj, mid, triangulate)
            if tris > target:
                high = mid
            else:
                low = mid
                best = mid
        ratio = best
    elif ratio is None:
        raise protocol.CommandError("减面需要 target_triangles 或 ratio。", code="BAD_REQUEST",
                                    hint="例如 target_triangles=2500 或 ratio=0.25（保留 25%）。")
    ratio = min(1.0, max(0.001, float(ratio)))
    modifier = obj.modifiers.new(name=params.get("modifier_name") or "Decimate", type="DECIMATE")
    if mode == "planar":
        # 硬表面/布尔结果：按角度溶解共面边，保护锐边与材质/UV 边界；面数由角度决定
        modifier.decimate_type = "DISSOLVE"
        if hasattr(modifier, "angle_limit"):
            modifier.angle_limit = math.radians(float(params.get("angle_limit") or 5))
        if hasattr(modifier, "use_dissolve_boundaries"):
            modifier.use_dissolve_boundaries = bool(params.get("dissolve_boundaries"))
    elif mode == "collapse":
        modifier.decimate_type = "COLLAPSE"
        modifier.ratio = ratio
    else:
        raise protocol.CommandError(f"不支持的减面模式：{mode}", code="BAD_MODE",
                                    hint="collapse=有机/通用按目标面数；planar=硬表面按角度溶解共面边")
    if hasattr(modifier, "use_collapse_triangulate"):
        modifier.use_collapse_triangulate = triangulate
    if mode == "collapse" and hasattr(modifier, "use_dissolve_boundaries"):
        # 默认不溶解边界，保护 UV/材质边界轮廓
        modifier.use_dissolve_boundaries = bool(params.get("dissolve_boundaries"))
    if params.get("symmetry") and hasattr(modifier, "use_symmetry"):
        modifier.use_symmetry = True
        if hasattr(modifier, "symmetry_axis"):
            modifier.symmetry_axis = str(params.get("symmetry_axis") or "X").upper()
    if apply_it:
        helpers.apply_modifier(obj, modifier)
        after = _triangles(obj.data)
    else:
        after = _decimated_tris(obj, ratio, triangulate) if target is None else _triangles(obj.data)
        # 未应用时用评估结果估算
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            after = _triangles(mesh)
        finally:
            evaluated.to_mesh_clear()
    return {
        "name": obj.name,
        "before_triangles": before,
        "after_triangles": after,
        "target_triangles": int(target) if target else None,
        "mode": mode,
        "ratio": round(ratio, 5),
        "reduction_percent": round(100.0 * (1 - after / before), 1) if before else 0,
        "applied": apply_it,
        "hint": "减面后建议 blender_mesh_qa 复查非流形与轮廓，UV 可能需要重新展开（blender_uv_unwrap）。",
    }


# ------------------------------------------------------------------ UV 展开


def _uv_stats(mesh):
    layer = mesh.uv_layers.active
    if layer is None:
        return {"uv_coverage": 0.0, "uv_islands": 0}
    area = 0.0
    parent = list(range(len(mesh.polygons)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    coord_owner = {}
    for poly in mesh.polygons:
        uvs = [layer.data[loop_index].uv for loop_index in poly.loop_indices]
        for i in range(1, len(uvs) - 1):
            a, b, c = uvs[0], uvs[i], uvs[i + 1]
            area += abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) / 2
        for uv in uvs:
            key = (round(uv.x, 5), round(uv.y, 5))
            if key in coord_owner:
                ra, rb = find(poly.index), find(coord_owner[key])
                if ra != rb:
                    parent[ra] = rb
            else:
                coord_owner[key] = poly.index
    islands = len({find(i) for i in range(len(mesh.polygons))}) if mesh.polygons else 0
    return {"uv_coverage": round(area, 4), "uv_islands": islands}


@registry.command("mesh.uv_unwrap")
def mesh_uv_unwrap(server, params):
    """UV 展开：smart（智能投影）/ cube / cylinder / sphere，报告覆盖率与岛数。"""
    obj = helpers.require_mesh(helpers.get_object(params.get("name")))
    method = str(params.get("method") or "smart").lower()
    margin = float(params.get("island_margin") or 0.003)
    if not obj.data.uv_layers:
        obj.data.uv_layers.new(name="UVMap")
    helpers.select_only([obj], active=obj)
    helpers.set_mode("EDIT")
    try:
        bpy.ops.mesh.select_all(action="SELECT")
        if method == "smart":
            angle = math.radians(float(params.get("angle_limit") or 66))
            candidates = [
                {"angle_limit": angle, "island_margin": margin, "area_weight": 0.0,
                 "correct_aspect": True, "scale_to_bounds": True},
                {"angle_limit": angle, "island_margin": margin},
                {"island_margin": margin},
                {},
            ]
            errors = []
            for kwargs in candidates:
                try:
                    bpy.ops.uv.smart_project(**kwargs)
                    break
                except TypeError as exc:
                    errors.append(str(exc))
            else:
                raise protocol.CommandError(f"Smart UV 展开失败：{errors[-1] if errors else ''}", code="UV_FAILED")
        elif method == "cube":
            bpy.ops.uv.cube_project(cube_size=float(params.get("cube_size") or 1.0))
        elif method == "cylinder":
            try:
                bpy.ops.uv.cylinder_project(direction="VIEW_ON_EQUATOR", radius=1.0, correct_aspect=True)
            except TypeError:
                bpy.ops.uv.cylinder_project()
        elif method == "sphere":
            try:
                bpy.ops.uv.sphere_project(direction="VIEW_ON_EQUATOR", correct_aspect=True)
            except TypeError:
                bpy.ops.uv.sphere_project()
        else:
            raise protocol.CommandError(f"不支持的 UV 方法：{method}", code="BAD_METHOD",
                                        hint="可用：smart / cube / cylinder / sphere")
    finally:
        helpers.set_mode("OBJECT")
    stats = _uv_stats(obj.data)
    hint = "覆盖率 0.5–0.85 较健康；太低说明岛太碎（加大 angle_limit），拉伸明显可换 cube/cylinder 投影或先标记缝合边。"
    return {"name": obj.name, "method": method, "uv_layers": [l.name for l in obj.data.uv_layers],
            **stats, "hint": hint}


# ------------------------------------------------------------------ 装配


@registry.command("object.assemble")
def object_assemble(server, params):
    """装配辅助：对齐到目标包围盒、贴地、设枢轴到底部中心/几何中心等。"""
    action = str(params.get("action") or "align").lower()
    obj = helpers.get_object(params.get("name"))
    if action == "pivot":
        helpers.require_mesh(obj)
        mode = str(params.get("mode") or "bottom_center").lower()
        mins, maxs = _world_bbox(obj)
        center = [(mins[i] + maxs[i]) / 2 for i in range(3)]
        desired = {
            "bottom_center": [center[0], center[1], mins[2]],
            "center": center,
            "top_center": [center[0], center[1], maxs[2]],
            "bottom_min": [mins[0], mins[1], mins[2]],
        }.get(mode)
        if desired is None:
            raise protocol.CommandError(f"不支持的枢轴模式：{mode}", code="BAD_MODE",
                                        hint="可用：bottom_center / center / top_center / bottom_min")
        origin = obj.matrix_world.translation
        delta_world = mathutils.Vector(desired) - origin
        local_delta = obj.matrix_world.to_3x3().inverted() @ delta_world
        obj.data.transform(mathutils.Matrix.Translation(-local_delta))
        obj.location = obj.location + delta_world
        bpy.context.view_layer.update()
        return {"name": obj.name, "action": action, "mode": mode,
                "origin": [round(v, 5) for v in obj.matrix_world.translation],
                "hint": "枢轴已移动、几何体世界位置不变；游戏道具推荐 bottom_center（底部中心）。"}
    if action in {"align", "snap_to_ground", "snap"}:
        mins, maxs = _world_bbox(obj)
        center = [(mins[i] + maxs[i]) / 2 for i in range(3)]
        if action in {"snap_to_ground", "snap"} and not params.get("target"):
            floor_z = float(params.get("floor_z") or 0.0)
            obj.location.z += floor_z - mins[2]
            bpy.context.view_layer.update()
            return {"name": obj.name, "action": "snap_to_ground", "floor_z": floor_z,
                    "location": [round(v, 5) for v in obj.location]}
        target = helpers.get_object(params.get("target"))
        t_mins, t_maxs = _world_bbox(target)
        t_center = [(t_mins[i] + t_maxs[i]) / 2 for i in range(3)]
        axes = str(params.get("axes") or "xyz").lower()
        mode = str(params.get("mode") or "center").lower()  # center/min/max/top/on_top
        align_by = str(params.get("align_by") or "bbox").lower()
        if align_by not in {"bbox", "origin"}:
            raise protocol.CommandError(f"不支持的 align_by：{align_by}", code="BAD_MODE",
                                        hint="可用：bbox（包围盒，默认）/ origin（对象轴心，旋转件用）")
        offset = helpers.as_vector(params.get("offset"))
        # align_by=origin：以对象轴心为对齐参考点。桨叶/轮子等旋转件的
        # 包围盒中心≠旋转轴心（实测三叶桨差约 0.035m），按 bbox 对齐会偏心。
        origin = [float(v) for v in obj.matrix_world.translation]
        src_min = origin if align_by == "origin" else mins
        src_max = origin if align_by == "origin" else maxs
        src_center = origin if align_by == "origin" else center
        moved = [0.0, 0.0, 0.0]
        for i, axis in enumerate("xyz"):
            # offset 独立于 axes 生效：axes 只决定对齐哪些轴，offset 三轴都加。
            # （v0.6.0 bug：axes=yz 时 offset 的 x 被连带跳过。）
            delta = 0.0
            if axis in axes or (mode == "on_top" and axis == "z"):
                if mode == "min":
                    delta = t_mins[i] - src_min[i]
                elif mode == "max":
                    delta = t_maxs[i] - src_max[i]
                elif mode == "on_top" and axis == "z":
                    delta = t_maxs[2] - src_min[2]
                else:
                    delta = t_center[i] - src_center[i]
            moved[i] = delta + offset[i]
        obj.location = [obj.location[i] + moved[i] for i in range(3)]
        bpy.context.view_layer.update()
        return {"name": obj.name, "action": "align", "target": target.name, "mode": mode,
                "axes": axes, "align_by": align_by,
                "offset": [round(v, 5) for v in offset],
                "moved": [round(v, 5) for v in moved],
                "location": [round(v, 5) for v in obj.location],
                "hint": ("按对象轴心对齐（旋转件不偏心）；offset 三轴独立生效。"
                         if align_by == "origin" else
                         "按世界包围盒对齐；桨叶/轮子等旋转件请用 align_by=origin 免偏心；"
                         "offset 三轴独立生效，不受 axes 限制。")}
    raise protocol.CommandError(f"不支持的 assemble action：{action}", code="BAD_ACTION",
                                hint="可用：align / snap_to_ground / pivot")
