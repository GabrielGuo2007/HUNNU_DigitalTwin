# -*- coding: utf-8 -*-
bl_info = {
    "name": "Campus3D 建筑导出工具",
    "author": "Campus3D",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "3D 视图 > 侧边栏(N) > Campus3D",
    "description": "把建筑导出为 DAE / GLB，并生成 ArcGIS Pro 可读的 manifest.json",
    "category": "Import-Export",
}

"""
Campus3D Blender 导出脚本
=========================

在 Blender 中把场景里的每个建筑（按 Collection 或独立对象）分别导出为模型，
同时生成 ArcGIS Pro Add-in 可直接读取的 manifest.json。

用法：
    1. 打开建模文件。建议每个建筑放在独立 Collection 里，集合名即建筑名
    2. Scripting 工作区 → Text Editor → 打开本文件 → Run Script
    3. 3D 视图按 N → 切到「Campus3D」标签 → 填参数 → 点「导出模型与清单」

坐标与单位约定
--------------
- Blender 单位必须设为米（Scene Properties → Units → Length: Meters）
- Blender Z 向上，ArcGIS 局部场景也是 Z 向上，不需要翻转
- Blender X → 地图东向，Blender Y → 地图北向
- 若建模时用了 Y 向上，把 Y_UP 改为 True，脚本会在导出前自动转正

插入点
------
ArcGIS 的 Import3DObjects 已经把定位语义定死了（实测确认）：
  · XY：把模型「几何中心」对齐到传入坐标
  · Z ：把模型「最低点」对齐到传入高程
也就是模型在 Blender 里摆在哪都不影响落位，工具会自动归位。
所以清单里只需给出「几何中心 + 偏移」的 XY 和「地面高程」的 Z 即可。

偏移量 = 校园基准点（地图绝对坐标），由项目负责人统一提供。
"""

import math
import os
import json
import traceback
from datetime import datetime

import bpy
from mathutils import Vector

# ---------------------------------------------------------------- 全局配置

# 建模时是否为 Y 轴向上。多数 Blender 场景是 Z 向上，保持 False。
Y_UP = False

# 导出格式。dae 对贴图与 UV 支持最好，ArcGIS Pro 原生可读。
EXPORT_FORMAT = "dae"

# 材质为灰色的判定阈值：没有图像贴图时给出提示
WARN_MISSING_TEXTURE = True

CATEGORY_KEYWORDS = {
    "Teaching":       ["教学楼", "教室", "教学", "teach", "classroom"],
    "Laboratory":     ["实验", "lab"],
    "Dormitory":      ["宿舍", "公寓", "dorm"],
    "Administration": ["行政", "办公", "教务", "处办", "admin", "office"],
    "Library":        ["图书", "library"],
    "Canteen":        ["食堂", "餐厅", "canteen", "dining"],
    "Sports":         ["体育", "操场", "球场", "sport", "stadium", "gym"],
    "Road":           ["道路", "路", "road", "street"],
    "Landscape":      ["绿化", "水体", "湖", "广场", "绿地", "landscape", "water", "lake"],
}


# ---------------------------------------------------------------- 工具函数

def guess_category(name):
    """按名称关键词猜建筑类别，猜不到归 Other。"""
    low = name.lower()
    for cat, words in CATEGORY_KEYWORDS.items():
        for w in words:
            if w.lower() in low:
                return cat
    return "Other"


def tri_count(obj):
    """统计单个对象三角面数。"""
    if obj.type != "MESH":
        return 0
    me = obj.data
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def world_bounds(obj):
    """返回世界坐标下的 (min_vec, max_vec)。"""
    mw = obj.matrix_world
    pts = [mw @ Vector(c) for c in obj.bound_box]
    return (
        Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
        Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))),
    )


def _log(out_dir, text):
    """把诊断信息写进输出目录，GUI 模式下 print 是看不到的。"""
    try:
        with open(os.path.join(out_dir, "export_log.txt"), "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except Exception:
        pass


def collect_units(settings=None):
    """
    把场景划分成导出单元。

    两种模式：
      · 默认（按集合）：一个 Collection = 一个模型，孤立网格各自成单元
      · 单模型（single_model=True）：整个场景所有可见网格合成一个模型

    单体建筑必须用单模型模式。否则每个小部件会被当成独立模型，
    而 Import3DObjects 会把每个模型各自居中到自己的坐标上，
    整栋楼就散成互不相干的一堆块。
    """
    single = bool(settings and settings.get("single_model"))
    override = (settings.get("model_name") or "").strip() if settings else ""

    if single:
        objs = [
            o for o in bpy.context.scene.objects
            if o.type == "MESH" and not o.hide_get() and not o.hide_viewport
        ]
        if not objs:
            return []
        fallback = bpy.context.scene.name or "Model"
        return [{"name": override or fallback, "objects": objs}]

    units = []
    assigned = set()

    for coll in bpy.data.collections:
        meshes = [o for o in coll.objects
                  if o.type == "MESH" and not o.hide_get() and not o.hide_viewport]
        if not meshes:
            continue
        units.append({"name": coll.name, "objects": meshes})
        for o in meshes:
            assigned.add(o.name)

    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or obj.hide_get() or obj.hide_viewport:
            continue
        if obj.name in assigned:
            continue
        # 父级已被导出则跳过，避免重复
        p = obj.parent
        skip = False
        while p is not None:
            if p.name in assigned:
                skip = True
                break
            p = p.parent
        if not skip:
            units.append({"name": obj.name, "objects": [obj]})

    return units


def normalize_name(name):
    """把中文/空格名称转成安全文件名。"""
    out = []
    for ch in name:
        out.append(ch if (ch.isalnum() or ch in "-_") else "_")
    s = "".join(out).strip("_")
    while "__" in s:
        s = s.replace("__", "_")
    return s or "model"


def texture_warnings(objs):
    """检查材质贴图，避免导出后整片灰。"""
    warns = []
    if not WARN_MISSING_TEXTURE:
        return warns
    for obj in objs:
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None:
                warns.append(f"{obj.name}：存在空材质槽")
                continue
            if not mat.use_nodes:
                warns.append(f"{obj.name}：材质 {mat.name} 未启用节点，贴图不会导出")
                continue
            if not any(n.type == "TEX_IMAGE" and n.image for n in mat.node_tree.nodes):
                warns.append(f"{obj.name}：材质 {mat.name} 没有图像贴图")
    return warns


# ---------------------------------------------------------------- 导出核心

def export_one(unit, out_dir, settings):
    """导出一个单元，返回 manifest 条目；失败抛异常。"""
    name = unit["name"]
    objs = unit["objects"]
    safe = normalize_name(name)
    fmt = (settings.get("format") or EXPORT_FORMAT).lower()

    # 不用 bpy.ops.object.select_all —— 它对调用上下文有严格要求，
    # 从 Info Log 重复执行或焦点不在 3D 视图时会报
    # "poll() failed, context is incorrect"。直接操作数据层没有任何限制。
    for o in bpy.context.scene.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
        o.hide_set(False)
    bpy.context.view_layer.objects.active = objs[0]

    tris = sum(tri_count(o) for o in objs)
    lo = Vector((float("inf"),) * 3)
    hi = Vector((float("-inf"),) * 3)
    for o in objs:
        a, b = world_bounds(o)
        lo = Vector((min(lo.x, a.x), min(lo.y, a.y), min(lo.z, a.z)))
        hi = Vector((max(hi.x, b.x), max(hi.y, b.y), max(hi.z, b.z)))

    height = (hi.y - lo.y) if Y_UP else (hi.z - lo.z)

    if Y_UP:
        for o in objs:
            o.rotation_mode = "XYZ"
            o.rotation_euler.x += math.radians(90)

    filename = f"{safe}.{fmt}"
    filepath = os.path.join(out_dir, filename)

    # 关键修复：把模型几何中心平移到场景原点 (0,0,0) 再导出。
    #
    # glTF/GLB 点符号以文件内的原点作为锚点——Pro 把「原点」对齐到清单
    # 坐标。若模型建在离原点很远的地方（教务办白模偏了 828 米），
    # 导入后整个模型就带着这段偏移跑偏。平移到原点后，
    # 「清单坐标 = 模型几何中心」严格成立。
    bpy.context.view_layer.update()
    lo2 = Vector((float("inf"),) * 3)
    hi2 = Vector((float("-inf"),) * 3)
    for o in objs:
        a2, b2 = world_bounds(o)
        lo2 = Vector((min(lo2.x, a2.x), min(lo2.y, a2.y), min(lo2.z, a2.z)))
        hi2 = Vector((max(hi2.x, b2.x), max(hi2.y, b2.y), max(hi2.z, b2.z)))
    shift = Vector(((lo2.x + hi2.x) / 2.0, (lo2.y + hi2.y) / 2.0, 0.0))
    roots = [o for o in objs if o.parent is None]
    for o in roots:
        o.location.x -= shift.x
        o.location.y -= shift.y
    bpy.context.view_layer.update()

    try:
        if fmt == "dae":
            bpy.ops.wm.collada_export(
                filepath=filepath,
                selected=True,
                apply_modifiers=True,
                export_texture_dir="textures",
                export_materials=1,
            )
        elif fmt == "fbx":
            bpy.ops.export_scene.fbx(
                filepath=filepath, use_selection=True,
                apply_scale_options="FBX_SCALE_ALL",
                path_mode="COPY", embed_textures=True,
            )
        elif fmt == "obj":
            bpy.ops.wm.obj_export(
                filepath=filepath, export_selected_objects=True,
                export_materials=True, export_uv=True,
            )
        elif fmt == "glb":
            # GLB 单文件内嵌贴图，供 ArcGIS「3D 模型标记符号」使用。
            #
            # Blender 4.2 起 glTF 导出器被整个重写（5.x 里代码在
            # io_scene_gltf2/blender/exp/），旧参数可能改名或移除；
            # 且某些材质节点会让导出器在 gather 阶段直接崩溃。
            # 所以：常规参数失败后自动降级为无材质的最小参数重试，
            # 白模阶段几何能导出去最重要，贴图后面再补。
            base = dict(filepath=filepath, export_format="GLB", use_selection=True)
            try:
                bpy.ops.export_scene.gltf(export_materials="EXPORT", **base)
            except Exception as ex:
                _log(os.path.dirname(filepath),
                     "GLB 常规导出失败（%s），降级为无材质重试" % str(ex)[:120])
                bpy.ops.export_scene.gltf(export_materials="NONE", **base)
        else:
            raise ValueError("不支持的导出格式：" + fmt)
    finally:
        # 无论成败都把模型挪回原位，不惊扰用户的场景
        for o in roots:
            o.location.x += shift.x
            o.location.y += shift.y
        bpy.context.view_layer.update()

    size = os.path.getsize(filepath) if os.path.exists(filepath) else 0

    cx = (lo.x + hi.x) / 2.0
    cy = (lo.y + hi.y) / 2.0

    # 位置语义（两种模式不同）：
    #  · 单模型模式：面板填的 X/Y 就是「模型几何中心要落到的地图坐标」，
    #    直接用，不再叠加 cx/cy。否则模型若没建在原点附近，位置会整体偏移
    #    它自己的世界坐标那么多。
    #  · 批量模式：各模型要保留彼此的相对位置，所以用 世界坐标 + 偏移。
    if settings.get("single_model"):
        px, py = settings["offset_x"], settings["offset_y"]
    else:
        px, py = cx + settings["offset_x"], cy + settings["offset_y"]

    return {
        "id": safe,
        "name": name,
        "file": filename,
        "category": guess_category(name),
        "x": round(px, 4),
        "y": round(py, 4),
        "z": round(settings["ground_z"], 4),
        "rotation": 0.0,
        "scale": 1.0,
        "floors": 0,
        "height": round(height, 3),
        "triangleCount": tris,
        "fileSizeBytes": size,
        "buildingCode": "",
        "note": "",
    }


# ---------------------------------------------------------------- UI

class CAMPUS3D_OT_export(bpy.types.Operator):
    bl_idname = "campus3d.export"
    bl_label = "导出模型与清单"
    bl_description = "按集合/对象导出模型，并生成 manifest.json"
    bl_options = {"REGISTER"}

    def execute(self, context):
        s = context.scene.campus3d
        out_dir = bpy.path.abspath(s.output_dir)

        # 相对路径 //xx 依赖已保存的 .blend，否则解析不到有效目录
        if not out_dir or (s.output_dir.startswith("//") and not bpy.data.filepath):
            self.report({"ERROR"},
                        "输出目录无效：//export 这种相对路径要求先保存 .blend 文件，"
                        "或者把输出目录改成完整路径（如 D:\\导出\\）")
            return {"CANCELLED"}

        try:
            os.makedirs(out_dir, exist_ok=True)
        except Exception as ex:
            self.report({"ERROR"}, f"无法创建输出目录 {out_dir}：{ex}")
            return {"CANCELLED"}

        _log(out_dir, "")
        _log(out_dir, "=== 导出开始 %s ===" % datetime.now())
        _log(out_dir, "Blender 版本: %s" % bpy.app.version_string)
        _log(out_dir, "输出目录(绝对): %s" % out_dir)
        _log(out_dir, "场景网格对象: %d 个（可见 %d 个）" % (
            sum(1 for o in bpy.context.scene.objects if o.type == "MESH"),
            sum(1 for o in bpy.context.scene.objects
                if o.type == "MESH" and not o.hide_get() and not o.hide_viewport)))

        us = context.scene.unit_settings
        if us.system != "METRIC" or abs(us.scale_length - 1.0) > 1e-6:
            self.report(
                {"WARNING"},
                f"单位不是米（system={us.system}, scale={us.scale_length}），尺寸可能不符",
            )
        _log(out_dir, "单位: system=%s scale=%.4f" % (us.system, us.scale_length))

        settings = {
            "offset_x": s.offset_x,
            "offset_y": s.offset_y,
            "ground_z": s.ground_z,
            "single_model": s.single_model,
            "model_name": s.model_name,
            "format": s.export_format,
        }
        _log(out_dir, "设置: %s" % settings)

        units = collect_units(settings)
        _log(out_dir, "导出单元: %d 个 %s" % (
            len(units), [u["name"] for u in units]))
        if not units:
            self.report({"ERROR"}, "场景中没有可导出的网格对象")
            return {"CANCELLED"}

        models = []
        all_warns = []
        failed = 0

        for u in units:
            all_warns.extend(texture_warnings(u["objects"]))
            try:
                models.append(export_one(u, out_dir, settings))
            except Exception as ex:
                failed += 1
                tb = traceback.format_exc()
                msg = str(ex)
                # Blender 5.x 移除了 Collada 导出器，把报错翻译成可执行的建议
                if "collada_export" in msg and "could not be found" in msg:
                    msg = ("Blender 5.x 已移除 DAE(Collada) 导出器——"
                           "请在面板「导出格式」改为 GLB 后重新导出")
                self.report({"ERROR"}, f"{u['name']} 导出失败：{msg}")
                _log(out_dir, "[失败] %s\n%s" % (u["name"], tb))

        manifest = {
            "schemaVersion": 1,
            "campusName": s.campus_name,
            "spatialReferenceWkid": s.wkid,
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "generatedBy": "Campus3D BlenderTools",
            "triangleWarningThreshold": s.tri_threshold,
            "models": models,
        }

        manifest_path = os.path.join(out_dir, "manifest.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

        total = sum(m["triangleCount"] for m in models)

        if all_warns:
            print("[Campus3D] 材质提示：")
            for w in all_warns[:50]:
                print("   -", w)

        self.report(
            {"INFO"},
            f"导出 {len(models)} 个模型，失败 {failed}，三角面 {total:,}，清单已生成",
        )
        return {"FINISHED"}


class CAMPUS3D_PT_panel(bpy.types.Panel):
    bl_label = "Campus3D 导出"
    bl_idname = "CAMPUS3D_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Campus3D"

    def draw(self, context):
        s = context.scene.campus3d
        layout = self.layout

        box = layout.box()
        box.label(text="校园信息", icon="HOME")
        box.prop(s, "campus_name")
        box.prop(s, "wkid")

        box = layout.box()
        box.label(text="导出模式", icon="MOD_BUILD")
        box.prop(s, "single_model")
        box.prop(s, "model_name")

        box = layout.box()
        box.label(text="坐标偏移", icon="ORIENTATION_GLOBAL")
        row = box.row(align=True)
        row.prop(s, "offset_x")
        row.prop(s, "offset_y")
        if s.single_model:
            box.label(text="模型几何中心落到的地图坐标", icon="INFO")
        else:
            box.label(text="加到各模型自身坐标上的偏移量", icon="INFO")
        box.prop(s, "ground_z")

        box = layout.box()
        box.label(text="导出设置", icon="EXPORT")
        box.prop(s, "export_format")
        box.prop(s, "output_dir")
        box.prop(s, "tri_threshold")

        if s.export_format == "dae":
            box.label(text="贴图会放到 textures/ 子目录", icon="IMAGE_DATA")
        else:
            box.label(text="GLB 单文件，贴图已内嵌", icon="PACKAGE")

        layout.separator()
        layout.operator("campus3d.export", icon="EXPORT")

        units = collect_units({
            "single_model": s.single_model,
            "model_name": s.model_name,
        })
        tris = sum(tri_count(o) for u in units for o in u["objects"])

        box = layout.box()
        box.label(text="场景概况", icon="SCENE_DATA")
        box.label(text=f"导出单元：{len(units)}")
        box.label(text=f"三角面：{tris:,}")

        over = [u["name"] for u in units
                if sum(tri_count(o) for o in u["objects"]) > s.tri_threshold]
        if over:
            box.label(text=f"超阈值 {len(over)} 个", icon="ERROR")
            for n in over[:5]:
                box.label(text="  " + n)


class Campus3DSettings(bpy.types.PropertyGroup):
    campus_name: bpy.props.StringProperty(name="校园名称", default="湖南师范大学")
    wkid: bpy.props.IntProperty(
        name="坐标系 WKID", default=4547,
        description="4547 = CGCS2000 3 度带 117E；4326 = WGS84",
    )
    output_dir: bpy.props.StringProperty(
        name="输出目录", subtype="DIR_PATH", default="//export",
    )
    offset_x: bpy.props.FloatProperty(name="X 偏移", default=0.0, precision=3)
    offset_y: bpy.props.FloatProperty(name="Y 偏移", default=0.0, precision=3)
    ground_z: bpy.props.FloatProperty(
        name="地面高程 Z", default=0.0, precision=3,
        description="模型底面落到地图上的绝对高程（米）。平地填 0",
    )
    single_model: bpy.props.BoolProperty(
        name="整体导出为单个模型", default=True,
        description="把所有可见网格合成一个模型。单体建筑必须开启，"
                    "否则每个部件会被当成独立模型各自居中，整栋楼会散开",
    )
    model_name: bpy.props.StringProperty(
        name="模型名称", default="",
        description="留空则用集合名。这里填的名称同时作为文件名和清单里的显示名",
    )
    export_format: bpy.props.EnumProperty(
        name="导出格式",
        items=[
            ("dae", "DAE  （3D对象要素类）",
             "用于「批量导入」：模型带业务属性、可查询统计，贴图放 textures/ 子目录"),
            ("glb", "GLB  （点符号）",
             "用于「点符号导入」：单文件内嵌贴图，配合 3D 模型标记符号使用"),
        ],
        default="dae",
    )
    tri_threshold: bpy.props.IntProperty(name="三角面告警阈值", default=50000)


CLASSES = (CAMPUS3D_OT_export, CAMPUS3D_PT_panel, Campus3DSettings)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.campus3d = bpy.props.PointerProperty(type=Campus3DSettings)


def unregister():
    if hasattr(bpy.types.Scene, "campus3d"):
        del bpy.types.Scene.campus3d
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
