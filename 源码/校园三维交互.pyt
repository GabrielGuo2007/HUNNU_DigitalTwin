# -*- coding: utf-8 -*-
"""
湖南师范大学 · 校园三维交互工具箱（ArcGIS Pro Add-in 的免编译替代）

用法：
  1. ArcGIS Pro 打开 MyProject_交付版.aprx
  2. 「插入」→「工具箱」→「添加工具箱」→ 选中本文件
  3. 展开「校园三维交互」，双击任一工具即可

四个工具：
  · 日照时刻      按日期与时刻计算太阳方位/高度，实时改变光照与阴影
  · 图层方案      一键切换 模型 / 白膜 / 底图 / 地形 的可见性组合
  · 环绕巡览      自动环绕飞行，生成多视角
  · 建筑信息      读取当前选中的建筑，输出层数、高度、占地、坐标
"""

import arcpy
import math
import datetime
import time

# 场景锚点（白膜与贴图模型的共同原点，来自 建模/manifest.json）
ANCHOR_X = 395908.500
ANCHOR_Y = 3120170.500
ANCHOR_Z = 73.356

# 长沙
LAT = 28.19
LON = 112.94


# ---------------------------------------------------------------- 公共函数

def _scene(aprx):
    """取三维场景"""
    for m in aprx.listMaps():
        if getattr(m, 'mapType', '') == 'SCENE':
            return m
    return aprx.listMaps()[0]


def _view(aprx):
    """取当前活动三维视图；没有就返回 None"""
    try:
        v = aprx.activeView
        if v is None:
            return None
        if type(v).__name__ in ('SceneView', 'MapView'):
            return v
    except Exception:
        pass
    return None


def _find_layer(scene, keywords):
    """按关键字找图层（返回第一个命中的）"""
    def walk(ls):
        for l in ls:
            yield l
            if getattr(l, 'isGroupLayer', False):
                for x in walk(l.listLayers()):
                    yield x
    for l in walk(scene.listLayers()):
        try:
            nm = l.name
        except Exception:
            continue
        if any(k in nm for k in keywords):
            return l
    return None


def solar_position(day_of_year, hour, lat=LAT, lon=LON):
    """计算太阳高度角与方位角（度）。方位角自正北顺时针。"""
    decl = 23.45 * math.sin(math.radians(360.0 * (284 + day_of_year) / 365.0))

    b = math.radians(360.0 * (day_of_year - 81) / 364.0)
    eot = 9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)  # 均时差(分钟)
    true_solar = hour + (lon - 120.0) * 4.0 / 60.0 + eot / 60.0
    hour_angle = 15.0 * (true_solar - 12.0)

    phi = math.radians(lat)
    d = math.radians(decl)
    h = math.radians(hour_angle)

    sin_alt = math.sin(phi) * math.sin(d) + math.cos(phi) * math.cos(d) * math.cos(h)
    sin_alt = max(-1.0, min(1.0, sin_alt))
    alt = math.asin(sin_alt)

    cos_az = (math.sin(d) - math.sin(alt) * math.sin(phi))
    denom = math.cos(alt) * math.cos(phi)
    cos_az = 0.0 if abs(denom) < 1e-9 else cos_az / denom
    cos_az = max(-1.0, min(1.0, cos_az))
    az = math.degrees(math.acos(cos_az))
    if hour_angle > 0:
        az = 360.0 - az

    return math.degrees(alt), az


def _apply_illumination(aprx, alt, az, shadows=True, ambient=48):
    """把太阳高度/方位写进场景光照，并保存"""
    scene = _scene(aprx)
    cim = scene.getDefinition('V3')
    il = cim.illumination
    il.illuminationSource = 'AbsoluteSunPosition'
    il.sunAltitude = float(alt)
    il.sunAzimuth = float(az)
    il.showShadows3D = bool(shadows)
    il.ambientLight = int(ambient)
    il.showAtmosphericEffects = True
    scene.setDefinition(cim)
    aprx.save()


# ---------------------------------------------------------------- 工具箱

class Toolbox(object):
    def __init__(self):
        self.label = u'校园三维交互'
        self.alias = 'Campus3D'
        self.tools = [SunTool, LayerTool, TourTool, InfoTool]


# ---------------------------------------------------------------- 工具1 日照

PRESETS = [
    (u'清晨 07:00', 7.0),
    (u'上午 09:00', 9.0),
    (u'正午 12:00', 12.0),
    (u'下午 15:00', 15.0),
    (u'傍晚 17:30', 17.5),
    (u'自定义（用下方时刻）', -1),
]


class SunTool(object):
    def __init__(self):
        self.label = u'日照时刻'
        self.description = (u'按日期与时刻计算太阳高度角与方位角，写入场景光照，'
                            u'实时呈现清晨/正午/傍晚的阴影差异。')
        self.canRunInBackground = False

    def getParameterInfo(self):
        p_preset = arcpy.Parameter(
            displayName=u'时刻预设', name='preset', datatype='GPString',
            parameterType='Required', direction='Input')
        p_preset.filter.type = 'ValueList'
        p_preset.filter.list = [p[0] for p in PRESETS]
        p_preset.value = u'上午 09:00'

        p_date = arcpy.Parameter(
            displayName=u'日期', name='date', datatype='GPDate',
            parameterType='Required', direction='Input')
        p_date.value = datetime.datetime(2026, 11, 28)

        p_hour = arcpy.Parameter(
            displayName=u'时刻（0-24，仅自定义时生效）', name='hour',
            datatype='GPDouble', parameterType='Optional', direction='Input')
        p_hour.value = 9.0

        p_shadow = arcpy.Parameter(
            displayName=u'开启三维阴影', name='shadow', datatype='GPBoolean',
            parameterType='Optional', direction='Input')
        p_shadow.value = True

        return [p_preset, p_date, p_hour, p_shadow]

    def updateParameters(self, parameters):
        preset = parameters[0].valueAsText or ''
        for label, hour in PRESETS:
            if preset == label and hour >= 0:
                parameters[2].value = hour
                break
        return

    def execute(self, parameters, messages):
        preset = parameters[0].valueAsText
        dt = parameters[1].value
        hour = parameters[2].value
        shadows = parameters[3].value

        if hour is None:
            hour = 9.0
            for label, h in PRESETS:
                if preset == label and h >= 0:
                    hour = h
                    break

        if dt is None:
            dt = datetime.datetime.now()
        doy = dt.timetuple().tm_yday

        alt, az = solar_position(doy, float(hour))
        messages.addMessage(u'日期：%s  年积日 %d' % (dt.strftime('%Y-%m-%d'), doy))
        messages.addMessage(u'时刻：%05.2f' % float(hour))
        messages.addMessage(u'太阳高度角：%.2f°   方位角：%.2f°（自正北顺时针）' % (alt, az))

        if alt <= 0:
            messages.addWarningMessage(u'太阳位于地平线以下，场景将处于夜间。')
            alt = max(alt, 1.0)

        aprx = arcpy.mp.ArcGISProject('CURRENT')
        _apply_illumination(aprx, alt, az, bool(shadows))

        view = _view(aprx)
        if view is not None:
            try:
                view.refresh()
                messages.addMessage(u'视图已刷新。')
            except Exception as e:
                messages.addWarningMessage(u'刷新视图失败（光照已保存）：%s' % e)
        else:
            messages.addWarningMessage(
                u'未检测到活动的三维视图。光照已保存到工程，'
                u'请切换到「场景」视图查看。')


# ---------------------------------------------------------------- 工具2 图层

LAYER_PLANS = [
    (u'全部要素（模型+白膜+底图+地形）', ['model', 'white', 'ortho']),
    (u'只看贴图模型', ['model']),
    (u'只看白膜', ['white']),
    (u'模型 + 白膜 叠加对比', ['model', 'white']),
    (u'只看航拍底图与地形', ['ortho']),
    (u'模型 + 底图（隐藏白膜）', ['model', 'ortho']),
]


class LayerTool(object):
    def __init__(self):
        self.label = u'图层方案'
        self.description = u'一键切换模型、白膜、航拍底图的显示组合，便于讲解与对比。'
        self.canRunInBackground = False

    def getParameterInfo(self):
        p_plan = arcpy.Parameter(
            displayName=u'显示方案', name='plan', datatype='GPString',
            parameterType='Required', direction='Input')
        p_plan.filter.type = 'ValueList'
        p_plan.filter.list = [p[0] for p in LAYER_PLANS]
        p_plan.value = LAYER_PLANS[0][0]

        p_white_op = arcpy.Parameter(
            displayName=u'白膜透明度（0-100，越大越透）', name='whiteop',
            datatype='GPLong', parameterType='Optional', direction='Input')
        p_white_op.value = 55

        return [p_plan, p_white_op]

    def execute(self, parameters, messages):
        plan_name = parameters[0].valueAsText
        white_op = parameters[1].value or 55

        want = ['model', 'white', 'ortho']
        for label, keys in LAYER_PLANS:
            if plan_name == label:
                want = keys
                break

        aprx = arcpy.mp.ArcGISProject('CURRENT')
        scene = _scene(aprx)

        model = _find_layer(scene, [u'校园模型', 'Latest', u'贴图版'])
        white = _find_layer(scene, [u'白膜'])
        ortho = _find_layer(scene, ['HUNNU'])
        dem = _find_layer(scene, ['DEM_4547'])

        if model is not None:
            model.visible = 'model' in want
        if white is not None:
            white.visible = 'white' in want
        if ortho is not None:
            ortho.visible = 'ortho' in want
        if dem is not None:
            dem.visible = 'ortho' in want

        # 白膜半透明，便于与贴图模型对照
        if white is not None and white.visible:
            try:
                cim = white.getDefinition('V3')
                cim.transparency = int(100 - white_op)
                white.setDefinition(cim)
            except Exception as e:
                messages.addWarningMessage(u'设置白膜透明度失败：%s' % e)

        aprx.save()

        messages.addMessage(u'已切换到：%s' % plan_name)
        for tag, l in ((u'校园模型', model), (u'白膜', white),
                       (u'航拍底图', ortho), (u'DEM', dem)):
            if l is not None:
                messages.addMessage(u'  %s：%s' % (tag, u'显示' if l.visible else u'隐藏'))
            else:
                messages.addWarningMessage(u'  未找到图层：%s' % tag)

        view = _view(aprx)
        if view is not None:
            try:
                view.refresh()
            except Exception:
                pass


# ---------------------------------------------------------------- 工具3 巡览

class TourTool(object):
    def __init__(self):
        self.label = u'环绕巡览'
        self.description = (u'以教务处为中心自动环绕飞行，用于汇报演示。'
                            u'需在三维场景视图为活动视图时运行。')
        self.canRunInBackground = False

    def getParameterInfo(self):
        p_mode = arcpy.Parameter(
            displayName=u'模式', name='mode', datatype='GPString',
            parameterType='Required', direction='Input')
        p_mode.filter.type = 'ValueList'
        p_mode.filter.list = [u'环绕一圈', u'环绕四分之三圈', u'飞向建筑（由远及近）',
                              u'四个标准机位（东南/西南/东北/西北）']
        p_mode.value = u'环绕一圈'

        p_radius = arcpy.Parameter(
            displayName=u'环绕半径（米）', name='radius', datatype='GPDouble',
            parameterType='Optional', direction='Input')
        p_radius.value = 190.0

        p_pitch = arcpy.Parameter(
            displayName=u'俯角（度，负值向下看）', name='pitch', datatype='GPDouble',
            parameterType='Optional', direction='Input')
        p_pitch.value = -26.0

        p_steps = arcpy.Parameter(
            displayName=u'步数（越大越平滑）', name='steps', datatype='GPLong',
            parameterType='Optional', direction='Input')
        p_steps.value = 72

        return [p_mode, p_radius, p_pitch, p_steps]

    def execute(self, parameters, messages):
        mode = parameters[0].valueAsText
        radius = parameters[1].value or 190.0
        pitch = parameters[2].value or -26.0
        steps = int(parameters[3].value or 72)

        aprx = arcpy.mp.ArcGISProject('CURRENT')
        view = _view(aprx)
        if view is None:
            raise arcpy.ExecuteError(
                u'请先切换到「场景」三维视图，再运行环绕巡览。')

        cam = view.camera
        center_x, center_y = ANCHOR_X, ANCHOR_Y
        cam.z = ANCHOR_Z + 60.0
        view.camera = cam
        view.refresh()

        def place(hdg, rad, pit, z_off=60.0):
            c = view.camera
            c.X = center_x + rad * math.sin(math.radians(hdg))
            c.Y = center_y + rad * math.cos(math.radians(hdg))
            c.Z = ANCHOR_Z + z_off
            c.heading = hdg
            c.pitch = pit
            view.camera = c
            try:
                view.refresh()
            except Exception:
                pass

        if mode.startswith(u'环绕一圈') or mode.startswith(u'环绕四分之三'):
            total = 360.0 if mode.startswith(u'环绕一圈') else 270.0
            arcpy.SetProgressor('step', u'环绕巡览中…', 0, steps, 1)
            for i in range(steps + 1):
                hdg = total * i / float(steps)
                place(hdg, radius, pitch)
                arcpy.SetProgressorPosition(i)
                messages.addMessage(u'方位角 %.0f°' % hdg)
            arcpy.ResetProgressor()

        elif mode.startswith(u'飞向'):
            arcpy.SetProgressor('step', u'飞向建筑…', 0, 30, 1)
            for i in range(31):
                t = i / 30.0
                rad = radius * (1.0 - 0.82 * t)
                z_off = 90.0 * (1.0 - 0.62 * t)
                place(135.0, rad, -12.0 - 10.0 * t, z_off)
                arcpy.SetProgressorPosition(i)
            arcpy.ResetProgressor()

        else:
            for hdg in (135.0, 225.0, 45.0, 315.0):
                place(hdg, radius, pitch)
                time.sleep(0.6)
                messages.addMessage(u'机位 方位角 %.0f°' % hdg)

        messages.addMessage(u'巡览完成。')


# ---------------------------------------------------------------- 工具4 信息

class InfoTool(object):
    def __init__(self):
        self.label = u'建筑信息'
        self.description = (u'先在地图上点选建筑（或选中白膜），再运行本工具，'
                            u'输出层数、高度、占地与中心坐标。')
        self.canRunInBackground = False

    def getParameterInfo(self):
        p_layer = arcpy.Parameter(
            displayName=u'图层（留空则用当前选中图层）', name='layer',
            datatype='GPFeatureLayer', parameterType='Optional', direction='Input')

        p_out = arcpy.Parameter(
            displayName=u'输出信息', name='out', datatype='GPString',
            parameterType='Derived', direction='Output')

        return [p_layer, p_out]

    def execute(self, parameters, messages):
        aprx = arcpy.mp.ArcGISProject('CURRENT')
        scene = _scene(aprx)

        layers = []
        given = parameters[0].valueAsText
        if given:
            for l in scene.listLayers():
                try:
                    if l.name == given or str(getattr(l, 'dataSource', '')).endswith(given):
                        layers.append(l)
                except Exception:
                    continue
        if not layers:
            layers = [l for l in scene.listLayers() if l.isFeatureLayer]

        hit = False
        for l in layers:
            try:
                sel = l.getSelectionSet()
            except Exception:
                sel = None
            if not sel:
                continue
            hit = True
            messages.addMessage(u'—— 图层：%s ——' % l.name)
            flds = [f.name for f in arcpy.ListFields(l)]
            show = [f for f in flds
                    if f in ('C3D_NAME', 'C3D_CAT', 'C3D_FLOORS', 'C3D_HEIGHT',
                             'C3D_CODE', 'ESRI3DO_OX', 'ESRI3DO_OY', 'ESRI3DO_OZ',
                             'OBJECTID')]
            if not show:
                show = ['OBJECTID']
            with arcpy.da.SearchCursor(l, show) as cur:
                for row in cur:
                    for k, v in zip(show, row):
                        messages.addMessage(u'  %-12s : %s' % (k, v))

            # 计算选中要素的地理范围
            try:
                g = l.getExtent(True)
                messages.addMessage(
                    u'  范围 X[%.2f, %.2f]  Y[%.2f, %.2f]  占地 %.1f × %.1f m'
                    % (g.XMin, g.XMax, g.YMin, g.YMax,
                       g.XMax - g.XMin, g.YMax - g.YMin))
                messages.addMessage(
                    u'  中心 经度方向 %.3f  纬度方向 %.3f（WKID %d）'
                    % ((g.XMin + g.XMax) / 2.0, (g.YMin + g.YMax) / 2.0,
                       g.spatialReference.factoryCode))
            except Exception:
                pass

        if not hit:
            messages.addWarningMessage(
                u'当前没有选中任何建筑。请先用「选择」工具在地图上点一下建筑，再运行。')
