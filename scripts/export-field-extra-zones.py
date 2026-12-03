"""Export ALL remaining official Blue Archive exploration maps beyond Field_833:
  - Field_843 (Code: BOX Millennium Expo, 11 zones: Zone01..Zone11) -> Seia (seia)
  - Field_Ex2 (EX2 Investigation, 5 zones: Zone01..Zone05) -> Niko (np0283)
Plus 8 empty interactive prop GLBs:
  - field_843_mic.glb, field_843_cabinet.glb, field_843_gymball.glb, field_843_riosbot.glb,
    field_843_vending01.glb, field_843_vending02.glb
  - field_ex2_bench.glb, field_ex2_cat.glb
And writes src/field-stages-extra.json (merged by src/field-stages.ts, cafe-presets.json, furniture/catalog.json).
"""
import copy
import glob
import io
import json
import math
import pathlib
import sys
import numpy as np
from PIL import Image
import texture2ddecoder
import UnityPy
from UnityPy.classes import PPtr
from UnityPy.export.MeshExporter import MeshHandler

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, compact

EXTRA_ZONES = [
    # ===================== Field_843 (Seia · 4th Anniv Code: BOX) =====================
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone01',
        'cab': 'CAB-9a7935a6c65d64dff5c17c95579f1531',
        'presetId': 'official-field843-zone01',
        'stageId': 'field_843_zone01_stage',
        'name': '探索地图：真理部活动室（话筒）',
        'stageName': '真理部活动室（探索场景）',
        'defaultActor': 'seia',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'skipSubtrees': {'Prop_Field_843_Zone01_Mic'},
        'props': [
            {
                'base': 'field_mic',
                'empty': 'field_mic',
                'label': '演讲话筒',
                'actor': 'seia',
                'u_pos': (-8.237, -1.338),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.72),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_mic_start', 'ing': 'field_mic_ing', 'end': 'field_mic_end'},
            },
        ],
        'inspectHints': [
            ('book', '资料书堆', '研讨会留下的会议资料，堆得整整齐齐。'),
            ('chair', '会议椅', '千禧年的准备室还是这么简洁规整。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone02',
        'cab': 'CAB-c6046dc004b20d6f95a4d79be19260f3',
        'presetId': 'official-field843-zone02',
        'stageId': 'field_843_zone02_stage',
        'name': '探索地图：千禧年地下安保通道',
        'stageName': '千禧年地下安保通道（探索场景）',
        'defaultActor': 'seia',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'cropBox': (-12.5, 12.5, -13.5, 13.5),
        'walkBoundsOverride': {'minX': -2.65, 'maxX': 0.75, 'minZ': -8.40, 'maxZ': 11.40},
        'inspectHints': [
            ('ruinedschool', '旧校舍遗迹', '这里已经很久没人来过了，小心脚下。'),
            ('bin', '旧储物箱', '箱子里似乎还残留着以前的实验器材。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone03',
        'cab': 'CAB-1070b3b1c3b6ebd0b756525659490a96',
        'presetId': 'official-field843-zone03',
        'stageId': 'field_843_zone03_stage',
        'name': '探索地图：千禧年监控控制室',
        'stageName': '千禧年监控控制室（探索场景）',
        'defaultActor': 'seia',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'inspectHints': [
            ('gate', '安保闸门', '多重认证闸门，看来通往核心区域。'),
            ('door', '隔离门', '门禁系统正在稳定运转。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone04',
        'cab': 'CAB-811a0e3769f7ef0df3d7c4dc7c4baabc',
        'presetId': 'official-field843-zone04',
        'stageId': 'field_843_zone04_stage',
        'name': '探索地图：千禧年服务器机房',
        'stageName': '千禧年服务器机房（探索场景）',
        'defaultActor': 'seia',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_843_Zone04_bg'},
        'skipPrefix': ('Cloud',),
        'inspectHints': [
            ('sever', '主服务器阵列', '指示灯有节奏地闪烁着，海量数据正流经这里。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone05',
        'cab': 'CAB-2e0331f979565b4b23851b6b3fe957e4',
        'presetId': 'official-field843-zone05',
        'stageId': 'field_843_zone05_stage',
        'name': '探索地图：游戏开发部活动室（档案柜）',
        'stageName': '游戏开发部活动室（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'skipSubtrees': {'Prop_Field_843_Zone05_Cabinet'},
        'props': [
            {
                'base': 'field_cabinet',
                'empty': 'field_cabinet',
                'label': '档案铁柜',
                'actor': 'seia',
                'u_pos': (-7.194, 4.847),
                'yaw_deg': 90,
                'stand_offset': (0.0, 0.72),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_cabinet_start', 'ing': 'field_cabinet_ing', 'end': 'field_cabinet_end'},
            },
        ],
        'inspectHints': [
            ('gaming', '游戏开发机', '屏幕还亮着，看来部员们刚离开不久。'),
            ('cushion', '懒人坐垫', '色彩鲜艳的坐垫，意外地很舒服呢。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone06',
        'cab': 'CAB-7e29bb989288dd618545d30d12f454c4',
        'presetId': 'official-field843-zone06',
        'stageId': 'field_843_zone06_stage',
        'name': '探索地图：千禧年博览会科技展厅',
        'stageName': '千禧年博览会科技展厅（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'skipSubtrees': {'sb_01_destroyedhighway_p01_d'},
        'forceActiveNames': {'Prop_Field_843_06_wall_01_Wall'},
        'originOverride': (-2.5, 0.0, 16.0),
        'cropBox': (-12.5, 11.5, -13.5, 18.2),
        'strictCropProps': True,
        'inspectHints': [
            ('diorama', '微缩展台', '精巧的博览会微缩模型，细节十分考究。'),
            ('bookshelf', '展厅书架', '陈列着各社团的博览会介绍手册。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone07',
        'cab': 'CAB-c470b1dc20af755286698f6cc83cfe68',
        'presetId': 'official-field843-zone07',
        'stageId': 'field_843_zone07_stage',
        'name': '探索地图：千禧年中央广场（贩卖机）',
        'stageName': '千禧年中央广场（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_843_zone07_back'},
        'skipSubtrees': {'Prop_Field_843_Zone07_VendingMachine', 'Prop_Field_843_Zone07_VendingMachine_1', 'Prop_Field_843_Zone07_VendingMachine_2'},
        'originOverride': (-1.5, 0.0, -4.5),
        'cropBox': (-12.5, 12.5, -12.5, 12.5),
        'props': [
            {
                'base': 'field_vending01',
                'empty': 'field_vending01',
                'label': '博览会贩卖机 A',
                'actor': 'seia',
                'u_pos': (-3.68, -8.539),
                'yaw_deg': 161,
                'stand_offset': (0.25, 0.85),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_vending01_start', 'ing': 'field_vending01_ing', 'end': 'field_vending01_end'},
            },
            {
                'base': 'field_vending02',
                'empty': 'field_vending02',
                'label': '博览会贩卖机 B',
                'actor': 'seia',
                'u_pos': (-4.011, -7.251),
                'yaw_deg': 168,
                'stand_offset': (0.25, 0.85),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_vending02_start', 'ing': 'field_vending02_ing', 'end': 'field_vending02_end'},
            },
        ],
        'inspectHints': [
            ('bench', '广场长椅', '博览会广场的微风吹过来很惬意。'),
            ('flower', '广场花坛', '修剪得整整齐齐的迎宾花坛。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone08',
        'cab': 'CAB-c650aac88000758b2d75a374a4b415ad',
        'presetId': 'official-field843-zone08',
        'stageId': 'field_843_zone08_stage',
        'name': '探索地图：千禧年阶梯教室',
        'stageName': '千禧年阶梯教室（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_843_Zone11_BG_01', 'Field_843_Zone08_06_01', 'Field_843_Zone08_06_02', 'Field_843_Zone08_09'},
        'skipPrefix': ('Cloud',),
        'autoFloorY': True,
        'windowBackdrops': [
            {
                'textureName': 'field_843_zone08_06_out',
                'axis': 'x',
                'x': -4.16,
                'y0': 0.12,
                'y1': 4.35,
                'z0': -5.25,
                'z1': 5.95,
            },
        ],
        'inspectHints': [
            ('zone08_02', '高空观测台', '从这里可以俯瞰整个千禧年博览会园区。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone09',
        'cab': 'CAB-a1587317fc65aa9c6a1893dd61b37a9e',
        'presetId': 'official-field843-zone09',
        'stageId': 'field_843_zone09_stage',
        'name': '探索地图：千禧年博览会主中庭（莉音机器人）',
        'stageName': '千禧年博览会主中庭（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone09_bg_01', 'Filed_843_Zone09_cover', 'Filed_843_Zone09_window_01_temp', 'Text_01', 'Text_02'},
        'skipSubtrees': {'Prop_Field_843_Zone07_VendingMachine'},
        'originOverride': (0.0, 0.0, 12.0),
        'cropBox': (-13.5, 13.5, -14.5, 14.5),
        'windowBackdrops': [
            {
                'textureName': 'Field_843_Zone09_bg_01',
                'axis': 'z',
                'z': -13.52,
                'x0': -5.95,
                'x1': 6.12,
                'y0': 0.07,
                'y1': 5.27,
            },
        ],
        # Portal-occlude ONLY the 2 recessed doorway corridors sticking behind the left atrium wall
        # while keeping the entire 2F balcony floor (Y=2.19, X=[-8.80,-6.55]) solid and visible!
        'portalCorridors': {
            'rules': [
                {'mesh': 'Filed_843_Zone09_wall_01_02', 'maxX': -6.62, 'maxY': 2.12},
                {'mesh': 'Filed_843_Zone09_wall_01_02', 'maxX': -8.82},
                {'mesh': 'Filed_843_Zone09_wall_01_04', 'maxX': -8.82, 'minY': 2.15},
            ],
            'holes': [
                {'x': -6.56, 'y0': 0.02, 'y1': 2.15, 'z0': -12.60, 'z1': -8.85},
                {'x': -6.56, 'y0': 0.02, 'y1': 2.15, 'z0': -0.62, 'z1': 2.69},
                {'x': -8.78, 'y0': 2.22, 'y1': 4.55, 'z0': -10.35, 'z1': -8.80},
                {'x': -8.78, 'y0': 2.22, 'y1': 4.55, 'z0': 1.18, 'z1': 2.74},
            ],
        },
        'props': [
            {
                'base': 'field_vending01',
                'empty': 'field_vending01',
                'label': '中庭贩卖机',
                'actor': 'seia',
                'u_pos': (-4.597, 20.008),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.85),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_vending01_start', 'ing': 'field_vending01_ing', 'end': 'field_vending01_end'},
            },
            {
                'base': 'field_riosbot',
                'empty': 'field_riosbot',
                'label': '莉音警备机器人',
                'actor': 'seia',
                'u_pos': (0.0, 14.5),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.90),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_riosbot_start', 'ing': 'field_riosbot_ing', 'end': 'field_riosbot_end'},
            },
        ],
        'inspectHints': [
            ('elevator', '观光电梯', '透明玻璃电梯正缓缓上下运行。'),
            ('display', '博览会导览屏', '屏幕上滚动播放着各场馆的日程安排。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone10',
        'cab': 'CAB-cdd3306ec52ad4f6fdcda372213c8732',
        'presetId': 'official-field843-zone10',
        'stageId': 'field_843_zone10_stage',
        'name': '探索地图：千禧年工程部机库（莉音机器人）',
        'stageName': '千禧年工程部机库（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'originOverride': (-2.0, 0.0, 10.0),
        'cropBox': (-13.5, 13.5, -14.0, 14.0),
        'windowBackdrops': [
            {
                'textureName': 'field_843_zone08_06_out',
                'axis': 'x',
                'x': -11.45,
                'y0': 3.55,
                'y1': 7.75,
                'z0': -11.25,
                'z1': 12.15,
            },
            {
                'textureName': 'field_843_zone08_06_out',
                'axis': 'z',
                'z': -11.95,
                'x0': -11.35,
                'x1': 10.35,
                'y0': 3.55,
                'y1': 7.75,
            },
        ],
        'props': [
            {
                'base': 'field_riosbot',
                'empty': 'field_riosbot',
                'label': '莉音巡逻机器人',
                'actor': 'seia',
                'u_pos': (-2.0, 10.0),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.90),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_riosbot_start', 'ing': 'field_riosbot_ing', 'end': 'field_riosbot_end'},
            },
        ],
        'inspectHints': [
            ('workbench', '工程部工作台', '摆满了工具和改造图纸，真是充满热情的社团呢。'),
            ('desk', '控制台', '监控着机库里各类实验装置的状态。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field843-_mxload-scenes',
        'zone': 'f843_zone11',
        'cab': 'CAB-62adcff98966b9f307803e18327d273f',
        'presetId': 'official-field843-zone11',
        'stageId': 'field_843_zone11_stage',
        'name': '探索地图：千禧年训练健身房（瑜伽球）',
        'stageName': '千禧年训练健身房（探索场景）',
        'defaultActor': 'seia',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_843_Zone11_BG_01'},
        'skipSubtrees': {'Prop_Field_843_Zone11_GymBall', 'Prop_Field_843_Zone07_VendingMachine'},
        'walkBoundsOverride': {'minX': -1.95, 'maxX': 2.95, 'minZ': -4.10, 'maxZ': 4.55},
        # Exact outward-slanted 4-corner glass curtain wall backdrops strictly behind outer struts
        # (outer struts at Y=0.12 sit at X=-3.86, leaning outward to X=-4.68 at Y=4.32; inward-facing single-sided)
        'windowBackdrops': [
            {
                'textureName': 'field_843_zone08_06_out',
                'corners': [
                    [-3.88, 0.12, -5.66],
                    [-3.88, 0.12, 5.38],
                    [-4.70, 4.32, 5.38],
                    [-4.70, 4.32, -5.86],
                ],
                'normal': [1.0, 0.0, 0.0],
            },
            {
                'textureName': 'field_843_zone08_06_out',
                'corners': [
                    [-3.88, 0.12, -5.66],
                    [3.38, 0.12, -5.66],
                    [3.38, 4.32, -5.86],
                    [-4.70, 4.32, -5.86],
                ],
                'normal': [0.0, 0.0, 1.0],
            },
        ],
        'extraObstacles': [
            {'id': 'gym_benchpress', 'minX': -1.15, 'maxX': 0.25, 'minZ': -4.85, 'maxZ': 1.48},
            {'id': 'gym_vending', 'minX': 1.90, 'maxX': 3.15, 'minZ': -4.55, 'maxZ': -3.55},
        ],
        'props': [
            {
                'base': 'field_gymball',
                'empty': 'field_gymball',
                'label': '训练瑜伽球',
                'actor': 'seia',
                'u_pos': (11.555, 0.092),
                'yaw_deg': 0,
                'stand_offset': (-0.65, 0.45),
                'stand_yaw': 0.0,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_gymball_start', 'ing': 'field_gymball_ing', 'end': 'field_gymball_end'},
            },
            {
                'base': 'field_vending02',
                'empty': 'field_vending02',
                'label': '健身房饮料机',
                'actor': 'seia',
                'u_pos': (11.724, 8.03),
                'yaw_deg': 90,
                'stand_offset': (-0.95, 0.0),
                'stand_yaw': math.pi / 2,
                'exit_yaw': -math.pi / 2,
                'sequence': {'start': 'field_vending02_start', 'ing': 'field_vending02_ing', 'end': 'field_vending02_end'},
            },
        ],
        'inspectHints': [
            ('treadmill', '跑步机', '训练部专门调校过的最新型号跑步机。'),
            ('inbody', '体测仪', '还是不要轻易站上去测数据比较好…'),
        ],
    },

    # ===================== Field_Ex2 (Niko · np0283 Exploration) =====================
    {
        'bundleKey': 'artlevel-field_ex2-_mxload-scenes',
        'zone': 'fex2_zone01',
        'cab': 'CAB-1a5f0329325eb3f364a56089064cf102',
        'presetId': 'official-fieldex2-zone01',
        'stageId': 'field_ex2_zone01_stage',
        'name': '探索地图：特别调查据点（室内）',
        'stageName': '特别调查据点（探索场景）',
        'defaultActor': 'np0283',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'inspectHints': [
            ('cabinet', '调查档案柜', '整整齐齐收录着行动记录和联络资料。'),
            ('book', '调查笔记', '桌上摊开的笔记里标记了不少线索。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field_ex2-_mxload-scenes',
        'zone': 'fex2_zone02',
        'cab': 'CAB-a97ce9ccc3a44ee2454f3f2771ce8d40',
        'presetId': 'official-fieldex2-zone02',
        'stageId': 'field_ex2_zone02_stage',
        'name': '探索地图：港湾渔港码头 · 白天（长椅 & 小猫）',
        'stageName': '港湾渔港码头 · 白天（探索场景）',
        'defaultActor': 'np0283',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06', 'field_ex2_zone02_floor02'},
        'skipSubtrees': {'Prop_Field_Ex2_Zone02_bench_All'},
        'originOverride': (0.0, 0.0, -1.0),
        'cropBox': (-12.5, 19.5, -10.5, 13.8),
        'strictCropProps': True,
        'walkBoundsOverride': {'minX': -11.2, 'maxX': 2.85, 'minZ': -9.2, 'maxZ': 4.10},
        'extraObstacles': [
            {'id': 'harbor_streetlamp', 'minX': -2.25, 'maxX': -1.45, 'minZ': 0.15, 'maxZ': 0.85},
            {'id': 'harbor_bench', 'minX': -1.35, 'maxX': -0.15, 'minZ': 0.10, 'maxZ': 0.90},
        ],
        'harborWater': {
            'y': -2.89,
            'skirtBottom': -3.95,
            'x0': -12.30, 'x1': 19.20,
            'z0': -6.20, 'z1': 13.8,
            'color': [0.09, 0.50, 0.84, 1.0],
            'foamColor': [0.58, 0.86, 0.99],
            'skirtColor': [0.05, 0.30, 0.56, 1.0],
            'shader': {
                'deepColor': [0.06, 0.37, 0.72],
                'shallowColor': [0.16, 0.62, 0.90],
                'foamColor': [0.68, 0.90, 1.00],
                'sparkleColor': [0.52, 0.78, 0.95],
                'speed': 0.55,
            },
        },
        'props': [
            {
                'base': 'field_bench',
                'empty': 'field_bench',
                'label': '海滨长椅',
                'actor': 'np0283',
                'u_pos': (-0.77, -1.498),
                'yaw_deg': 270,
                'stand_offset': (0.0, 0.85),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_bench_start', 'ing': 'field_bench_ing', 'end': 'field_bench_end'},
            },
            {
                'base': 'field_cat',
                'empty': 'field_ex2_cat',
                'label': '港湾小猫',
                'actor': 'np0283',
                'u_pos': (2.28, -0.95),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.75),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_cat_start', 'ing': 'field_cat_ing', 'end': 'field_cat_end'},
            },
        ],
        'inspectHints': [
            ('forklift', '港口叉车', '海滨商街旁停放着装卸货物用的叉车。'),
            ('water', '港湾海面', '白天的海面波光粼粼，海风也很舒服。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field_ex2-_mxload-scenes',
        'zone': 'fex2_zone03',
        'cab': 'CAB-2c76065be034ef8d8773330e2e17d016',
        'presetId': 'official-fieldex2-zone03',
        'stageId': 'field_ex2_zone03_stage',
        'name': '探索地图：港湾渔港码头 · 夜晚（长椅 & 小猫）',
        'stageName': '港湾渔港码头 · 夜晚（探索场景）',
        'defaultActor': 'np0283',
        'lightingPreset': 'night',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06', 'field_ex2_zone02_floor02'},
        'skipPrefix': ('fog_',),
        'skipSubtrees': {'Prop_Field_Ex2_Zone02_bench_All'},
        'originOverride': (0.0, 0.0, -1.0),
        'cropBox': (-12.5, 19.5, -10.5, 13.8),
        'strictCropProps': True,
        'walkBoundsOverride': {'minX': -11.2, 'maxX': 2.85, 'minZ': -9.2, 'maxZ': 4.10},
        'extraObstacles': [
            {'id': 'harbor_streetlamp', 'minX': -2.25, 'maxX': -1.45, 'minZ': 0.15, 'maxZ': 0.85},
            {'id': 'harbor_bench', 'minX': -1.35, 'maxX': -0.15, 'minZ': 0.10, 'maxZ': 0.90},
        ],
        'harborWater': {
            'y': -2.89,
            'skirtBottom': -3.95,
            'x0': -12.30, 'x1': 19.20,
            'z0': -6.20, 'z1': 13.8,
            'color': [0.05, 0.16, 0.36, 1.0],
            'foamColor': [0.22, 0.44, 0.72],
            'skirtColor': [0.03, 0.09, 0.22, 1.0],
            'shader': {
                'deepColor': [0.03, 0.11, 0.26],
                'shallowColor': [0.08, 0.22, 0.44],
                'foamColor': [0.28, 0.48, 0.74],
                'sparkleColor': [0.30, 0.52, 0.82],
                'speed': 0.42,
            },
        },
        'lampGlows': [
            {'pos': (-2.70, 3.04, 0.48), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-0.98, 3.04, 0.48), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-1.84, 0.04, 0.48), 'radius': 2.20, 'color': (0.55, 0.78, 1.0), 'alpha': 0.24, 'flat': True},
        ],
        'rawLampGlows': [
            # Remaining 4 harbor streetlamps (8 bulbs + 4 ground light pools) from official Field_Ex2_Zone03
            {'pos': (-13.37, 3.04, 0.46), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-15.41, 3.04, 0.46), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-14.39, 0.04, 0.46), 'radius': 2.20, 'color': (0.55, 0.78, 1.0), 'alpha': 0.24, 'flat': True},
            {'pos': (-25.38, 3.04, 0.46), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-27.42, 3.04, 0.46), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-26.40, 0.04, 0.46), 'radius': 2.20, 'color': (0.55, 0.78, 1.0), 'alpha': 0.24, 'flat': True},
            {'pos': (-36.79, 3.04, 0.47), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-38.83, 3.04, 0.47), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-37.81, 0.04, 0.47), 'radius': 2.20, 'color': (0.55, 0.78, 1.0), 'alpha': 0.24, 'flat': True},
            {'pos': (-24.52, 3.04, -17.51), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-24.48, 3.04, -19.55), 'radius': 1.25, 'color': (0.72, 0.88, 1.0), 'alpha': 0.58},
            {'pos': (-24.50, 0.04, -18.53), 'radius': 2.20, 'color': (0.55, 0.78, 1.0), 'alpha': 0.24, 'flat': True},
            # 2 Tall harbor floodlight towers (prop_standlight_01_night_glow_03/04)
            {'pos': (-42.75, 5.10, -22.12), 'radius': 2.15, 'color': (0.76, 0.90, 1.0), 'alpha': 0.65},
            {'pos': (-42.75, 0.05, -22.12), 'radius': 3.40, 'color': (0.55, 0.78, 1.0), 'alpha': 0.22, 'flat': True},
            {'pos': (-26.94, 5.04, -12.14), 'radius': 2.15, 'color': (0.76, 0.90, 1.0), 'alpha': 0.65},
            {'pos': (-26.94, 0.05, -12.14), 'radius': 3.40, 'color': (0.55, 0.78, 1.0), 'alpha': 0.22, 'flat': True},
            # 4 Warehouse exterior night lamps (building_01_night_light_05..08)
            {'pos': (-28.01, 3.01, -8.39), 'radius': 1.35, 'color': (1.0, 0.90, 0.68), 'alpha': 0.55},
            {'pos': (-27.92, 3.09, -1.77), 'radius': 1.35, 'color': (1.0, 0.90, 0.68), 'alpha': 0.55},
            {'pos': (-31.87, 3.50, -24.94), 'radius': 1.35, 'color': (1.0, 0.90, 0.68), 'alpha': 0.55},
            {'pos': (-39.07, 3.38, -25.02), 'radius': 1.35, 'color': (1.0, 0.90, 0.68), 'alpha': 0.55},
            # Harbor Lighthouse warm golden beacon (field_ex2_zone02_lighthouse_night_light_04/05)
            {'pos': (-15.45, 7.82, 18.76), 'radius': 2.60, 'color': (1.0, 0.92, 0.66), 'alpha': 0.78},
        ],
        'props': [
            {
                'base': 'field_bench',
                'empty': 'field_bench',
                'label': '夜景长椅',
                'actor': 'np0283',
                'u_pos': (-0.77, -1.498),
                'yaw_deg': 270,
                'stand_offset': (0.0, 0.85),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_bench_start', 'ing': 'field_bench_ing', 'end': 'field_bench_end'},
            },
            {
                'base': 'field_cat',
                'empty': 'field_ex2_cat',
                'label': '夜巡小猫',
                'actor': 'np0283',
                'u_pos': (2.28, -0.95),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.75),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {'start': 'field_cat_start', 'ing': 'field_cat_ing', 'end': 'field_cat_end'},
            },
        ],
        'inspectHints': [
            ('light', '海滨路灯', '夜色下的街灯亮起来了，巡逻时要多留意四周。'),
            ('water', '夜间港湾', '安静的夜海倒映着岸边的灯光。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field_ex2-_mxload-scenes',
        'zone': 'fex2_zone04',
        'cab': 'CAB-e21a26a910306261d93844153e9ab364',
        'presetId': 'official-fieldex2-zone04',
        'stageId': 'field_ex2_zone04_stage',
        'name': '探索地图：港湾物流仓库',
        'stageName': '港湾物流仓库（探索场景）',
        'defaultActor': 'np0283',
        'lightingPreset': 'night',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_ex2_zone04_skybox'},
        'originOverride': (1.0, 0.0, 22.0),
        'cropBox': (-12.5, 12.5, -13.5, 13.5),
        'walkBoundsOverride': {'minX': -4.45, 'maxX': 7.95, 'minZ': -12.70, 'maxZ': 12.70},
        'inspectHints': [
            ('crate', '码头货箱', '码放整齐的集装货箱，好像刚卸船不久。'),
            ('buoy', '港湾浮标', '海风里带着淡淡的咸味。'),
        ],
    },
    {
        'bundleKey': 'artlevel-field_ex2-_mxload-scenes',
        'zone': 'fex2_zone05',
        'cab': 'CAB-90c0c99b7d42006132e2799cfa92e43d',
        'presetId': 'official-fieldex2-zone05',
        'stageId': 'field_ex2_zone05_stage',
        'name': '探索地图：特别调查据点 · 夜间',
        'stageName': '特别调查据点 · 夜间（探索场景）',
        'defaultActor': 'np0283',
        'lightingPreset': 'night',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Field_843_Zone10_wall_06'},
        'lampGlows': [
            # Standing floor lamp (field_ex2_zone01_lamp_01 at X=[3.16,3.56], Y=[0,1.06], Z=[-0.72,-0.03])
            {'pos': (3.36, 0.94, -0.38), 'radius': 0.72, 'color': (1.0, 0.88, 0.62), 'alpha': 0.62},
            {'pos': (3.36, 0.025, -0.38), 'radius': 1.35, 'color': (1.0, 0.84, 0.52), 'alpha': 0.22, 'flat': True},
            # Two wall sconces (field_ex2_zone01_lamp_02 at X=[-0.23,-0.01] and [1.72,1.93], Y=[1.29,1.51], Z=[-1.82,-1.60])
            {'pos': (-0.12, 1.40, -1.66), 'radius': 0.62, 'color': (1.0, 0.88, 0.62), 'alpha': 0.58},
            {'pos': (1.82, 1.40, -1.66), 'radius': 0.62, 'color': (1.0, 0.88, 0.62), 'alpha': 0.58},
        ],
        'inspectHints': [
            ('cabinet', '夜间档案柜', '夜深了，再整理完最后一份简报就休息吧。'),
            ('book', '值班记录', '大家都平安归队了，真让人放心。'),
        ],
    },
]


def quat_to_mat3(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)


def world_matrix(tr):
    chain = []
    cur = tr
    while True:
        chain.append(cur)
        if cur.m_Father.path_id == 0:
            break
        cur = cur.m_Father.read()
    m = np.eye(4, dtype=np.float64)
    for t in reversed(chain):
        lp = np.array([t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z], dtype=np.float64)
        lr = (t.m_LocalRotation.x, t.m_LocalRotation.y, t.m_LocalRotation.z, t.m_LocalRotation.w)
        ls = np.array([t.m_LocalScale.x, t.m_LocalScale.y, t.m_LocalScale.z], dtype=np.float64)
        lm = np.eye(4, dtype=np.float64)
        lm[:3, :3] = quat_to_mat3(lr) * ls[None, :]
        lm[:3, 3] = lp
        m = m @ lm
    return m


def is_active_in_hierarchy(tr):
    cur = tr
    while True:
        if not cur.m_GameObject.read().m_IsActive:
            return False
        if cur.m_Father.path_id == 0:
            return True
        cur = cur.m_Father.read()


def ancestor_names(tr):
    names = []
    cur = tr
    while True:
        names.append(cur.m_GameObject.read().m_Name)
        if cur.m_Father.path_id == 0:
            break
        cur = cur.m_Father.read()
    return names


def decode_mesh(mesh_obj):
    m = mesh_obj.read()
    mh = MeshHandler(m)
    mh.process()
    if not mh.m_Vertices:
        return None, None, None, None, []
    raw_pos = np.array(mh.m_Vertices, dtype=np.float32)
    pos = raw_pos.reshape(-1, 3) if raw_pos.ndim == 1 else raw_pos[:, :3]
    vcount = len(pos)
    def to_vec(seq, dims):
        if not seq:
            return None
        a = np.array(seq, dtype=np.float32)
        if a.size == 0 or a.size % vcount != 0:
            return None
        c = a.size // vcount
        if c < dims:
            return None
        return a.reshape(vcount, c)[:, :dims]
    nrm = to_vec(mh.m_Normals, 3)
    uv0 = to_vec(mh.m_UV0, 2)
    uv1 = to_vec(mh.m_UV1, 2)
    submeshes = []
    for sm_tris in mh.get_triangles():
        if sm_tris:
            submeshes.append(np.array(sm_tris, dtype=np.uint32).reshape(-1))
        else:
            submeshes.append(np.empty(0, dtype=np.uint32))
    return pos, nrm, uv0, uv1, submeshes


def decode_bc6_lightmap(lm_tex, target_size=512):
    raw = lm_tex.get_image_data()
    if int(lm_tex.m_TextureFormat) == 24 and raw:
        dec = texture2ddecoder.decode_bc6(raw, lm_tex.m_Width, lm_tex.m_Height)
        bgra = np.frombuffer(dec, dtype=np.uint8).reshape(lm_tex.m_Height, lm_tex.m_Width, 4)
        lin = bgra[::-1, :, [2, 1, 0]].astype(np.float32) / 255.0
        lin_lifted = np.clip(0.32 + 0.85 * lin, 0.32, 1.0)
        srgb = np.clip(np.power(lin_lifted, 1.0 / 2.2) * 255.0, 0, 255).astype(np.uint8)
        pil = Image.fromarray(srgb, 'RGB')
    else:
        pil = lm_tex.image.convert('RGB')
    if target_size and (pil.width > target_size or pil.height > target_size):
        pil = pil.resize((target_size, target_size), Image.LANCZOS)
    return pil


def is_walkable_py(walk_bounds, obstacles, x, z, radius=0.22):
    if x < walk_bounds['minX'] or x > walk_bounds['maxX'] or z < walk_bounds['minZ'] or z > walk_bounds['maxZ']:
        return False
    for o in obstacles:
        if x >= o['minX'] - radius and x <= o['maxX'] + radius and z >= o['minZ'] - radius and z <= o['maxZ'] + radius:
            return False
    return True


def nearest_walkable_py(walk_bounds, obstacles, x, z, radius=0.22):
    cx = max(walk_bounds['minX'], min(walk_bounds['maxX'], x))
    cz = max(walk_bounds['minZ'], min(walk_bounds['maxZ'], z))
    if is_walkable_py(walk_bounds, obstacles, cx, cz, radius):
        return (round(cx, 3), round(cz, 3))
    for r in np.linspace(0.2, 5.0, 28):
        steps = max(16, int(r * 24))
        best = None
        for i in range(steps):
            a = (i / steps) * math.tau
            px = max(walk_bounds['minX'], min(walk_bounds['maxX'], cx + math.cos(a) * r))
            pz = max(walk_bounds['minZ'], min(walk_bounds['maxZ'], cz + math.sin(a) * r))
            if is_walkable_py(walk_bounds, obstacles, px, pz, radius):
                d = math.hypot(px - x, pz - z)
                if best is None or d < best[2]:
                    best = (px, pz, d)
        if best is not None:
            return (round(best[0], 3), round(best[1], 3))
    return (round(cx, 3), round(cz, 3))


def is_outline_name(name: str) -> bool:
    nl = name.lower()
    return nl.endswith('_ol') or '_ol_' in nl or nl.startswith('ol_')


def build_empty_prop_from_scene(src_glb: pathlib.Path, out_glb: pathlib.Path, label: str, preserve_anim: bool = False):
    doc, buf = load(src_glb)
    bin_buf = bytearray(buf)
    scene_roots = doc['scenes'][0]['nodes']
    furn_roots = [i for i in scene_roots if doc['nodes'][i].get('name', '').startswith('furniture_')]
    assert furn_roots, f'No furniture_* roots in {src_glb}'

    keep_nodes = []
    seen = set()
    def collect(ni):
        if ni in seen:
            return
        nd = doc['nodes'][ni]
        if nd.get('extras', {}).get('BA_cafeParticle') or nd.get('name', '').startswith('bedroom_fx'):
            return
        seen.add(ni)
        keep_nodes.append(ni)
        for ci in nd.get('children', []):
            collect(ci)
    for ri in furn_roots:
        collect(ri)

    node_map = {old: new for new, old in enumerate(keep_nodes)}
    new_nodes = []
    used_skins = {}
    used_meshes = {}
    for old_i in keep_nodes:
        n = copy.deepcopy(doc['nodes'][old_i])
        if 'children' in n:
            n['children'] = [node_map[c] for c in n['children'] if c in node_map]
        if 'skin' in n:
            os = n['skin']
            if os not in used_skins:
                used_skins[os] = len(used_skins)
            n['skin'] = used_skins[os]
        if 'mesh' in n:
            om = n['mesh']
            if om not in used_meshes:
                used_meshes[om] = len(used_meshes)
            n['mesh'] = used_meshes[om]
        new_nodes.append(n)

    new_skins = []
    for old_s in sorted(used_skins, key=lambda k: used_skins[k]):
        sk = copy.deepcopy(doc['skins'][old_s])
        sk['joints'] = [node_map[j] for j in sk['joints']]
        if 'skeleton' in sk and sk['skeleton'] in node_map:
            sk['skeleton'] = node_map[sk['skeleton']]
        else:
            sk.pop('skeleton', None)
        new_skins.append(sk)

    new_meshes = [copy.deepcopy(doc['meshes'][old_m]) for old_m in sorted(used_meshes, key=lambda k: used_meshes[k])]
    old_anims = copy.deepcopy(doc.get('animations', []))
    doc['nodes'] = new_nodes
    doc['skins'] = new_skins
    doc['meshes'] = new_meshes
    new_roots = [node_map[ri] for ri in furn_roots]
    doc['scenes'][0] = {'name': label, 'nodes': new_roots}

    kept_channels = []
    kept_samplers = []
    if preserve_anim and old_anims:
        src_anim = old_anims[0]
        sampler_map = {}
        for ch in src_anim.get('channels', []):
            old_ni = ch.get('target', {}).get('node')
            if old_ni in node_map:
                old_si = ch['sampler']
                if old_si not in sampler_map:
                    sampler_map[old_si] = len(kept_samplers)
                    kept_samplers.append(copy.deepcopy(src_anim['samplers'][old_si]))
                kept_channels.append({
                    'sampler': sampler_map[old_si],
                    'target': {'node': node_map[old_ni], 'path': ch['target']['path']},
                })

    if kept_channels:
        doc['animations'] = [{
            'name': 'idle',
            'samplers': kept_samplers,
            'channels': kept_channels,
        }]
    else:
        while len(bin_buf) % 4:
            bin_buf.append(0)
        t_bytes = np.array([0.0, 1.0], dtype=np.float32).tobytes()
        t_off = len(bin_buf)
        bin_buf.extend(t_bytes)
        t_bv = len(doc['bufferViews'])
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': t_off, 'byteLength': len(t_bytes)})
        t_acc = len(doc['accessors'])
        doc['accessors'].append({'bufferView': t_bv, 'componentType': 5126, 'count': 2, 'type': 'SCALAR', 'min': [0.0], 'max': [1.0]})

        r0 = doc['nodes'][new_roots[0]]
        tr0 = r0.get('translation', [0.0, 0.0, 0.0])
        v_bytes = np.array([tr0, tr0], dtype=np.float32).tobytes()
        v_off = len(bin_buf)
        bin_buf.extend(v_bytes)
        v_bv = len(doc['bufferViews'])
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': v_off, 'byteLength': len(v_bytes)})
        v_acc = len(doc['accessors'])
        doc['accessors'].append({'bufferView': v_bv, 'componentType': 5126, 'count': 2, 'type': 'VEC3'})

        doc['buffers'][0]['byteLength'] = len(bin_buf)
        doc['animations'] = [{
            'name': 'idle',
            'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': v_acc}],
            'channels': [{'sampler': 0, 'target': {'node': new_roots[0], 'path': 'translation'}}],
        }]
    save(out_glb, doc, compact(doc, bin_buf))
    print(f'Saved empty prop {out_glb.name} ({label}, anim_ch={len(kept_channels)}): {out_glb.stat().st_size/1024:.1f} KB')


def main():
    raw_only = '--raw-only' in sys.argv
    only_arg = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--only=')), '')
    only_zones = {z.strip() for z in only_arg.split(',') if z.strip()} if only_arg else set()
    sel = pathlib.Path('.assets/selected')
    bundles = sorted(set([
        *glob.glob(str(sel / 'field-scenes-artlevel-field843-_mxload-scenes-*.bundle')),
        *glob.glob(str(sel / 'field-scenes-artlevel-field_ex2-_mxload-scenes-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-field-scenes-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-field-cafe-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-obstacles-prop_seagull-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'field-fx-mat-_mxload-materials-*.bundle')),
        *glob.glob(str(sel / 'prologdepengroup-assets-_mx-scenes-_mxcommon-materials-_mxprolog-*.bundle')),
    ]))
    print(f'Loading {len(bundles)} Unity bundles... (raw_only={raw_only})')
    env = UnityPy.load(*bundles)

    def deref_pptr(owner_assets_file, raw_pptr):
        fid = raw_pptr.get('m_FileID', 0)
        pid = raw_pptr.get('m_PathID', 0)
        if not pid:
            return None
        return PPtr(m_FileID=fid, m_PathID=pid, assetsfile=owner_assets_file).deref()

    generated_stages = {}
    generated_presets = []
    raw_meta_updates = {}
    raw_catalog_entries = []

    raw_desc_map = {
        'field_843_zone02_stage': '恢复未裁切的完整千禧年博览会入口广场',
        'field_843_zone06_stage': '恢复未裁切的完整科技展厅与外围陈列物件',
        'field_843_zone07_stage': '恢复未裁切的完整地下安保通道',
        'field_843_zone09_stage': '恢复未裁切的完整博览会主中庭（保留原版走廊外墙）',
        'field_843_zone10_stage': '恢复未裁切的完整工程部机库',
        'field_ex2_zone02_stage': '恢复未裁切的完整渔港码头、灯塔与双渔船全貌',
        'field_ex2_zone03_stage': '恢复未裁切的完整夜间渔港码头、灯塔与双渔船全貌',
        'field_ex2_zone04_stage': '恢复未裁切的完整港湾集装箱堆场',
    }

    target_zones = [z for z in EXTRA_ZONES if z.get('cropBox')] if raw_only else EXTRA_ZONES
    if only_zones:
        target_zones = [z for z in target_zones if z['zone'] in only_zones or z['stageId'] in only_zones]
    for orig_zcfg in target_zones:
        zcfg = dict(orig_zcfg)
        orig_stage_id = zcfg['stageId']
        if raw_only:
            zcfg['stageId'] = orig_stage_id + '_raw'
            zcfg.pop('cropBox', None)
            zcfg.pop('strictCropProps', None)
            zcfg.pop('portalCorridors', None)
            sn = set(zcfg.get('skipNames', set()))
            # Keep giant 185m empty seabed void (field_ex2_zone02_floor02) hidden even in raw harbor view
            # and expand the animated ocean water basin to frame the full lighthouse, pier, buildings & ships!
            if 'harborWater' in zcfg:
                hw_raw = dict(zcfg['harborWater'])
                hw_raw['x0'] = -51.5
                hw_raw['x1'] = 27.5
                hw_raw['z0'] = -43.5
                hw_raw['z1'] = 28.5
                hw_raw['skirtBottom'] = -6.2
                hw_raw['uvTiles'] = 18
                zcfg['harborWater'] = hw_raw
            if zcfg.get('rawLampGlows'):
                zcfg['lampGlows'] = list(zcfg.get('lampGlows', [])) + list(zcfg['rawLampGlows'])
            zcfg['skipNames'] = sn
        bf = next(bf for k, bf in env.files.items() if zcfg['bundleKey'] in k)
        sf = bf.files[zcfg['cab']]
        mesh_decode_cache = {}
        skip_names = zcfg.get('skipNames', set())
        skip_subtrees = zcfg.get('skipSubtrees', set())
        skip_prefix = zcfg.get('skipPrefix', ())
        force_active = zcfg.get('forceActiveNames', set())
        strict_crop_props = bool(zcfg.get('strictCropProps', False))
        crop_box = zcfg.get('cropBox')

        # 1. Measure BoxColliders to find center (OX, OY, OZ) and obstacles
        raw_bcs = []
        for o in sf.objects.values():
            if o.type.name == 'BoxCollider':
                bc = o.read()
                go = bc.m_GameObject.read()
                tr = next(c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform')
                if not is_active_in_hierarchy(tr):
                    continue
                wm = world_matrix(tr)
                cx, cy, cz = bc.m_Center.x, bc.m_Center.y, bc.m_Center.z
                sx, sy, sz = bc.m_Size.x / 2, bc.m_Size.y / 2, bc.m_Size.z / 2
                corners = np.array([
                    [cx + dx * sx, cy + dy * sy, cz + dz * sz, 1.0]
                    for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)
                ])
                wpts = (corners @ wm.T)[:, :3]
                raw_bcs.append((go.m_Name, wpts.min(0), wpts.max(0)))

        floors = [(n, mn, mx) for n, mn, mx in raw_bcs if (mx[1] - mn[1]) < 1.5 and (mx[0] - mn[0]) > 2.5 and (mx[2] - mn[2]) > 2.5 and abs(mx[1]) < 1.5]
        if floors:
            fmin = np.min([x[1] for x in floors], axis=0)
            fmax = np.max([x[2] for x in floors], axis=0)
        elif raw_bcs:
            fmin = np.min([x[1] for x in raw_bcs], axis=0)
            fmax = np.max([x[2] for x in raw_bcs], axis=0)
        else:
            fmin = np.array([-5.0, 0.0, -5.0])
            fmax = np.array([5.0, 0.0, 5.0])

        if 'originOverride' in zcfg:
            OX, OY, OZ = zcfg['originOverride']
        else:
            OX = float((fmin[0] + fmax[0]) / 2.0)
            OY = float(fmin[1]) if zcfg.get('autoFloorY') and raw_bcs and fmin[1] > 0.35 else 0.0
            OZ = float((fmin[2] + fmax[2]) / 2.0)

        bin_buf = bytearray()
        buffer_views = []
        accessors = []
        images = []
        textures = []
        samplers = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}]
        materials = []
        meshes = []
        nodes = []

        def add_bytes(data: bytes, target=None):
            while len(bin_buf) % 4:
                bin_buf.append(0)
            off = len(bin_buf)
            bin_buf.extend(data)
            bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
            if target is not None:
                bv['target'] = target
            idx = len(buffer_views)
            buffer_views.append(bv)
            return idx

        def add_accessor(arr: np.ndarray, comp_type: int, acc_type: str, target=None, include_minmax=False):
            bv = add_bytes(arr.tobytes(), target)
            acc = {'bufferView': bv, 'componentType': comp_type, 'count': len(arr), 'type': acc_type}
            if include_minmax and len(arr):
                acc['min'] = arr.min(axis=0).astype(float).tolist()
                acc['max'] = arr.max(axis=0).astype(float).tolist()
            idx = len(accessors)
            accessors.append(acc)
            return idx

        lm_tex_indices = {}
        for o in sf.objects.values():
            if o.type.name == 'LightmapSettings':
                tt = o.read_typetree()
                for li, lm in enumerate(tt.get('m_Lightmaps', [])):
                    try:
                        lm_obj = deref_pptr(o.assets_file, lm['m_Lightmap'])
                        if lm_obj is None:
                            continue
                        lm_tex = lm_obj.read()
                        pil = decode_bc6_lightmap(lm_tex, target_size=512)
                        bio = io.BytesIO()
                        pil.save(bio, format='PNG', optimize=True)
                        bv = add_bytes(bio.getvalue())
                        img_idx = len(images)
                        images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': f'lm_{li}_{lm_tex.m_Name}'})
                        tex_idx = len(textures)
                        textures.append({'sampler': 0, 'source': img_idx, 'name': f'lm_{li}_{lm_tex.m_Name}'})
                        lm_tex_indices[li] = tex_idx
                    except Exception as e:
                        print(f'  [{zcfg["zone"]}] skip lm {li}: {e}')

        tex_cache = {}
        def add_texture_from_unity(tex_obj):
            tkey = (tex_obj.object_reader.assets_file.name, tex_obj.object_reader.path_id)
            if tkey in tex_cache:
                return tex_cache[tkey]
            img = tex_obj.image.convert('RGBA')
            # CRITICAL: Resize RGB and Alpha independently to avoid PIL premultiplying RGB by alpha=0!
            if img.width > 1024 or img.height > 1024:
                nw, nh = min(1024, img.width), min(1024, img.height)
                rgb = img.convert('RGB').resize((nw, nh), Image.LANCZOS)
                alpha = img.getchannel('A').resize((nw, nh), Image.LANCZOS)
                img = Image.merge('RGBA', (*rgb.split(), alpha))
            bio = io.BytesIO()
            img.save(bio, format='PNG', optimize=True)
            bv = add_bytes(bio.getvalue())
            img_idx = len(images)
            images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': tex_obj.m_Name})
            tex_idx = len(textures)
            textures.append({'sampler': 0, 'source': img_idx, 'name': tex_obj.m_Name})
            tex_cache[tkey] = tex_idx
            return tex_idx

        mat_cache = {}
        def get_material(mat_pptr, obj_name, lm_index=-1):
            if not mat_pptr.path_id:
                return None
            mo = mat_pptr.deref()
            lm_tid = lm_tex_indices.get(lm_index)
            obj_is_ol = is_outline_name(obj_name)
            key = (mo.assets_file.name, mo.path_id, lm_tid, obj_is_ol)
            if key in mat_cache:
                return mat_cache[key]
            tt = mo.read_typetree()
            mname = tt.get('m_Name', 'mat')
            nl = mname.lower()
            mat_is_ol = obj_is_ol or is_outline_name(mname)
            sp = tt.get('m_SavedProperties', {})
            tex_map = {k: v['m_Texture'] for k, v in sp.get('m_TexEnvs', []) if v['m_Texture']['m_PathID']}
            col_map = {k: [v['r'], v['g'], v['b'], v['a']] for k, v in sp.get('m_Colors', [])}
            flt_map = {k: v for k, v in sp.get('m_Floats', [])}
            kw = set(tt.get('m_ValidKeywords', []))

            tex_idx = None
            if not mat_is_ol:
                for tk in ('_MainTex', '_BaseMap', '_Texture'):
                    raw_tp = tex_map.get(tk)
                    if raw_tp:
                        try:
                            tobj = deref_pptr(mo.assets_file, raw_tp)
                            if tobj is not None:
                                tex_idx = add_texture_from_unity(tobj.read())
                        except Exception:
                            tex_idx = None
                        break

            c = col_map.get('_Color', col_map.get('_BaseColor', [1.0, 1.0, 1.0, 1.0]))
            is_hdr = max(c[0], c[1], c[2]) > 1.8
            base_col = [min(1.0, max(0.0, c[0])), min(1.0, max(0.0, c[1])), min(1.0, max(0.0, c[2])), min(1.0, max(0.0, c[3]))]
            extras = {}
            alpha_mode = 'OPAQUE'
            double_sided = (flt_map.get('_Cull', 2.0) == 0.0)

            src_b = flt_map.get('_SrcBlend', 1.0)
            dst_b = flt_map.get('_DstBlend', 0.0)
            zwrite_off = (flt_map.get('_ZWrite_Mode', 1.0) == 0.0) or (flt_map.get('_ZWrite', 1.0) == 0.0)
            is_fx_mat = nl.startswith('fx_mat_') or nl.startswith('fx_')
            is_cutout = bool(flt_map.get('_AlphaClip', 0.0) or flt_map.get('_AlphaClipEnable', 0.0) or '_ENV_CUTOUT_MODE' in kw or '_ALPHATEST_ON' in kw)
            is_blend = bool(
                (src_b == 5.0 and dst_b in (1.0, 10.0))
                or zwrite_off
                or is_fx_mat
                or base_col[3] < 0.92
                or '_ENV_ALPHA_MODE' in kw
                or 'alpha' in nl
                or '_ao' in nl
                or 'shining' in nl
                or 'glass' in nl
                or 'water' in nl
            )
            is_add = bool(
                (src_b in (1.0, 5.0) and dst_b == 1.0)
                or (is_fx_mat and (zwrite_off or base_col[3] < 0.5))
                or 'shining' in nl
                or ('light' in nl and is_blend)
            )

            if mat_is_ol:
                oc = col_map.get('_OutlineTint', col_map.get('_Color', [0.22, 0.20, 0.22, 1.0]))
                base_col = [min(1.0, oc[0]), min(1.0, oc[1]), min(1.0, oc[2]), 1.0]
                tex_idx = None
                extras['BA_fieldOutline'] = True
            elif is_add:
                alpha_mode = 'BLEND'
                double_sided = True
                base_col[3] = 0.22 if base_col[3] < 0.05 else min(0.45, base_col[3])
                extras['BA_additive'] = True
                extras['BA_depthWrite'] = False
                extras['BA_fieldEmissive'] = True
            elif is_hdr or 'light' in nl or 'glow' in nl or 'emiss' in nl or nl.endswith('_emi') or nl.endswith('_emi+') or 'display' in nl or 'hologram' in nl:
                # Only use _EmissionTex on dedicated night-bulb submeshes (_emi / _emi+) or when _MainTex is absent;
                # NEVER overwrite _MainTex on structural atlases like field_843_zone02_atlas_emission_blue!
                if (tex_idx is None or nl.endswith('_emi') or nl.endswith('_emi+')) and '_EmissionTex' in tex_map:
                    try:
                        eobj = deref_pptr(mo.assets_file, tex_map['_EmissionTex'])
                        if eobj is not None:
                            tex_idx = add_texture_from_unity(eobj.read())
                    except Exception:
                        pass
                if max(c[0], c[1], c[2]) > 1.0:
                    m_c = max(c[0], c[1], c[2])
                    base_col = [min(1.0, c[0] / m_c), min(1.0, c[1] / m_c), min(1.0, c[2] / m_c), base_col[3]]
                if is_blend:
                    alpha_mode = 'BLEND'
                    base_col[3] = min(0.45, max(0.12, base_col[3]))
                    extras['BA_depthWrite'] = False
                double_sided = True
                extras['BA_fieldEmissive'] = True
            elif is_cutout:
                alpha_mode = 'MASK'
                double_sided = True
                if lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}
            elif is_blend:
                alpha_mode = 'BLEND'
                extras['BA_depthWrite'] = False
                if '_ao' in nl:
                    extras['BA_fieldOutline'] = True
                elif lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}
            else:
                if lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}

            pbr = {
                'baseColorFactor': [round(float(x), 4) for x in base_col],
                'metallicFactor': 0.0,
                'roughnessFactor': 1.0,
            }
            if tex_idx is not None:
                pbr['baseColorTexture'] = {'index': tex_idx}

            mat = {
                'name': f'{mname}__lm{lm_index}' if ('BA_fieldLightmap' in extras) else mname,
                'pbrMetallicRoughness': pbr,
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': alpha_mode,
                'doubleSided': double_sided,
            }
            if alpha_mode == 'MASK':
                mat['alphaCutoff'] = float(flt_map.get('_Cutoff', 0.5))
            if extras:
                mat['extras'] = extras
            midx = len(materials)
            materials.append(mat)
            mat_cache[key] = midx
            return midx

        root_children = []
        exported_count = 0
        total_tris = 0
        overall_min = np.array([1e9, 1e9, 1e9])
        overall_max = np.array([-1e9, -1e9, -1e9])
        floor_min = np.array([1e9, 1e9, 1e9])
        floor_max = np.array([-1e9, -1e9, -1e9])
        floor_mesh_hits = 0
        inspect_candidates = []
        portal_cfg = zcfg.get('portalCorridors')
        portal_rules = {}
        if portal_cfg:
            for r in portal_cfg['rules']:
                portal_rules.setdefault(r['mesh'], []).append(r)
        portal_mat_cache = {}
        portal_interior_prims = []

        def get_portal_material(base_midx):
            if base_midx in portal_mat_cache:
                return portal_mat_cache[base_midx]
            mcopy = copy.deepcopy(materials[base_midx])
            mcopy['name'] = mcopy['name'] + '__portal'
            ex = dict(mcopy.get('extras', {}))
            ex['BA_clipStencil'] = 7
            mcopy['extras'] = ex
            pidx = len(materials)
            materials.append(mcopy)
            portal_mat_cache[base_midx] = pidx
            return pidx

        for o in sf.objects.values():
            if o.type.name != 'GameObject':
                continue
            go = o.read()
            if go.m_Name in skip_names:
                continue
            is_forced = go.m_Name in force_active
            if not go.m_IsActive and not is_forced:
                continue
            if skip_prefix and any(go.m_Name.startswith(pf) for pf in skip_prefix):
                continue
            comps = {c.component.deref().type.name: c.component for c in go.m_Component}
            if 'MeshFilter' not in comps or 'MeshRenderer' not in comps:
                continue
            tr = comps['Transform'].read()
            if not is_forced and not is_active_in_hierarchy(tr):
                continue
            anc = ancestor_names(tr)
            if any(a in skip_subtrees for a in anc):
                continue
            if go.m_Layer == 9:
                continue

            mf = comps['MeshFilter'].read()
            mr = comps['MeshRenderer'].read()
            if not mr.m_Enabled or not mf.m_Mesh.path_id:
                continue
            try:
                mesh_obj = mf.m_Mesh.deref()
            except Exception:
                continue
            mkey = (mesh_obj.assets_file.name, mesh_obj.path_id)
            if mkey not in mesh_decode_cache:
                mesh_decode_cache[mkey] = decode_mesh(mesh_obj)
            pos, nrm, uv0, uv1, submeshes = mesh_decode_cache[mkey]
            if pos is None:
                continue

            sb = getattr(mr, 'm_StaticBatchInfo', None)
            is_batched = bool(sb and sb.subMeshCount > 0)
            wm = np.eye(4, dtype=np.float64) if is_batched else world_matrix(tr)
            sub_indices = list(range(sb.firstSubMesh, sb.firstSubMesh + sb.subMeshCount)) if is_batched else list(range(len(submeshes)))

            lm_idx = getattr(mr, 'm_LightmapIndex', 65535)
            lm_st = getattr(mr, 'm_LightmapTilingOffset', None)
            use_lm = (lm_idx in lm_tex_indices and uv1 is not None and lm_st is not None and not is_outline_name(go.m_Name))

            # Pre-compute whole-GameObject XZ bounds so strictCropProps never splits multi-submesh props
            if crop_box and strict_crop_props:
                cx0, cx1, cz0, cz1 = crop_box
                whole_min = np.array([1e9, 1e9, 1e9])
                whole_max = np.array([-1e9, -1e9, -1e9])
                for mat_slot, sm_i in enumerate(sub_indices):
                    if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                        continue
                    raw_idx = submeshes[sm_i]
                    if len(raw_idx) < 3:
                        continue
                    u = np.unique(raw_idx)
                    pw = (np.hstack([pos[u].astype(np.float64), np.ones((len(u), 1))]) @ wm.T)[:, :3]
                    pg = np.column_stack([pw[:, 0] - OX, pw[:, 1] - OY, OZ - pw[:, 2]])
                    whole_min = np.minimum(whole_min, pg.min(axis=0))
                    whole_max = np.maximum(whole_max, pg.max(axis=0))
                if whole_min[0] < 1e8:
                    is_giant_obj = (whole_max[0] - whole_min[0]) > 26 or (whole_max[2] - whole_min[2]) > 26
                    if not is_giant_obj:
                        if (whole_min[0] < cx0 - 0.35 or whole_max[0] > cx1 + 0.35 or
                            whole_min[2] < cz0 - 0.35 or whole_max[2] > cz1 + 0.35):
                            continue

            prims = []
            obj_min = np.array([1e9, 1e9, 1e9])
            obj_max = np.array([-1e9, -1e9, -1e9])
            prule = portal_rules.get(go.m_Name)
            for mat_slot, sm_i in enumerate(sub_indices):
                if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                    continue
                raw_idx = submeshes[sm_i]
                if len(raw_idx) < 3:
                    continue
                try:
                    midx = get_material(mr.m_Materials[mat_slot], go.m_Name, lm_index=lm_idx if use_lm else -1)
                except Exception:
                    continue
                if midx is None:
                    continue

                uniq, inv = np.unique(raw_idx, return_inverse=True)
                p_u = pos[uniq].astype(np.float64)
                p_h = np.hstack([p_u, np.ones((len(p_u), 1))])
                p_w = (p_h @ wm.T)[:, :3]
                p_g = np.empty_like(p_w, dtype=np.float32)
                p_g[:, 0] = p_w[:, 0] - OX
                p_g[:, 1] = p_w[:, 1] - OY
                p_g[:, 2] = OZ - p_w[:, 2]

                # Prevent Z-fighting on coplanar flat floor decals (papers, AO quads, floor lines, floor_01_display)
                nl_go = go.m_Name.lower()
                if (p_g[:, 1].max() - p_g[:, 1].min()) < 0.03 and -0.02 <= p_g[:, 1].max() <= 0.04:
                    if any(k in nl_go for k in ('_ao', 'paper_', 'floor_line_', 'floor_01_display')):
                        p_g[:, 1] += 0.009

                if crop_box:
                    cx0, cx1, cz0, cz1 = crop_box
                    if p_g[:, 0].max() < cx0 or p_g[:, 0].min() > cx1 or p_g[:, 2].max() < cz0 or p_g[:, 2].min() > cz1:
                        continue
                    is_giant_slab = (p_g[:, 0].max() - p_g[:, 0].min()) > 26 or (p_g[:, 2].max() - p_g[:, 2].min()) > 26
                    if is_giant_slab:
                        p_g[:, 0] = np.clip(p_g[:, 0], cx0, cx1)
                        p_g[:, 2] = np.clip(p_g[:, 2], cz0, cz1)
                    elif strict_crop_props:
                        if (p_g[:, 0].min() < cx0 - 0.35 or p_g[:, 0].max() > cx1 + 0.35 or
                            p_g[:, 2].min() < cz0 - 0.35 or p_g[:, 2].max() > cz1 + 0.35):
                            continue

                if nrm is not None:
                    n_u = nrm[uniq].astype(np.float64)
                    nm3 = np.linalg.inv(wm[:3, :3]).T if not is_batched else np.eye(3)
                    n_w = n_u @ nm3.T
                    n_len = np.linalg.norm(n_w, axis=1, keepdims=True)
                    n_w = np.divide(n_w, np.maximum(n_len, 1e-6))
                    n_g = np.empty_like(n_w, dtype=np.float32)
                    n_g[:, 0] = n_w[:, 0]
                    n_g[:, 1] = n_w[:, 1]
                    n_g[:, 2] = -n_w[:, 2]
                else:
                    n_g = None

                det = np.linalg.det(wm[:3, :3])
                tris = inv.astype(np.uint32).reshape(-1, 3)
                if det > 0:
                    tris = tris[:, [0, 2, 1]]

                t0_all = None
                if uv0 is not None:
                    t0_all = uv0[uniq].astype(np.float32).copy()
                    t0_all[:, 1] = 1.0 - t0_all[:, 1]
                t1_all = None
                if use_lm:
                    t1_all = uv1[uniq].astype(np.float32).copy()
                    if not is_batched:
                        t1_all[:, 0] = t1_all[:, 0] * lm_st.x + lm_st.z
                        t1_all[:, 1] = t1_all[:, 1] * lm_st.y + lm_st.w
                    t1_all[:, 1] = 1.0 - t1_all[:, 1]

                def emit_prim(sub_tris, mat_idx_use, update_bounds=True):
                    nonlocal obj_min, obj_max, overall_min, overall_max, total_tris
                    if len(sub_tris) == 0:
                        return None
                    sub_u, sub_inv = np.unique(sub_tris.reshape(-1), return_inverse=True)
                    sp_g = p_g[sub_u]
                    if update_bounds:
                        obj_min = np.minimum(obj_min, sp_g.min(axis=0))
                        obj_max = np.maximum(obj_max, sp_g.max(axis=0))
                        if not is_outline_name(go.m_Name) and 'bg' not in go.m_Name.lower() and 'sky' not in go.m_Name.lower():
                            overall_min = np.minimum(overall_min, sp_g.min(axis=0))
                            overall_max = np.maximum(overall_max, sp_g.max(axis=0))
                    total_tris += len(sub_tris)
                    attrs = {'POSITION': add_accessor(sp_g, 5126, 'VEC3', 34962, include_minmax=True)}
                    if n_g is not None:
                        attrs['NORMAL'] = add_accessor(n_g[sub_u], 5126, 'VEC3', 34962)
                    if t0_all is not None:
                        attrs['TEXCOORD_0'] = add_accessor(t0_all[sub_u], 5126, 'VEC2', 34962)
                    if t1_all is not None:
                        attrs['TEXCOORD_1'] = add_accessor(t1_all[sub_u], 5126, 'VEC2', 34962)
                    idx_f = sub_inv.astype(np.uint16 if len(sub_u) < 65535 else np.uint32)
                    idx_a = add_accessor(idx_f, 5123 if len(sub_u) < 65535 else 5125, 'SCALAR', 34963)
                    return {'attributes': attrs, 'indices': idx_a, 'material': mat_idx_use}

                if prule is not None:
                    tp = p_g[tris]
                    tcx = tp[:, :, 0].mean(axis=1)
                    tcy = tp[:, :, 1].mean(axis=1)
                    mask_portal = np.zeros(len(tris), dtype=bool)
                    for r in prule:
                        rm = tcx < r['maxX']
                        if 'maxY' in r:
                            rm &= (tcy <= r['maxY'])
                        if 'minY' in r:
                            rm &= (tcy >= r['minY'])
                        mask_portal |= rm
                    solid_tris = tris[~mask_portal]
                    port_tris = tris[mask_portal]
                    pr_s = emit_prim(solid_tris, midx, update_bounds=True)
                    if pr_s is not None:
                        prims.append(pr_s)
                    pr_p = emit_prim(port_tris, get_portal_material(midx), update_bounds=False)
                    if pr_p is not None:
                        portal_interior_prims.append(pr_p)
                else:
                    pr_s = emit_prim(tris, midx, update_bounds=True)
                    if pr_s is not None:
                        prims.append(pr_s)

            if prims:
                mesh_idx = len(meshes)
                meshes.append({'name': go.m_Name, 'primitives': prims})
                node_idx = len(nodes)
                nodes.append({'name': go.m_Name, 'mesh': mesh_idx})
                root_children.append(node_idx)
                exported_count += 1
                if not is_outline_name(go.m_Name):
                    inspect_candidates.append((go.m_Name, (obj_min + obj_max) / 2.0))
                    nl_f = go.m_Name.lower()
                    if (obj_min[1] < 0.35 and obj_max[1] > -0.25 and obj_max[1] < 1.8
                        and (obj_max[0] - obj_min[0]) > 1.2 and (obj_max[2] - obj_min[2]) > 1.2
                        and not any(k in nl_f for k in ('glow', 'sky', 'backdrop', 'water', 'plinth', 'cloud', '_ao', 'paper_', 'line_'))
                        and any(k in nl_f for k in ('floor', 'ground', 'tile', 'road', 'base', 'stage', 'room', 'corridor'))):
                        floor_min = np.minimum(floor_min, obj_min)
                        floor_max = np.maximum(floor_max, obj_max)
                        floor_mesh_hits += 1

        # Emit recessed portal corridors & doorway mask quads (e.g. Field_843_Zone09 2 protruding grey corridors)
        if portal_cfg and portal_interior_prims:
            pm_idx = len(meshes)
            meshes.append({'name': 'corridor_portal_interior', 'primitives': portal_interior_prims})
            pn_idx = len(nodes)
            nodes.append({'name': 'corridor_portal_interior', 'mesh': pm_idx})
            root_children.append(pn_idx)

            hole_mat_idx = len(materials)
            materials.append({
                'name': f'{zcfg["zone"]}_corridor_portal_mask',
                'pbrMetallicRoughness': {'baseColorFactor': [1.0, 1.0, 1.0, 1.0], 'metallicFactor': 0.0, 'roughnessFactor': 1.0},
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': False,
                'extras': {'BA_stencil': {'mode': 'mask', 'ref': 7, 'order': 1}},
            })
            for hi, hole in enumerate(portal_cfg.get('holes', [])):
                hx = float(hole['x'])
                hy0, hy1 = float(hole['y0']), float(hole['y1'])
                hz0, hz1 = float(hole['z0']), float(hole['z1'])
                # +X facing doorway quad so front-face culling passes when viewed from camera (+X, +Y, +Z)
                hverts = np.array([
                    [hx, hy0, hz1], [hx, hy0, hz0], [hx, hy1, hz0], [hx, hy1, hz1],
                ], dtype=np.float32)
                hnorms = np.array([[1, 0, 0]] * 4, dtype=np.float32)
                hidxs = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
                hm_idx = len(meshes)
                meshes.append({
                    'name': f'corridor_portal_hole_{hi}',
                    'primitives': [{
                        'attributes': {
                            'POSITION': add_accessor(hverts, 5126, 'VEC3', 34962, include_minmax=True),
                            'NORMAL': add_accessor(hnorms, 5126, 'VEC3', 34962),
                        },
                        'indices': add_accessor(hidxs, 5123, 'SCALAR', 34963),
                        'material': hole_mat_idx,
                    }],
                })
                hn_idx = len(nodes)
                nodes.append({'name': f'corridor_portal_hole_{hi}', 'mesh': hm_idx})
                root_children.append(hn_idx)

        # Optional exterior window backdrops clipped strictly to exact window frames (multi-wall & cross-CAB lookup)
        wbgs = zcfg.get('windowBackdrops') or ([zcfg['windowBackdrop']] if zcfg.get('windowBackdrop') else [])
        for wi, wbg in enumerate(wbgs):
            w_tex_idx = None
            target_mat_name = wbg['textureName']
            search_files = [sf] + [f for fn, f in bf.files.items() if fn != zcfg['cab'] and hasattr(f, 'objects')]
            for cand_sf in search_files:
                for o in cand_sf.objects.values():
                    if o.type.name == 'MeshRenderer':
                        mr = o.read()
                        for mp in mr.m_Materials:
                            if mp.path_id:
                                try:
                                    mo = mp.deref()
                                    tt = mo.read_typetree()
                                    if tt.get('m_Name', '') == target_mat_name:
                                        sp = tt.get('m_SavedProperties', {})
                                        for k, v in sp.get('m_TexEnvs', []):
                                            if k == '_MainTex' and v['m_Texture']['m_PathID']:
                                                tobj = deref_pptr(mo.assets_file, v['m_Texture'])
                                                if tobj is not None:
                                                    w_tex_idx = add_texture_from_unity(tobj.read())
                                except Exception:
                                    pass
                        if w_tex_idx is not None:
                            break
                if w_tex_idx is not None:
                    break
            if w_tex_idx is not None:
                if 'corners' in wbg:
                    verts = np.array(wbg['corners'], dtype=np.float32)
                    nvec = wbg.get('normal', [0.0, 0.0, 1.0])
                    norms = np.array([nvec] * 4, dtype=np.float32)
                else:
                    axis = wbg.get('axis', 'x')
                    wy0, wy1 = float(wbg['y0']), float(wbg['y1'])
                    if axis == 'z':
                        wz = float(wbg['z'])
                        wx0, wx1 = float(wbg['x0']), float(wbg['x1'])
                        verts = np.array([
                            [wx0, wy0, wz], [wx1, wy0, wz], [wx1, wy1, wz], [wx0, wy1, wz],
                        ], dtype=np.float32)
                        norms = np.array([[0, 0, 1]] * 4, dtype=np.float32)
                    else:
                        wx = float(wbg['x'])
                        wz0, wz1 = float(wbg['z0']), float(wbg['z1'])
                        verts = np.array([
                            [wx, wy0, wz0], [wx, wy0, wz1], [wx, wy1, wz1], [wx, wy1, wz0],
                        ], dtype=np.float32)
                        norms = np.array([[1, 0, 0]] * 4, dtype=np.float32)
                uvs = np.array([[0.05, 0.85], [0.95, 0.85], [0.95, 0.12], [0.05, 0.12]], dtype=np.float32)
                # Ensure front-face winding matches inward normal so single-sided backface culling never clips when orbiting behind walls!
                face_n = np.cross(verts[1] - verts[0], verts[2] - verts[0])
                inward_n = norms[0]
                idxs = np.array([0, 1, 2, 0, 2, 3] if np.dot(face_n, inward_n) >= 0 else [0, 2, 1, 0, 3, 2], dtype=np.uint16)
                wmat_idx = len(materials)
                materials.append({
                    'name': f'{zcfg["zone"]}_window_sky_{wi}',
                    'pbrMetallicRoughness': {
                        'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                        'baseColorTexture': {'index': w_tex_idx},
                        'metallicFactor': 0.0,
                        'roughnessFactor': 1.0,
                    },
                    'extensions': {'KHR_materials_unlit': {}},
                    'alphaMode': 'OPAQUE',
                    'doubleSided': False,
                    'extras': {'BA_fieldBackdrop': True, 'BA_fieldEmissive': True},
                })
                wm_idx = len(meshes)
                meshes.append({
                    'name': 'window_sky_backdrop',
                    'primitives': [{
                        'attributes': {
                            'POSITION': add_accessor(verts, 5126, 'VEC3', 34962, include_minmax=True),
                            'NORMAL': add_accessor(norms, 5126, 'VEC3', 34962),
                            'TEXCOORD_0': add_accessor(uvs, 5126, 'VEC2', 34962),
                        },
                        'indices': add_accessor(idxs, 5123, 'SCALAR', 34963),
                        'material': wmat_idx,
                    }],
                })
                wn_idx = len(nodes)
                nodes.append({'name': f'window_sky_backdrop_{wi}', 'mesh': wm_idx})
                root_children.append(wn_idx)

        # Optional harbor ocean block at exact official waterline (Field_Ex2_Zone02/Zone03)
        hw = zcfg.get('harborWater')
        if hw:
            res = 256
            yy, xx = np.mgrid[0:res, 0:res]
            u = xx / res * math.tau
            v = yy / res * math.tau
            wave = (np.sin(u * 4 + np.sin(v * 3) * 0.7) * 0.5 + np.cos(v * 5 + np.sin(u * 2) * 0.6) * 0.5) * 0.5 + 0.5
            sparkle = np.clip((wave - 0.76) * 4.2, 0.0, 1.0)
            sc = np.array(hw['color'][:3], dtype=np.float32)
            fc = np.array(hw['foamColor'], dtype=np.float32)
            rgb = np.clip(sc[None, None, :] * (0.88 + 0.22 * wave[:, :, None]) + (fc - sc)[None, None, :] * sparkle[:, :, None] * 0.65, 0.0, 1.0)
            alpha_val = float(hw['color'][3])
            alpha = np.full((res, res, 1), alpha_val, dtype=np.float32)
            rgba = np.clip(np.concatenate([rgb, alpha], axis=2) * 255.0, 0, 255).astype(np.uint8)
            bio = io.BytesIO()
            Image.fromarray(rgba, 'RGBA').save(bio, format='PNG', optimize=True)
            wbv = add_bytes(bio.getvalue())
            wimg = len(images)
            images.append({'bufferView': wbv, 'mimeType': 'image/png', 'name': f'{zcfg["zone"]}_harbor_water'})
            wtex = len(textures)
            textures.append({'sampler': 0, 'source': wimg, 'name': f'{zcfg["zone"]}_harbor_water'})

            wy = float(hw['y'])
            x0, x1, z0, z1 = float(hw['x0']), float(hw['x1']), float(hw['z0']), float(hw['z1'])
            verts = np.array([
                [x0, wy, z0], [x0, wy, z1], [x1, wy, z1], [x1, wy, z0],
            ], dtype=np.float32)
            norms = np.array([[0, 1, 0]] * 4, dtype=np.float32)
            uv_t = float(hw.get('uvTiles', 7))
            uvs = np.array([[0, 0], [0, uv_t], [uv_t, uv_t], [uv_t, 0]], dtype=np.float32)
            idxs = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
            is_opaque_water = alpha_val >= 0.99
            wmat_idx = len(materials)
            wmat_extras = {'BA_fieldEmissive': True} if is_opaque_water else {'BA_depthWrite': False, 'BA_fieldEmissive': True}
            if 'shader' in hw:
                wmat_extras['BA_harborWater'] = hw['shader']
            materials.append({
                'name': f'{zcfg["zone"]}_harbor_water',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                    'baseColorTexture': {'index': wtex},
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE' if is_opaque_water else 'BLEND',
                'doubleSided': True,
                'extras': wmat_extras,
            })
            wm_idx = len(meshes)
            meshes.append({
                'name': 'harbor_water_surface',
                'primitives': [{
                    'attributes': {
                        'POSITION': add_accessor(verts, 5126, 'VEC3', 34962, include_minmax=True),
                        'NORMAL': add_accessor(norms, 5126, 'VEC3', 34962),
                        'TEXCOORD_0': add_accessor(uvs, 5126, 'VEC2', 34962),
                    },
                    'indices': add_accessor(idxs, 5123, 'SCALAR', 34963),
                    'material': wmat_idx,
                }],
            })
            wn_idx = len(nodes)
            nodes.append({'name': 'harbor_water_surface', 'mesh': wm_idx})
            root_children.append(wn_idx)
            overall_min = np.minimum(overall_min, np.array([x0, wy, z0]))
            overall_max = np.maximum(overall_max, np.array([x1, wy, z1]))

            # Matching deep-water side skirt so the harbor reads as a clean 3D diorama ocean block (no seabed peeking!)
            if 'skirtBottom' in hw:
                sy0 = float(hw['skirtBottom'])
                sverts = np.array([
                    [x0, sy0, z1], [x1, sy0, z1], [x1, wy, z1], [x0, wy, z1],
                    [x1, sy0, z0], [x0, sy0, z0], [x0, wy, z0], [x1, wy, z0],
                    [x1, sy0, z1], [x1, sy0, z0], [x1, wy, z0], [x1, wy, z1],
                    [x0, sy0, z0], [x0, sy0, z1], [x0, wy, z1], [x0, wy, z0],
                ], dtype=np.float32)
                snorms = np.array([
                    *([[0, 0, 1]] * 4), *([[0, 0, -1]] * 4), *([[1, 0, 0]] * 4), *([[-1, 0, 0]] * 4),
                ], dtype=np.float32)
                sidxs = np.array([
                    0, 1, 2, 0, 2, 3,
                    4, 5, 6, 4, 6, 7,
                    8, 9, 10, 8, 10, 11,
                    12, 13, 14, 12, 14, 15,
                ], dtype=np.uint16)
                smat_idx = len(materials)
                materials.append({
                    'name': f'{zcfg["zone"]}_harbor_water_skirt',
                    'pbrMetallicRoughness': {
                        'baseColorFactor': hw.get('skirtColor', [0.04, 0.22, 0.45, 1.0]),
                        'metallicFactor': 0.0,
                        'roughnessFactor': 1.0,
                    },
                    'extensions': {'KHR_materials_unlit': {}},
                    'alphaMode': 'OPAQUE',
                    'doubleSided': False,
                    'extras': {'BA_fieldOutline': True},
                })
                sm_idx = len(meshes)
                meshes.append({
                    'name': 'plinth_skirt',
                    'primitives': [{
                        'attributes': {
                            'POSITION': add_accessor(sverts, 5126, 'VEC3', 34962, include_minmax=True),
                            'NORMAL': add_accessor(snorms, 5126, 'VEC3', 34962),
                        },
                        'indices': add_accessor(sidxs, 5123, 'SCALAR', 34963),
                        'material': smat_idx,
                    }],
                })
                sn_idx = len(nodes)
                nodes.append({'name': 'plinth_skirt', 'mesh': sm_idx})
                root_children.append(sn_idx)
                overall_min = np.minimum(overall_min, np.array([x0, sy0, z0]))

        # Optional night streetlamp Bloom halos & soft ground light pools (Field_Ex2_Zone03)
        for gi, lg in enumerate(zcfg.get('lampGlows', [])):
            res = 128
            yy, xx = np.mgrid[0:res, 0:res]
            dx = (xx - res / 2.0 + 0.5) / (res / 2.0)
            dy = (yy - res / 2.0 + 0.5) / (res / 2.0)
            r = np.sqrt(dx * dx + dy * dy)
            falloff = np.clip(np.exp(-r * r * 5.2) * np.clip(1.0 - r, 0.0, 1.0), 0.0, 1.0)
            col = np.array(lg['color'], dtype=np.float32)
            rgba = np.zeros((res, res, 4), dtype=np.uint8)
            rgba[:, :, 0] = np.clip(col[0] * 255.0, 0, 255).astype(np.uint8)
            rgba[:, :, 1] = np.clip(col[1] * 255.0, 0, 255).astype(np.uint8)
            rgba[:, :, 2] = np.clip(col[2] * 255.0, 0, 255).astype(np.uint8)
            rgba[:, :, 3] = np.clip(falloff * lg['alpha'] * 255.0, 0, 255).astype(np.uint8)
            bio = io.BytesIO()
            Image.fromarray(rgba, 'RGBA').save(bio, format='PNG', optimize=True)
            gbv = add_bytes(bio.getvalue())
            gimg = len(images)
            images.append({'bufferView': gbv, 'mimeType': 'image/png', 'name': f'{zcfg["zone"]}_lamp_glow_{gi}'})
            gtex = len(textures)
            textures.append({'sampler': 0, 'source': gimg, 'name': f'{zcfg["zone"]}_lamp_glow_{gi}'})
            rad = float(lg['radius'])
            px, py, pz = lg['pos']
            if lg.get('flat'):
                verts = np.array([
                    [px - rad, py, pz - rad], [px - rad, py, pz + rad], [px + rad, py, pz + rad], [px + rad, py, pz - rad],
                ], dtype=np.float32)
                norms = np.array([[0, 1, 0]] * 4, dtype=np.float32)
                n_extras = {}
            else:
                verts = np.array([
                    [-rad, -rad, 0.0], [rad, -rad, 0.0], [rad, rad, 0.0], [-rad, rad, 0.0],
                ], dtype=np.float32)
                norms = np.array([[0, 0, 1]] * 4, dtype=np.float32)
                n_extras = {'BA_fxBillboard': True}
            uvs = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], dtype=np.float32)
            idxs = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
            gmat_idx = len(materials)
            materials.append({
                'name': f'{zcfg["zone"]}_lamp_glow_{gi}',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                    'baseColorTexture': {'index': gtex},
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'BLEND',
                'doubleSided': True,
                'extras': {'BA_additive': True, 'BA_depthWrite': False, 'BA_fieldEmissive': True},
            })
            gm_idx = len(meshes)
            meshes.append({
                'name': f'streetlamp_glow_{gi}',
                'primitives': [{
                    'attributes': {
                        'POSITION': add_accessor(verts, 5126, 'VEC3', 34962, include_minmax=True),
                        'NORMAL': add_accessor(norms, 5126, 'VEC3', 34962),
                        'TEXCOORD_0': add_accessor(uvs, 5126, 'VEC2', 34962),
                    },
                    'indices': add_accessor(idxs, 5123, 'SCALAR', 34963),
                    'material': gmat_idx,
                }],
            })
            gn_idx = len(nodes)
            nd = {'name': f'streetlamp_glow_{gi}', 'mesh': gm_idx}
            if not lg.get('flat'):
                nd['translation'] = [float(px), float(py), float(pz)]
            if n_extras:
                nd['extras'] = n_extras
            nodes.append(nd)
            root_children.append(gn_idx)

        root_idx = len(nodes)
        nodes.append({'name': zcfg['stageId'], 'translation': [0.0, 0.0, 0.0], 'children': root_children})

        t_acc = add_accessor(np.array([0.0, 1.0], dtype=np.float32), 5126, 'SCALAR')
        tr_acc = add_accessor(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), 5126, 'VEC3')
        animations = [{
            'name': 'idle',
            'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': tr_acc}],
            'channels': [{'sampler': 0, 'target': {'node': root_idx, 'path': 'translation'}}],
        }]

        doc = {
            'asset': {'version': '2.0', 'generator': f'BA Desktop Pet Extra Field {zcfg["zone"]} Exporter'},
            'extensionsUsed': ['KHR_materials_unlit'],
            'scene': 0,
            'scenes': [{'name': zcfg['stageId'], 'nodes': [root_idx]}],
            'nodes': nodes,
            'meshes': meshes,
            'materials': materials,
            'textures': textures,
            'images': images,
            'samplers': samplers,
            'accessors': accessors,
            'bufferViews': buffer_views,
            'animations': animations,
            'buffers': [{'byteLength': len(bin_buf)}],
        }
        out_stage = pathlib.Path(f'furniture/models/{zcfg["stageId"]}.glb')
        save(out_stage, doc, bytes(bin_buf))

        # Walk bounds & obstacles (strictly clamped inside actual exported floor mesh!)
        if 'walkBoundsOverride' in zcfg:
            walk_bounds = dict(zcfg['walkBoundsOverride'])
        else:
            if crop_box:
                walk_bounds = {
                    'minX': round(crop_box[0] + 0.8, 2),
                    'maxX': round(crop_box[1] - 0.8, 2),
                    'minZ': round(crop_box[2] + 0.8, 2),
                    'maxZ': round(crop_box[3] - 0.8, 2),
                }
            else:
                walk_bounds = {
                    'minX': round(float(fmin[0] - OX) + 0.45, 2),
                    'maxX': round(float(fmax[0] - OX) - 0.45, 2),
                    'minZ': round(float(OZ - fmax[2]) + 0.45, 2),
                    'maxZ': round(float(OZ - fmin[2]) - 0.45, 2),
                }
            clamp_min = floor_min if floor_mesh_hits > 0 else overall_min
            clamp_max = floor_max if floor_mesh_hits > 0 else overall_max
            if clamp_min[0] < 1e8 and clamp_max[0] > -1e8:
                inset = 0.50
                walk_bounds['minX'] = round(max(walk_bounds['minX'], float(clamp_min[0]) + inset), 2)
                walk_bounds['maxX'] = round(min(walk_bounds['maxX'], float(clamp_max[0]) - inset), 2)
                walk_bounds['minZ'] = round(max(walk_bounds['minZ'], float(clamp_min[2]) + inset), 2)
                walk_bounds['maxZ'] = round(min(walk_bounds['maxZ'], float(clamp_max[2]) - inset), 2)

        obstacles = []
        for idx_bc, (bname, bmin, bmax) in enumerate(raw_bcs):
            if (bmax[1] - bmin[1]) < 1.5 and abs(bmax[1] - OY) < 1.2:
                continue
            gx0 = float(bmin[0] - OX)
            gx1 = float(bmax[0] - OX)
            gz0 = float(OZ - bmax[2])
            gz1 = float(OZ - bmin[2])
            w_span = walk_bounds['maxX'] - walk_bounds['minX']
            d_span = walk_bounds['maxZ'] - walk_bounds['minZ']
            if (gx1 - gx0) > w_span * 0.72 and (gz1 - gz0) < 1.4:
                if gz1 < 0:
                    walk_bounds['minZ'] = max(walk_bounds['minZ'], round(gz1 + 0.12, 2))
                elif gz0 > 0:
                    walk_bounds['maxZ'] = min(walk_bounds['maxZ'], round(gz0 - 0.12, 2))
                continue
            if (gz1 - gz0) > d_span * 0.72 and (gx1 - gx0) < 1.4:
                if gx1 < 0:
                    walk_bounds['minX'] = max(walk_bounds['minX'], round(gx1 + 0.12, 2))
                elif gx0 > 0:
                    walk_bounds['maxX'] = min(walk_bounds['maxX'], round(gx0 - 0.12, 2))
                continue
            if gx1 < walk_bounds['minX'] or gx0 > walk_bounds['maxX'] or gz1 < walk_bounds['minZ'] or gz0 > walk_bounds['maxZ']:
                continue
            obstacles.append({
                'id': f'{bname}_{idx_bc}',
                'minX': round(gx0, 2),
                'maxX': round(gx1, 2),
                'minZ': round(gz0, 2),
                'maxZ': round(gz1, 2),
            })

        obstacles.extend(zcfg.get('extraObstacles', []))

        if walk_bounds['maxX'] - walk_bounds['minX'] < 1.2:
            cx = (walk_bounds['minX'] + walk_bounds['maxX']) / 2
            walk_bounds['minX'] = round(cx - 1.5, 2)
            walk_bounds['maxX'] = round(cx + 1.5, 2)
        if walk_bounds['maxZ'] - walk_bounds['minZ'] < 1.2:
            cz = (walk_bounds['minZ'] + walk_bounds['maxZ']) / 2
            walk_bounds['minZ'] = round(cz - 1.5, 2)
            walk_bounds['maxZ'] = round(cz + 1.5, 2)

        prop_interactions = []
        preset_items = []
        for pdef in zcfg.get('props', []):
            ux, uz = pdef['u_pos']
            gx, gz = ux - OX, OZ - uz
            sx_raw = gx + pdef['stand_offset'][0]
            sz_raw = gz + pdef['stand_offset'][1]
            sx, sz = nearest_walkable_py(walk_bounds, obstacles, sx_raw, sz_raw)
            pi_entry = {
                'base': pdef['base'],
                'label': pdef['label'],
                'actor': pdef['actor'],
                'stand': {'x': sx, 'z': sz, 'yaw': round(pdef['stand_yaw'], 4)},
                'exitYaw': round(pdef['exit_yaw'], 4),
            }
            if 'sequence' in pdef:
                pi_entry['sequence'] = pdef['sequence']
            if 'poses' in pdef:
                pi_entry['poses'] = pdef['poses']
            prop_interactions.append(pi_entry)
            preset_items.append({
                'base': pdef['base'],
                'empty': pdef.get('empty', pdef['base']),
                'mount': 'floor',
                'x': round(gx / 0.6, 4),
                'z': round(gz / 0.6, 4),
                'height': 0.0,
                'yaw': pdef['yaw_deg'],
            })

        inspect_spots = []
        for hint_kw, label, line in zcfg.get('inspectHints', []):
            match = next((c for nm, c in inspect_candidates if hint_kw in nm.lower()), None)
            if match is None:
                continue
            tx, tz = float(match[0]), float(match[2])
            sx, sz = nearest_walkable_py(walk_bounds, obstacles, tx, tz)
            fy = math.atan2(tx - sx, tz - sz) if math.hypot(tx - sx, tz - sz) > 0.05 else 0.0
            inspect_spots.append({
                'id': f'{zcfg["zone"]}_{hint_kw}',
                'label': label,
                'x': round(tx, 2),
                'z': round(tz, 2),
                'radius': 0.85,
                'standX': sx,
                'standZ': sz,
                'faceYaw': round(fy, 3),
                'action': 'interact',
                'lines': [line],
            })

        sp_x, sp_z = nearest_walkable_py(walk_bounds, obstacles, 0.0, 0.0)
        # ALWAYS derive framingBounds from ACTUAL exported mesh bounds so NO floor corner or boat ever clips!
        fb_min = [round(float(overall_min[0]) - 0.15, 2), round(max(-4.2 if 'harborWater' in zcfg else -0.45, float(overall_min[1]) - 0.08), 2), round(float(overall_min[2]) - 0.15, 2)]
        fb_max = [round(float(overall_max[0]) + 0.15, 2), round(min(7.8, float(overall_max[1]) + 0.18), 2), round(float(overall_max[2]) + 0.15, 2)]
        full_fb_min = [fb_min[0], round(max(-4.2, float(overall_min[1]) - 0.10), 2), fb_min[2]]
        full_fb_max = [fb_max[0], round(float(overall_max[1]) + 0.35, 2), fb_max[2]]

        if raw_only:
            raw_fb_min = [round(float(overall_min[0]) - 0.15, 2), round(max(-5.0, float(overall_min[1]) - 0.10), 2), round(float(overall_min[2]) - 0.15, 2)]
            raw_fb_max = [round(float(overall_max[0]) + 0.15, 2), round(min(22.0, float(overall_max[1]) + 0.30), 2), round(float(overall_max[2]) + 0.15, 2)]
            raw_meta_updates[orig_stage_id] = {
                'rawModel': f'{zcfg["stageId"]}.glb',
                'rawFramingBounds': {'min': raw_fb_min, 'max': raw_fb_max},
                'rawDescription': raw_desc_map.get(orig_stage_id, '恢复未裁切的完整原版场景'),
            }
            raw_catalog_entries.append({
                'id': zcfg['stageId'],
                'name': zcfg['stageName'] + '（原版未处理）',
                'category': 'Special',
                'subCategory': 'FieldStage',
                'subCategoryLabel': '探索场景',
                'model': f'{zcfg["stageId"]}.glb',
                'clip': 'idle',
                'duration': 1.0,
                'yaw': 0,
                'sourceTimeline': zcfg['stageId'],
            })
            print(f'Saved RAW {out_stage.name}: objs={exported_count} tris={total_tris} bounds=X[{raw_fb_min[0]},{raw_fb_max[0]}] Z[{raw_fb_min[2]},{raw_fb_max[2]}] size={out_stage.stat().st_size/1024:.1f} KB')
            continue

        stage_entry = {
            'id': zcfg['stageId'],
            'name': zcfg['stageName'],
            'model': f'{zcfg["stageId"]}.glb',
            'defaultActor': zcfg['defaultActor'],
            'spawn': {'x': sp_x, 'z': sp_z, 'yaw': 0.0},
            'walkBounds': walk_bounds,
            'framingBounds': {'min': fb_min, 'max': fb_max},
            'obstacles': obstacles,
            'propInteractions': prop_interactions,
            'inspectSpots': inspect_spots,
        }
        if 'lightingPreset' in zcfg:
            stage_entry['lightingPreset'] = zcfg['lightingPreset']
        if full_fb_max[1] > fb_max[1] + 0.5 or full_fb_min[1] < fb_min[1] - 0.5:
            stage_entry['fullFramingBounds'] = {'min': full_fb_min, 'max': full_fb_max}
        generated_stages[zcfg['stageId']] = stage_entry

        w_cells = max(6, min(32, int(round((fb_max[0] - fb_min[0]) / 0.6))))
        d_cells = max(6, min(32, int(round((fb_max[2] - fb_min[2]) / 0.6))))
        generated_presets.append({
            'id': zcfg['presetId'],
            'name': zcfg['name'],
            'official': True,
            'width': w_cells,
            'depth': d_cells,
            'floor': '',
            'wall': '',
            'background': '',
            'fieldStage': zcfg['stageId'],
            'fieldControl': 'auto',
            'defaultMode': 'visit',
            'defaultVisitors': [zcfg['defaultActor']],
            'items': preset_items,
        })
        print(f'Saved {out_stage.name}: objs={exported_count} tris={total_tris} lms={len(lm_tex_indices)} '
              f'OY={OY:.2f} obs={len(obstacles)} props={len(prop_interactions)} size={out_stage.stat().st_size/1024:.1f} KB')

    if raw_only:
        out_meta = pathlib.Path('src/field-stages-extra.json')
        meta = json.loads(out_meta.read_text(encoding='utf8'))
        for sid, upd in raw_meta_updates.items():
            if sid in meta['stages']:
                meta['stages'][sid].update(upd)
        out_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf8')
        cat_path = pathlib.Path('furniture/catalog.json')
        cat_list = json.loads(cat_path.read_text(encoding='utf8'))
        new_ids = {e['id'] for e in raw_catalog_entries}
        cat_list = [it for it in cat_list if it.get('id') not in new_ids]
        cat_list.extend(raw_catalog_entries)
        cat_path.write_text(json.dumps(cat_list, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        print(f'Updated {out_meta} & {cat_path} with {len(raw_catalog_entries)} raw Extra Field stage(s).')
        return

    if not only_zones:
        # Export all 8 empty interactive prop GLBs for Seia (Field_843) & Niko (Field_Ex2)
        prop_specs = [
            ('characters/seia/field_mic_start.glb', 'furniture/models/field_843_mic.glb', 'Field843 Mic (empty)'),
            ('characters/seia/field_cabinet_start.glb', 'furniture/models/field_843_cabinet.glb', 'Field843 Cabinet (empty)'),
            ('characters/seia/field_gymball_start.glb', 'furniture/models/field_843_gymball.glb', 'Field843 GymBall (empty)'),
            ('characters/seia/field_riosbot_start.glb', 'furniture/models/field_843_riosbot.glb', 'Field843 RiosBot (empty)'),
            ('characters/seia/field_vending01_start.glb', 'furniture/models/field_843_vending01.glb', 'Field843 Vending01 (empty)'),
            ('characters/seia/field_vending02_start.glb', 'furniture/models/field_843_vending02.glb', 'Field843 Vending02 (empty)'),
            ('characters/np0283/field_bench_start.glb', 'furniture/models/field_ex2_bench.glb', 'FieldEx2 Bench (empty)'),
            ('characters/np0283/field_cat_ing.glb', 'furniture/models/field_ex2_cat.glb', 'FieldEx2 Cat (idle loop)', True),
        ]
        for spec in prop_specs:
            src, dst, lbl = spec[0], spec[1], spec[2]
            preserve = spec[3] if len(spec) > 3 else False
            build_empty_prop_from_scene(pathlib.Path(src), pathlib.Path(dst), lbl, preserve_anim=preserve)

    out_meta = pathlib.Path('src/field-stages-extra.json')
    prev_meta = json.loads(out_meta.read_text(encoding='utf8')) if out_meta.exists() else {'stages': {}, 'presets': []}
    merged_stages = dict(prev_meta.get('stages', {})) if only_zones else {}
    for sid, entry in generated_stages.items():
        old = prev_meta.get('stages', {}).get(sid, {})
        for rk in ('rawModel', 'rawFramingBounds', 'rawDescription'):
            if rk in old and rk not in entry:
                entry[rk] = old[rk]
        merged_stages[sid] = entry
    if only_zones:
        new_p_map = {p['id']: p for p in generated_presets}
        merged_presets = [new_p_map.get(p['id'], p) for p in prev_meta.get('presets', [])]
        existing_pids = {p['id'] for p in merged_presets}
        merged_presets.extend(p for p in generated_presets if p['id'] not in existing_pids)
    else:
        merged_presets = generated_presets
    out_meta.write_text(json.dumps({'stages': merged_stages, 'presets': merged_presets}, ensure_ascii=False, indent=2), encoding='utf8')
    print(f'Wrote {out_meta} ({len(merged_stages)} stages, {len(merged_presets)} presets)')


if __name__ == '__main__':
    main()
