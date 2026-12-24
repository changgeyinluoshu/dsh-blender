---
name: blender-3d-artist
description: Work like a senior 3D / technical artist in Blender through the blender_* tools (dsh-blender-studio MCP/DSH plugin). Use whenever the user asks to model, build a scene, refine a rough model, decimate, UV unwrap, or export a game-ready asset — covers reference breakdown, proportion/size tables, poly budgets, assembly order, detail cues, mesh QA, decimation, UV, roundtrip-verified export, and render-compare iteration.
---

# Blender 3D 美术经验（dsh-blender-studio）

把一位 3D 美术/技术美术的经验沉淀给 agent：不是「会调工具」，
而是**按什么顺序想、每步检查什么、什么叫成品**。
工具是 `blender_*`（DSH 插件或 MCP server，见仓库 README 与
`docs/multi-agent.md`）；具体配方在 `docs/recipes.md`。

## 总流程（任何建模任务都走这条线）

```
看参考/听需求 → 拆解+尺寸表+面数预算 → 大形拼装 → 装配对齐
→ 中形与细节 → 材质分层 → 渲染自检迭代 → QA 体检
→ 减面到预算 → UV 展开 → 枢轴/命名/集合整理
→ 导出（verify_roundtrip 回导验证）→ 交付说明
```

跳步是翻车主因：没定尺寸就拼、没 QA 就导出、减面后才发现
UV 全碎——每步的检查点都在下面。

## 1. 建模前：先拆解，再动手

- **看参考图四件事**：① 轮廓剪影（最远看先认出什么）；
  ② 比例关系（头身比、长宽高比、部件占比，用「几个头/几分之几」记）；
  ③ 材质分区（哪几块什么颜色/粗糙度/发光）；④ 光影氛围（光源方向、色温、雾）。
- **定尺寸表**：真实世界尺寸（米）。桌高 0.75、门高 2.1、列车宽 2.8——
  比例对了，细节少也像；比例错了，细节再多也假。
  把每个部件的长宽高与位置先列成表，再调工具。
- **定面数预算**（三角面，经验值，按项目调整）：

  | 用途 | 单件道具 | 角色/载具 | 场景 |
  | --- | --- | --- | --- |
  | 手游 | 300–2,000 | 3,000–15,000 | 50k–300k 可见面 |
  | 主机/PC 独立游戏 | 1,000–8,000 | 10k–60k | 300k–2M |
  | 影视/渲染图 | 不设硬上限 | — | 看渲染时间 |

  预算先行：拼装时就知道要不要细分，交付时 `blender_mesh_qa
  triangle_budget=…` 一查便知超没超。
- **选建模路线**：旋转体（花瓶/杯子/灯罩/轮毂）→ `blender_lathe`；
  弯曲件（管线/把手/绳索）→ `blender_create_curve`；
  箱体拼装（家具/建筑/载具）→ 基本体 + 布尔 + 倒角；
  重复件（花瓣/栏杆/轮辐/涵道叶片）→ `blender_array`；
  地形/植被/建筑群 → `blender_terrain/prop/scatter`。

## 2. 建模中：大形 → 中形 → 细节

1. **大形先行**：先用最少部件搭出剪影，渲染一张看比例。
   剪影不对，后面全是返工。
2. **装配对齐**：部件靠包围盒对齐而不是目测坐标——
   `blender_assemble action=align mode=on_top`（涵道坐上机身）、
   `mode=center axes=xz`（轮子对中）、`snap_to_ground`（贴地）。
3. **对称与阵列**：左右对称先建一半再镜像；重复结构一律阵列，
   不要手工摆 N 个（摆不齐、改不动）。
4. **倒角出精细感**：真实物体没有绝对锐边。可见棱边倒角
   2–10mm（BEVEL 修改器或 mesh_edit bevel），高光立刻有了层次；
   曲面件加 SUBSURF 前先卡线/加支撑边，否则形会塌。
5. **命名与组织**：部件名说人话（`Duct_L`、`Rotor_FL`），
   按集合归类（Body/Props/Vegetation/Lighting…）。
   交付时对方找得到、改得动，才叫成品。
6. **枢轴意识**：道具枢轴在底部中心（`blender_assemble
   action=pivot mode=bottom_center`），旋转件枢轴在转轴上，
   导出到引擎摆放才不飘。

## 3. 精细感从哪来（清单）

- **变化**：同类物件大小/色相/旋转各不相同（散布开 `vary_color`、逐件换 seed）；
- **细节件**：烟囱、窗框、台阶、把手、铆钉、色带——小件最显工；
- **材质分层**：主色 + 辅色 + 点缀色，粗糙度有对比（哑光墙 vs 亮面玻璃/金属）；
- **光影氛围**：一盏主光定方向、环境光定色调、雾定纵深（`blender_atmosphere`）；
- **地面承接**：物件要有落点（地基、阴影、贴地），浮空感毁一切。

## 4. 成品工序：粗模 → 可导出

顺序不能乱（减面会动拓扑，UV 必须在减面之后）：

1. **QA 体检** `blender_mesh_qa triangle_budget=2500`：
   非流形边、松散顶点、零面积面、法线不一致、n-gon、未应用缩放，
   按问题清单逐个修（merge_by_distance、flip_normals、apply_transform）。
2. **减面** `blender_decimate target_triangles=2500`：
   按预算减而不是按感觉；保护边界默认开（UV/材质轮廓不溶解）。
   减完再 QA 一次，并渲染对比轮廓有没有塌。
   例：双涵道巡检机粗模 9,664 三角面 → 目标 2,500，约少 76%，
   剪影保住就是合格减面。
3. **UV 展开** `blender_uv_unwrap method=smart`：
   覆盖率 0.5–0.85 健康；箱体用 cube、筒体用 cylinder。
   要贴图/烘焙的件必须有 UV，纯色材质可省但交付时说明。
4. **整理**：枢轴、命名、集合、应用变换、删隐藏残件。
5. **导出+回导验证** `blender_export preset=godot/unity/unreal
   verify_roundtrip=true`：导出后自动导回来核对对象数/三角面/
   尺寸/材质，差异当场报。没验证过的导出不算交付。
6. **渲染自检** `blender_render_view views=[front,side,top,iso]`。

## 5. 参考图迭代法（灯塔式三轮）

有参考图时不要一次到位，分三轮渲染对比：

1. **轮廓轮**：只比剪影与大比例（长宽高、部件位置），改尺寸表；
2. **结构轮**：比部件数量与细节件（窗几扇、栏杆几根、色带在哪）；
3. **氛围轮**：比颜色、材质、光影、机位。
每轮只改一类问题，改完渲染再比。一次全改，永远不知道哪步改对了。

## 6. 常见翻车与修法

| 现象 | 原因 | 修法 |
| --- | --- | --- |
| 模型像积木、假 | 无倒角、纯色、无细节件 | 倒角+材质分层+细节件（§3） |
| 比例怪 | 没定尺寸表凭感觉摆 | 回 §1 定表，大形先渲染 |
| 布尔结果破面 | 法线不一致/无体积重叠 | flip_normals、加大重叠、EXACT 求解 |
| 减面后轮廓塌 | 目标太低或溶解了边界 | 提高 target、关 dissolve_boundaries |
| 导出到引擎比例/朝向错 | 单位/轴向/缩放未应用 | preset 导出+apply_transform+回导验证 |
| 贴图拉伸 | UV 覆盖率低/岛太碎 | 加大 angle_limit、换投影方式 |
| 画面发灰 | AgX 色彩管理吃饱和 | atmosphere 已设 Standard，勿改回 |
| 视口看不到光影 | 实色模式 | 切材质预览（Z 键） |

## 7. 一句话任务模板（给用户/给自己拆解用）

> 建一架双涵道巡检无人机：机身长 1.2 米，左右两个涵道带三叶桨，
> 底部云台相机，哑光深灰+橙色色带。先拼装渲染给我看比例，
> 再减面到 2500 三角面以内、展开 UV，导出 Godot 用的 GLB 并回导验证。

拆解要点：对象+关键尺寸+部件+材质 → 先看大形 → 成品工序参数写明。
用户只说一句话时，agent 按 §1 自行补尺寸表与预算，并在交付说明里写清假设。

## 交付说明模板

交付时报告：部件构成、总三角面（预算内/外）、QA 结果、
减面前后、UV 方法与覆盖率、导出格式与回导验证结果、
未验证项（如贴图、引擎内效果）。数字来自工具返回，不估算、不夸大。

## 8. 评审与验收（证据优先）

渲染评审按顺序看，不要一上来盯细节：
主体与层级 → 剪影与比例 → 机位与构图 → 光影与明暗分离 →
材质可辨识 → 小细节 → 噪点/瑕疵。缩略图看层级与明暗，
放大看倒角、穿插、噪点。评审结论写成可执行项：
可见证据 + 可能原因 + 最小改动 + 验证方式；区分确认缺陷与口味偏好。
改之前先存对比图，改后同机位同曝光对比；两次定点修改无效就回头重诊。
参考图没展示的面/尺寸一律标注「推测」，不把猜的背面当事实交付；
偏差写测量值（「头高了 12%」「轴距短 0.3m」），不写形容词。

QA 缺陷优先级：z-fighting（共面重叠闪烁）→ 浮空/穿插部件 →
法线翻转 → 非流形/破洞 → 松散/零面积 → 未应用/负缩放 →
UV 缺失/重叠 → 空材质槽。先分清「有意开放曲面」与「破洞」再修。
检查范围要说清：查了哪些对象、哪些跳过了，不拿局部检查冒充全覆盖。

## 9. LOD 与命名规范（游戏资产）

- LOD 分级：LOD0 全细节 → LOD1 约 50%（去微倒角小件）→
  LOD2 约 25%（减面保剪影）→ LOD3 约 10%（代理/卡片）。
  用 `blender_decimate` 逐级生成，命名 `SM_<资产>_LOD0/1/2`。
- 命名：静态网格 `SM_`、材质 `MAT_`、碰撞体 `COL_`（或引擎约定
  `UCX_<网格>_00` / `-colonly`），交付物里不留 `.001` 后缀名。
- 材质数即 draw call：手游单件 ≤2、PC ≤6（经验值）；
  重复件用实例/linked 副本，静态同材质件可合并。
- 碰撞与可见几何分离：碰撞用简单凸包/基本体，不拿渲染网格硬扛。
- 减面选型：有机/扫描件 collapse；硬表面/CAD/布尔结果 planar
  （`mode=planar`，保护锐边与 UV/材质边界）；规则细分网格先反细分。

## 参考与致谢

本 Skill 的结构与检查清单借鉴了以下开源项目（均为 MIT 许可证，
只借鉴经验结构与要点，文字为本项目原创，工具落点为 blender_*）：

- [arjun988/blender-skills](https://github.com/arjun988/blender-skills)
  —— asset-optimization 的审计清单、LOD 分级、命名规范；
- [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills)
  —— blender-asset-qa 缺陷优先级、game-optimization 面数/材质预算、
  retopology-uv 的减面选型与 texel density 概念；
- [majidmanzarpour/blender-game-skills](https://github.com/majidmanzarpour/blender-game-skills)
  —— blender-image-to-3d 的分阶段门禁、参考图测量迭代、推测标注；
- [digitalkeed/blender-agent-skills](https://github.com/digitalkeed/blender-agent-skills)
  —— 3d-review 的证据优先评审顺序与可执行反馈写法。
