"""精细建模命令：曲线管线、车削旋转体、文字、径向/镜像/路径阵列、批量执行。

这些命令补的是「一句话建精细模型」的缺口：基本体只能拼盒子，
花瓶/杯子要车削，把手/管线要曲线，栏杆/花瓣要径向阵列，
复杂模型则用 batch 一次传完一串步骤、少来回。
"""

import math

import bpy  # type: ignore[import-not-found]
from mathutils import Matrix, Vector  # type: ignore[import-not-found]

import dsh_helpers as helpers
import dsh_protocol as protocol
import dsh_registry as registry

AXES = {"X": Vector((1.0, 0.0, 0.0)), "Y": Vector((0.0, 1.0, 0.0)), "Z": Vector((0.0, 0.0, 1.0))}


def _points(value, minimum=2, label="points"):
    """把 [[x,y,z],...] 规范化成 Vector 列表；二维点自动补 z=0。"""
    if not isinstance(value, (list, tuple)) or len(value) < minimum:
        raise protocol.CommandError(
            f"{label} 需要至少 {minimum} 个点，如 [[0,0,0],[1,0,0.5]]。", code="BAD_REQUEST"
        )
    points = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise protocol.CommandError(f"{label} 里有点格式不对：{item}", code="BAD_REQUEST")
        coords = [float(item[0]), float(item[1]), float(item[2]) if len(item) > 2 else 0.0]
        points.append(Vector(coords))
    return points


def _finish(obj, params):
    """命名 / 集合 / 选中，并返回对象摘要。"""
    if params.get("name"):
        obj.name = str(params["name"])
        if obj.data is not None:
            obj.data.name = str(params["name"])
    if params.get("collection"):
        helpers.move_to_collection(obj, helpers.ensure_collection(str(params["collection"])))
    bpy.context.view_layer.update()
    helpers.select_only([obj], active=obj)
    return helpers.describe_object(obj)


def _convert_to_mesh(obj):
    helpers.select_only([obj], active=obj)
    helpers.set_mode("OBJECT")
    try:
        bpy.ops.object.convert(target="MESH")
    except RuntimeError as exc:
        raise protocol.CommandError(f"转网格失败：{exc}", code="CONVERT_FAILED") from exc
    return bpy.context.view_layer.objects.active


# ------------------------------------------------------------------ 曲线


@registry.command("model.curve")
def model_curve(server, params):
    """贝塞尔曲线 + bevel 截面：管线、把手、绳索、花茎。

    points 为控制点（世界坐标）；radius>0 时生成有粗细的管子，
    closed=true 首尾相连（花环、边框）；convert_to_mesh=true 转成网格。
    """
    points = _points(params.get("points"))
    curve = bpy.data.curves.new(str(params.get("name") or "Curve"), type="CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = max(1, int(params.get("resolution") or 12))
    spline = curve.splines.new("BEZIER")
    spline.bezier_points.add(len(points) - 1)
    handle = str(params.get("handle_type") or "AUTO").upper()
    if handle not in {"AUTO", "VECTOR", "FREE", "ALIGNED"}:
        raise protocol.CommandError(f"不支持的 handle_type：{handle}", code="BAD_REQUEST")
    for bezier, point in zip(spline.bezier_points, points):
        bezier.co = point
        bezier.handle_left_type = handle
        bezier.handle_right_type = handle
    spline.use_cyclic_u = bool(params.get("closed"))

    radius = params.get("radius", params.get("bevel_depth"))
    if radius is not None:
        curve.bevel_depth = max(0.0, float(radius))
    curve.bevel_resolution = max(0, int(params.get("bevel_resolution") or 4))
    if params.get("extrude") is not None:
        curve.extrude = float(params["extrude"])
    if params.get("fill_caps") is not None:
        curve.use_fill_caps = bool(params["fill_caps"])
    elif curve.bevel_depth > 0:
        curve.use_fill_caps = True
    if params.get("bevel_object"):
        bevel_obj = helpers.get_object(str(params["bevel_object"]))
        if bevel_obj.type != "CURVE":
            raise protocol.CommandError("bevel_object 必须是曲线对象（截面形状）。", code="BAD_REQUEST")
        curve.bevel_mode = "OBJECT"
        curve.bevel_object = bevel_obj
    if params.get("taper_object"):
        taper_obj = helpers.get_object(str(params["taper_object"]))
        if taper_obj.type != "CURVE":
            raise protocol.CommandError("taper_object 必须是曲线对象。", code="BAD_REQUEST")
        curve.taper_object = taper_obj

    obj = bpy.data.objects.new(curve.name, curve)
    bpy.context.scene.collection.objects.link(obj)
    if params.get("location") is not None:
        obj.location = helpers.as_vector(params["location"])
    if params.get("convert_to_mesh"):
        obj = _convert_to_mesh(obj)
    result = _finish(obj, params)
    return {"created": result, "points": len(points), "closed": bool(params.get("closed")),
            "hint": "改粗细用 blender_run_python 调 data.bevel_depth，或重新建一条 radius 不同的曲线。"}


# ------------------------------------------------------------------ 车削


@registry.command("model.lathe")
def model_lathe(server, params):
    """车削（旋转放样）：profile 是 [[半径, 高度], ...]，绕 Z 轴转出旋转体。

    花瓶、杯子、碗、灯罩、桌腿、棋子都靠它。profile 首尾半径为 0 时自动封口；
    angle<360 做扇形；rise>0 每转一圈升高 rise（螺旋，如弹簧/楼梯扶手）。
    """
    raw = params.get("profile")
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        raise protocol.CommandError(
            "profile 需要至少 2 个 [半径, 高度] 点，如 [[0,0],[0.16,0],[0.2,0.25],[0.09,0.5]]。",
            code="BAD_REQUEST",
        )
    profile = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise protocol.CommandError(f"profile 里有点格式不对：{item}", code="BAD_REQUEST")
        profile.append((max(0.0, float(item[0])), float(item[1])))
    segments = max(3, int(params.get("segments") or 48))
    angle = math.radians(float(params.get("angle") or 360.0))
    rise = float(params.get("rise") or 0.0)
    full = angle >= math.radians(359.9)

    verts = []
    for i in range(segments + (0 if full else 1)):
        theta = angle * i / segments
        lift = rise * i / segments
        for radius, height in profile:
            verts.append((radius * math.cos(theta), radius * math.sin(theta), height + lift))
    rows = len(profile)
    faces = []
    ring_count = segments if full else segments
    for i in range(ring_count):
        nxt = (i + 1) % segments if full else i + 1
        for j in range(rows - 1):
            a, b = i * rows + j, nxt * rows + j
            # 半径为 0 的相邻点重合时退化成三角面，Blender 可以接受四边形退化，
            # 但为干净起见跳过两端都为 0 的面。
            if profile[j][0] == 0.0 and profile[j + 1][0] == 0.0:
                continue
            faces.append((a, b, b + 1, a + 1))

    mesh = bpy.data.meshes.new(str(params.get("name") or "Lathe"))
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(mesh.name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if params.get("location") is not None:
        obj.location = helpers.as_vector(params["location"])
    if params.get("smooth", True):
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    result = _finish(obj, params)
    return {"created": result, "profile_points": rows, "segments": segments,
            "hint": "想要壁厚：profile 把外壁上去、口沿折回、内壁下来，一条折线就是空心容器。"}


# ------------------------------------------------------------------ 文字


@registry.command("model.text")
def model_text(server, params):
    """文字对象：招牌、刻字、标题字。extrude 给厚度，bevel_depth 给倒角。"""
    body = params.get("body") or params.get("text")
    if not body:
        raise protocol.CommandError("text 需要 body（要显示的文字）。", code="BAD_REQUEST")
    curve = bpy.data.curves.new(str(params.get("name") or "Text"), type="FONT")
    curve.body = str(body)
    curve.size = float(params.get("size") or 1.0)
    curve.extrude = float(params.get("extrude") or 0.0)
    curve.bevel_depth = float(params.get("bevel_depth") or 0.0)
    curve.bevel_resolution = max(0, int(params.get("bevel_resolution") or 2))
    align = str(params.get("align_x") or "CENTER").upper()
    if align in {"LEFT", "CENTER", "RIGHT", "JUSTIFY", "FLUSH"}:
        curve.align_x = align
    if params.get("align_y"):
        align_y = str(params["align_y"]).upper()
        if align_y in {"TOP_BASELINE", "TOP", "CENTER", "BOTTOM_BASELINE", "BOTTOM"}:
            curve.align_y = align_y
    if params.get("space_character") is not None:
        curve.space_character = float(params["space_character"])
    obj = bpy.data.objects.new(curve.name, curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = helpers.as_vector(params.get("location"), (0.0, 0.0, 0.0))
    if params.get("rotation") is not None:
        obj.rotation_euler = helpers.degrees(params["rotation"])
    if params.get("convert_to_mesh"):
        obj = _convert_to_mesh(obj)
    return {"created": _finish(obj, params), "body": str(body)}


# ------------------------------------------------------------------ 阵列


def _clone(source, name, linked):
    clone = source.copy()
    if not linked and source.data is not None:
        clone.data = source.data.copy()
    clone.name = name
    collection = source.users_collection[0] if source.users_collection else bpy.context.scene.collection
    collection.objects.link(clone)
    return clone


@registry.command("model.array_radial")
def model_array_radial(server, params):
    """径向阵列：绕 center 的某根轴复制 count 份（含原件共 count 个）。

    花瓣、轮辐、栏杆、椅腿、灯泡一圈都靠它。angle 默认 360 均分；
    angle<360 时在该角度内均分（含两端）。
    """
    source = helpers.get_object(params.get("name") or params.get("source"))
    count = max(1, int(params.get("count") or 6))
    center = Vector(helpers.as_vector(params.get("center"), tuple(source.location)))
    axis_name = str(params.get("axis") or "Z").upper()
    if axis_name not in AXES:
        raise protocol.CommandError(f"不支持的 axis：{axis_name}（可用 X/Y/Z）", code="BAD_REQUEST")
    axis = AXES[axis_name]
    total = math.radians(float(params.get("angle") or 360.0))
    full = total >= math.radians(359.9)
    rotate = params.get("rotate_copies", True) is not False
    linked = bool(params.get("linked"))
    prefix = str(params.get("prefix") or (source.name + "_radial"))
    base_matrix = source.matrix_world.copy()
    created = []
    for index in range(1, count):
        theta = total * index / count if full else total * index / max(1, count - 1)
        rotation = Matrix.Rotation(theta, 4, axis)
        clone = _clone(source, f"{prefix}.{index:02d}", linked)
        offset = rotation @ (Vector(source.location) - center)
        clone.location = center + offset
        if rotate:
            clone.matrix_world = (
                Matrix.Translation(center) @ rotation @ Matrix.Translation(-center) @ base_matrix
            )
        created.append(clone)
    bpy.context.view_layer.update()
    return {"source": source.name, "count": count,
            "created": [helpers.describe_object(obj) for obj in created]}


@registry.command("model.mirror_copy")
def model_mirror_copy(server, params):
    """镜像复制：沿某根轴在 position 处镜像出一份（左右对称部件）。

    镜像用负缩放实现，法线会翻转——返回结果里会提醒，必要时 flip_normals。
    """
    source = helpers.get_object(params.get("name") or params.get("source"))
    axis_name = str(params.get("axis") or "X").upper()
    if axis_name not in AXES:
        raise protocol.CommandError(f"不支持的 axis：{axis_name}（可用 X/Y/Z）", code="BAD_REQUEST")
    axis_index = "XYZ".index(axis_name)
    position = float(params.get("position") or 0.0)
    clone = _clone(source, str(params.get("new_name") or (source.name + "_mirror")), bool(params.get("linked")))
    location = list(source.location)
    location[axis_index] = 2.0 * position - location[axis_index]
    clone.location = location
    scale = list(source.scale)
    scale[axis_index] = -scale[axis_index]
    clone.scale = scale
    bpy.context.view_layer.update()
    return {"source": source.name, "created": helpers.describe_object(clone),
            "hint": "镜像件法线可能翻转；渲染发黑时对它 blender_mesh_edit action=flip_normals，或 apply 变换后修法线。"}


@registry.command("model.array_path")
def model_array_path(server, params):
    """沿路径阵列：把对象沿折线 points 均布 count 份（栅栏、路灯、楼梯踏步）。

    align=true 时副本朝向路径切线（Z 轴朝上）。points 至少 2 个。
    """
    source = helpers.get_object(params.get("name") or params.get("source"))
    points = _points(params.get("points"))
    count = max(1, int(params.get("count") or 5))
    linked = bool(params.get("linked"))
    align = bool(params.get("align"))
    prefix = str(params.get("prefix") or (source.name + "_path"))
    lengths = [0.0]
    for prev, cur in zip(points, points[1:]):
        lengths.append(lengths[-1] + (cur - prev).length)
    total = lengths[-1]
    if total <= 0:
        raise protocol.CommandError("points 组成的路径长度为 0。", code="BAD_REQUEST")

    def sample(distance):
        for i in range(1, len(lengths)):
            if distance <= lengths[i] or i == len(lengths) - 1:
                span = lengths[i] - lengths[i - 1] or 1.0
                t = min(1.0, max(0.0, (distance - lengths[i - 1]) / span))
                pos = points[i - 1].lerp(points[i], t)
                tangent = (points[i] - points[i - 1]).normalized()
                return pos, tangent
        return points[-1], (points[-1] - points[-2]).normalized()

    created = []
    for index in range(count):
        distance = total * index / max(1, count - 1) if count > 1 else 0.0
        pos, tangent = sample(distance)
        if index == 0 and not params.get("keep_source", True):
            clone = source
        else:
            clone = _clone(source, f"{prefix}.{index:02d}", linked)
            created.append(clone)
        clone.location = pos
        if align and tangent.length > 0:
            clone.rotation_euler = tangent.to_track_quat("Y", "Z").to_euler()
    bpy.context.view_layer.update()
    return {"source": source.name, "count": count, "path_length": round(total, 4),
            "created": [helpers.describe_object(obj) for obj in created]}


# ------------------------------------------------------------------ 批量

# atomic batch 里禁止的写文件步骤：回滚撤不回磁盘上的文件。
_ATOMIC_FORBIDDEN = {"export.file"}
_ATOMIC_FORBIDDEN_FILE_ACTIONS = {"save", "save_as", "open", "new", "revert", "undo", "redo"}


def _scene_snapshot():
    """对象名 -> (类型, 位置, 尺寸) 快照，供 batch 前后 diff。"""
    snap = {}
    for obj in bpy.context.scene.objects:
        snap[obj.name] = (
            obj.type,
            tuple(round(v, 4) for v in obj.location),
            tuple(round(v, 4) for v in obj.dimensions),
        )
    return snap


def _scene_diff(before, after):
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    modified = sorted(
        name for name in set(before) & set(after) if before[name] != after[name]
    )
    return {"added": added, "removed": removed, "modified": modified}


def _atomic_violation(steps):
    """返回 atomic batch 中第一个写文件步骤的说明，没有则 None。"""
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        cmd = str(step.get("cmd") or "")
        if cmd in _ATOMIC_FORBIDDEN:
            return f"第 {index} 步 {cmd} 会写文件"
        if cmd == "file.op":
            action = str((step.get("params") or {}).get("action") or "info").lower()
            if action in _ATOMIC_FORBIDDEN_FILE_ACTIONS:
                return f"第 {index} 步 file.op action={action} 会写文件或动撤销栈"
    return None


@registry.command("batch.execute")
def batch_execute(server, params):
    """一次执行一串命令：steps=[{cmd, params}, ...]，按顺序跑，汇总每步结果。

    建复杂模型时把几十步塞进一次调用，省往返。默认遇错即停
    （stop_on_error=false 可继续跑完并汇总错误）。不允许嵌套 batch。

    atomic（默认 true）：整批是一个事务——执行前压一个 undo 步，
    任一步失败自动回滚到执行前，不留半成品；回复附 scene_diff
    （新增/删除/修改对象名）。atomic 批里禁止 save/export 等写文件
    步骤（回滚撤不回磁盘），请拆到批外单独调用；atomic=false
    回到旧行为（已执行步骤保留）。后台（无头）模式没有撤销栈，
    失败时 rolled_back=false 并说明原因，不假装回滚成功。
    事务设计借鉴 EL4CTEO/rust-blender-mcp 的 batch 经验。
    """
    steps = params.get("steps")
    if not isinstance(steps, (list, tuple)) or not steps:
        raise protocol.CommandError("batch 需要非空 steps 数组：[{cmd, params}, ...]。", code="BAD_REQUEST")
    if len(steps) > 200:
        raise protocol.CommandError(f"steps 太多（{len(steps)}），单次最多 200 步。", code="BAD_REQUEST")
    stop_on_error = params.get("stop_on_error", True) is not False
    atomic = params.get("atomic", True) is not False
    if atomic:
        violation = _atomic_violation(steps)
        if violation:
            raise protocol.CommandError(
                f"atomic batch 拒绝执行：{violation}，回滚撤不回磁盘文件。"
                "请把保存/导出拆到 batch 之外单独调用，或传 atomic=false 用旧行为。",
                code="ATOMIC_WRITE_FORBIDDEN",
            )
    before = _scene_snapshot()
    # GUI 下关掉全局撤销的自动压步，整批只占一个 undo 步：
    # 执行前压 pre 步，成功后压 post 步（用户 Ctrl+Z 一次撤整批），
    # 失败 undo 回 pre。后台模式无撤销栈，跳过并如实报告。
    edit_prefs = None
    prev_global_undo = None
    undo_ready = False
    if atomic and not bpy.app.background:
        try:
            edit_prefs = bpy.context.preferences.edit
            prev_global_undo = edit_prefs.use_global_undo
            edit_prefs.use_global_undo = False
            bpy.ops.ed.undo_push(message="dsh-blender batch (pre)")
            undo_ready = True
        except Exception:  # noqa: BLE001 - 撤销不可用时降级为如实报告
            undo_ready = False
    results = []
    failed = 0
    try:
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or not step.get("cmd"):
                results.append({"index": index, "ok": False, "error": "step 需要 cmd 字段"})
                failed += 1
                if stop_on_error:
                    break
                continue
            cmd = str(step["cmd"])
            if cmd == "batch.execute":
                results.append({"index": index, "cmd": cmd, "ok": False, "error": "不允许嵌套 batch"})
                failed += 1
                if stop_on_error:
                    break
                continue
            try:
                value = registry.execute(cmd, step.get("params") or {}, server=server)
                results.append({"index": index, "cmd": cmd, "ok": True, "result": value})
            except protocol.CommandError as exc:
                results.append({"index": index, "cmd": cmd, "ok": False,
                                "error": str(exc), "code": getattr(exc, "code", None)})
                failed += 1
                if stop_on_error:
                    break
            except Exception as exc:  # noqa: BLE001 - 汇总给 agent 看，不中断整批
                results.append({"index": index, "cmd": cmd, "ok": False, "error": str(exc)})
                failed += 1
                if stop_on_error:
                    break
    finally:
        if edit_prefs is not None and prev_global_undo is not None:
            try:
                edit_prefs.use_global_undo = prev_global_undo
            except Exception:  # noqa: BLE001
                pass
    diff = _scene_diff(before, _scene_snapshot())
    rolled_back = False
    rollback_note = None
    if atomic and failed:
        if undo_ready:
            try:
                bpy.ops.ed.undo()
                bpy.ops.ed.undo_push(message="dsh-blender batch (rolled back)")
                rolled_back = True
                rollback_note = "已回滚到 batch 执行前；scene_diff 是回滚前尝试造成的变更。"
            except Exception as exc:  # noqa: BLE001
                rollback_note = f"回滚失败：{exc}；半成品仍在场景里，见 scene_diff。"
        elif bpy.app.background:
            rollback_note = ("后台（无头）模式没有撤销栈，无法回滚；"
                             "半成品仍在场景里，见 scene_diff。GUI 会话中会自动回滚。")
        else:
            rollback_note = "撤销栈不可用，未能回滚；半成品仍在场景里，见 scene_diff。"
    elif atomic and undo_ready:
        try:
            bpy.ops.ed.undo_push(message="dsh-blender batch")
        except Exception:  # noqa: BLE001
            pass
    out = {"total": len(steps), "executed": len(results), "failed": failed,
           "atomic": atomic, "rolled_back": rolled_back,
           "scene_diff": diff, "results": results}
    if rollback_note:
        out["rollback_note"] = rollback_note
    return out
