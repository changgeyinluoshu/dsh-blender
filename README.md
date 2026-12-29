# dsh-blender-studio

> 让 DeepSeek Harness（DSH）里的 agent 直接**建模**：在 Blender 里建几何体、曲线管线、车削旋转体、阵列、改网格、加修改器、做布尔、配程序材质、出多视角渲染图、导出模型。一句话建精细模型的打法见 [docs/recipes.md](docs/recipes.md)。

[English README](README.en.md) · [更新日志](CHANGELOG.md)

![用 DSH 建出来并渲染的桌子](docs/e2e-table.png)

上图是端到端测试里由 agent 命令生成并渲染的桌子：桌面（cube + 布尔开孔 + 倒角）+ 四条腿（cylinder + join），全部通过本插件的 `blender_*` 工具完成。

---

## 目录

- [它能做什么](#它能做什么)
- [30 秒安装](#30-秒安装)
- [让 Blender 端上线](#让-blender-端上线)
- [验证连通](#验证连通)
- [工具清单](#工具清单)
- [典型工作流](#典型工作流)
- [3D 美术 Skill](#3d-美术-skill把经验给-agent)
- [配置](#配置)
- [架构与线程模型](#架构与线程模型)
- [安全](#安全)
- [故障排查](#故障排查)
- [开发与测试](#开发与测试)
- [卸载](#卸载)
- [目录结构](#目录结构)

---

## 它能做什么

在 DSH 里说一句「用 Blender 建一张桌子，四条腿，木色，渲染给我看看」，agent 会：

1. `blender_status` 确认 Blender 连接与场景状态；
2. `blender_create_primitive` 建桌面与桌腿，`blender_mesh_edit` / `blender_modifier` / `blender_boolean` 加工形状；
3. `blender_material` 上木色材质，`blender_render_view` 渲染预览（可直接用 `read_image` 看图）；
4. `blender_export` 导出 GLB / FBX / OBJ / STL / USD / blend。

整套东西没有云端依赖、没有 npm 依赖、没有 Python 依赖：DSH 侧是一个纯 JavaScript 插件，Blender 侧是一个只用标准库的 add-on。

---

## 30 秒安装

### 前置条件

| 需要 | 说明 |
| --- | --- |
| DSH 桌面端 / dsh | 任意近期版本，插件通过 `cordis.patch.yml` 加载 |
| Blender | 3.6 及以上（已在 **Blender 5.2.2 LTS** 上做过端到端验证） |
| Node.js | ≥ 18（只在跑测试或 `dsh plugin add` 时需要） |

### 方式 A：一条命令（推荐）

```bash
git clone https://github.com/changgeyinluoshu/dsh-blender.git
cd dsh-blender-studio

# Windows（PowerShell）
./install.ps1

# macOS / Linux
./install.sh
```

脚本做三件事，全部可重复执行、可逆：

1. 把仓库以**目录联接/软链接**的方式挂进 `<Profile>/node_modules/dsh-blender-studio`（所以之后 `git pull` 就等于升级插件）；
2. 在 `<Profile>/cordis.patch.yml` 里写入一个带标记的托管块（改前自动备份）；
3. 把 Blender 侧 add-on 复制进 Blender 的用户插件目录（可加 `-SkipAddon` / `SKIP_ADDON=1` 跳过）。

### 方式 B：DSH 插件安装器

```bash
dsh plugin add github:changgeyinluoshu/dsh-blender
```

包内自带 `cordis.patch.yml`，安装器会按 `dsh.bundle.patch` 自动接线，不需要手改配置。

### 方式 C：手动

1. 把本仓库放到 `<Profile>/node_modules/dsh-blender-studio`（复制或建链接均可）；
2. 在 `<Profile>/cordis.patch.yml` 追加：

```yaml
- insert:
    - id: blender-studio
      name: dsh-blender-studio
      config:
        enabled: true
        host: 127.0.0.1
        port: 9880
```

3. 重启 DSH。

---

## 让 Blender 端上线

DSH 侧插件只负责「发指令」，真正动手的是 Blender 里的 **DSH Blender Bridge** add-on。三种装法任选：

**① 用仓库里的脚本**（安装脚本已自动执行过）：

```powershell
./addon/install-addon.ps1            # Windows
```

```bash
./addon/install-addon.sh             # macOS / Linux
```

**② 从 zip 安装**（Blender 4.2+ 的 Extensions 面板或老版本的 Add-ons 面板）：

```bash
npm run pack:addon    # 生成 dist/dsh_blender_bridge-0.10.0.zip
```

然后在 Blender 里 `Edit > Preferences > Add-ons > Install from Disk…`（4.2+ 是 `Extensions > Install from Disk…`）选择该 zip。

**③ 让 DSH 自己装**：在对话里调用

```
blender_configure action=install_addon
```

装好之后：`Edit > Preferences > Add-ons` 搜索 “DSH Blender Bridge” 并勾选。启用即自动监听 `127.0.0.1:9880`，3D 视图右侧（N 面板）会出现 **DSH** 标签页，显示运行状态与端口。

> 无界面环境（服务器 / CI）可以不走 GUI：
> `blender --background --python addon/dsh_blender_bridge/dsh_headless.py -- --port 9880`

---

## 验证连通

在 DSH 里说一句：

```
blender_status
```

正常会返回 Blender 版本、当前 .blend、渲染引擎、单位、3D 光标、对象计数；连不上时它会明确告诉你卡在哪一步（Blender 没开 / 插件没启用 / 端口不一致）。

连不上时的万能命令：

```
blender_configure action=doctor
```

---

## 工具清单

| 工具 | 作用 |
| --- | --- |
| `blender_status` | 连接状态 + 场景概览（可选列出全部对象） |
| `blender_list_objects` | 列对象：类型、位置、尺寸、拓扑数、材质、修改器 |
| `blender_create_primitive` | 建 cube / sphere / ico_sphere / cylinder / cone / torus / plane / grid / circle / monkey / empty / camera / light |
| `blender_select_objects` | 选择集（替换/追加/减去/切换）、设置活动对象 |
| `blender_transform_object` | 移动 / 旋转 / 缩放，支持增量与 apply |
| `blender_duplicate_objects` | 复制与线性、缩放阵列 |
| `blender_object_ops` | join / separate / 设置原点 / 平滑着色 / 改名 / apply 变换 / 移动集合 / 父子关系 |
| `blender_delete_objects` | 按名删除或清场（可保留相机与灯） |
| `blender_mesh_edit` | 编辑模式：挤出 / 内插 / 倒角 / 细分 / 加厚 / 合并点 / 翻转法线 / 删面 / 平滑顶点 / 反细分 / 三角化 |
| `blender_modifier` | 添加 / 应用 / 删除 / 列出修改器（SUBSURF、BEVEL、MIRROR、SOLIDIFY、ARRAY、BOOLEAN…） |
| `blender_boolean` | 布尔差集 / 并集 / 交集，可选保留或删除 cutter |
| `blender_create_curve` | 贝塞尔曲线 + bevel 截面：管线、把手、绳索、花茎（可闭合、可转网格） |
| `blender_lathe` | 车削旋转体：给 [[半径, 高度], …] profile 转出花瓶/杯子/灯罩/桌腿 |
| `blender_create_text` | 3D 文字：招牌、刻字（挤出厚度 + 倒角） |
| `blender_array` | 阵列三合一：径向（花瓣/轮辐）、镜像（左右对称）、沿路径（栅栏/踏步） |
| `blender_batch` | 一次执行一串桥命令（最多 200 步），复杂模型不用几十次往返；默认事务化（`atomic=true`）：整批一个 undo 步、任一步失败自动回滚不留半成品、回复附 `scene_diff`；批内禁止 save/export（拆到批外），`atomic=false` 回旧行为 |
| `blender_material` | 建 / 指派 / 改 / 列材质；`preset` 一键程序材质：wood 木纹 / marble 大理石 / brushed_metal 拉丝金属 / fabric 布料 / leather 皮革 / stone 粗石 / plastic / ceramic 陶瓷 / glass 玻璃 / emissive 发光 |
| `blender_render_view` | 相机渲染预览 PNG（自动补光、自动取景）；`views=[front,side,top,iso]` 一次出四视角图供 agent 自检比例 |
| `blender_screenshot` | 截 3D 视口 / 整个窗口（仅 GUI 会话） |
| `blender_export` | 导出 glb / gltf / fbx / obj / stl / ply / usd / blend；`verify_roundtrip=true` 导出后回导核对对象/面数/尺寸/材质并清理 |
| `blender_import` | 导入 obj / fbx / stl / ply / glb / usd / dae |
| `blender_scene` | 场景信息 / 清场 / 3D 光标 / 单位 / 渲染引擎 / 集合 |
| `blender_file` | undo / redo / save / save_as / open / new / revert |
| `blender_run_python` | 在 Blender 主线程执行任意 bpy 片段（万能逃生口） |
| `blender_terrain` | 游戏地形：多倍频噪声、中心压平、顶点色按高度+坡度平滑过渡，`shape=island` 圆形岛屿 |
| `blender_prop` | 低多边形资产：tree（松/圆冠/垂柳 willow：v0.10 树形重做（松非线性冠廓缺枝留缝、圆树低分叉多瓣冠）+枝骨架叶卡枝叶分明（程序叶纹理 alpha 裁切、打包进 .blend/GLB 嵌入，leaf_density 调密度，leaf_cards=false 回退团块）；池边大柳默认旧柳丝垂帘（显式 leaf_cards=true 才挂柳叶卡，高约8m冠幅约10m，喷泉圆顶冠、低分叉粗干）柳丝分层成簇垂帘（外层垂近地面、束间透光、银绿三档）+随风飘移/sway摆动，秋色/雪顶）/ rock / house（地基/屋檐/烟囱/窗框/台阶，seed 换配色）/ lamp / fence / road（路肩/车辙/路边石）/ grass / flower（`glow` 发光花瓣）/ station_platform（屏蔽门/发光站名牌/广告灯箱）/ train（多节列车/发光车窗/受电弓）/ track（钢轨/轨枕/道砟）/ neon_sign（霓虹灯牌）/ tunnel_arch（拱顶隧道发光环）/ column（四种柱式）/ colonnade（直/弧形柱廊）/ arch（拱门）/ dome（穹顶+采光亭）/ pediment（三角楣）/ stairs（台阶）/ balustrade（栏杆）/ facade（拱窗立面）/ obelisk（方尖碑）/ pavilion（重檐亭）/ chinese_roof（歇山/庑殿瓦顶）/ moon_gate（月洞门）/ rockery（假山）/ lotus_pond（莲池）/ stone_lantern（石灯笼）/ reed（芦苇）/ shrub（灌木，叶卡簇）/ bamboo_fence（竹篱） |
| `blender_scatter` | 随机散布（种子可复现、避开中心、贴地、缩放/倾斜/逐个换色、linked 实例） |
| `blender_atmosphere` | 氛围预设：day / sunset / night / overcast / cyberpunk（深蓝紫+粉青霓虹点光+紫雾）/ bloom_dusk（花海黄昏）（长阴影太阳+天空+雾+Standard 色彩保饱和） |
| `blender_mesh_qa` | 网格体检：三角面/非流形/松散/零面积/法线/n-gon/UV/材质/包围盒 + 问题清单，可带面数预算 |
| `blender_decimate` | 减面到目标三角面（collapse 二分试算）或硬表面 planar 角度溶解，报告减幅 |
| `blender_uv_unwrap` | UV 展开 smart/cube/cylinder/sphere，报告覆盖率与岛数 |
| `blender_assemble` | 装配对齐（包围盒/轴心 center/min/max/on_top，旋转件用 align_by=origin）、贴地、设枢轴（底部中心等） |
| `blender_marker` | 坐标标尺：在指定点放发光标记（XYZ 轴+1m 刻度+坐标文字）并回报附近物体，精准修局部；`action=clear` 清除 |
| `blender_configure` | 查看状态、改配置、启动 Blender、安装 add-on、诊断 |

所有工具都返回结构化 JSON，并在需要时给出「下一步该做什么」的提示。

---

## 典型工作流

下面这段是**端到端测试**（`npm run test:blender`，真实启动 Blender 5.2.2 后台进程）跑出来的记录：

```text
✔ headless 桥启动并报告就绪  pid=33124 blender=5.2.2 LTS commands=29
✔ 创建桌面（cube）  [2,2,0.12]
✔ 创建四条桌腿  4 条
✔ join 把四条腿合并成一个对象  Leg0
✔ rename 生效  Legs
✔ 布尔 DIFFERENCE 改了拓扑并删掉 cutter  8 → 56 顶点
✔ BEVEL 修改器添加并应用  384 顶点
✔ 创建材质（hex 解析）  [0.5451,0.3529,0.1686,1]
✔ 材质指派到对象  TableTop, Legs
✔ python.exec 返回 stdout 与 result  {"objects":2,"materials":1}
✔ 导出 GLB 且文件头正确  57644 字节, magic=glTF
✔ 相机自动取景并渲染 PNG  71843 字节, 0.35s
```

对应的建模台词大概是：

> 用 Blender 建一张桌子：桌面 2×2 米、厚 12 厘米，四条半径 7 厘米的圆柱腿在四角，桌面中间开一个半径 30 厘米的圆孔，倒角 5 毫米，木色材质，然后渲染一张预览图给我看，最后导出 GLB。

**一句话建精细模型**：说「建一把木质餐椅 / 一盏布艺台灯 / 一个陶瓷花瓶插花」，agent 按 [docs/recipes.md](docs/recipes.md) 的打法走——定尺寸表 → 拆部件（旋转体用车削、弯曲件用曲线、重复件用阵列）→ `blender_batch` 一次建完 → 倒角 + 细分 + 程序材质出精细感 → `views=[front,side,top,iso]` 四图自检比例、迭代一轮再交付。

另外一些好用的组合：

- **批量结构**：`blender_duplicate_objects` 配合 `offset` / `rotation_offset` / `scale_step` 一次生成栏杆、花瓣、楼梯；
- **非破坏式细节**：`blender_modifier action=add type=SUBSURF props={"levels":2}` 先看效果，满意了再 `action=apply`；
- **兜底**：任何本插件没覆盖的 bpy 能力，都可以用 `blender_run_python` 直接写代码，并把结果放到 `result` 变量里带回来；
- **精细感三件套**：硬边加 BEVEL（width 0.003–0.01）、曲面加 SUBSURF + 平滑着色、材质用 `preset` 程序纹理——纯色 + 刀刃边是「玩具感」的来源。

---

## 多智能体接入（MCP）

不只 DSH 能用：v0.3.0 起提供零依赖 MCP server，全部 34 个工具暴露给支持 MCP 的智能体：

```bash
node mcp/server.mjs            # stdio：豆包工作 / WorkBuddy / Claude Desktop / Cursor / VS Code
node mcp/server.mjs --http 9881  # 本地 HTTP（默认只绑 127.0.0.1）
```

豆包工作走「自定义连接器 · STDIO」，WorkBuddy 改 `~/.workbuddy/mcp.json` 后点信任，
ChatGPT 网页版只能连远程 MCP（需隧道 + 令牌，不能直连本地 stdio）。
各客户端配置示例与安全说明见 [docs/multi-agent.md](docs/multi-agent.md)。

## 游戏场景

一句话搭低多边形场景：「搭一个游戏村庄：起伏地形、一条土路、五栋房子、散布松树和石头，
黄昏光照，渲染给我看，再导出 Godot 用的 GLB。」

打法：`blender_terrain` 打底 → `blender_prop` 放房子/道路/路灯 → `blender_scatter`
散布植被（避开村庄中心、贴地）→ `blender_atmosphere preset=sunset` →
四视图自检 → `blender_export preset=godot|unity|unreal`。对象自动按
Terrain/Buildings/Props/Vegetation/Lighting/Transit/Architecture 集合归类。完整配方见
[docs/recipes.md](docs/recipes.md) 的「游戏场景」章节。

赛博朋克场景同理：「搭一个花海地铁站：屏蔽门站台、粉色色带列车停在轨道上、
轨道两侧铺满发光粉紫花海、霓虹灯牌、深蓝紫夜景，站台低机位渲染给我看。」
——`kind=track/station_platform/train/neon_sign/tunnel_arch` 资产 +
`flower glow=true` 发光花海散布 + `blender_atmosphere preset=cyberpunk`，
真实地铁比例（轨距 1.435、车宽 2.8、站台长 60），配方见 recipes 的
「花海地铁 Bloomline」章节（风格化复刻同类场景，非逐帧还原原作）。

古典建筑同理：「建一座圣彼得式大教堂：台阶、科林斯柱廊立面、三角楣、
大穹顶带采光亭、双塔，广场两侧弧形柱廊环抱，中间方尖碑，黄昏光照
渲染给我看。」——`kind=stairs/facade/colonnade/pediment/dome/arch/
balustrade/obelisk` 构件拼装（原点底部中心、正面朝 -Y、石材色板），
配方见 recipes 的「大教堂 Cathedral」章节（风格化低多边形，
非测绘复刻）。说不清改哪里时用 `blender_marker` 放坐标标尺，
它会回报标记点附近的物体清单，修完 `action=clear` 清掉。

## 3D 美术 Skill（把经验给 agent）

工具解决「能操作」，Skill 解决「按什么顺序想、什么叫成品」。
仓库自带 [`skill/SKILL.md`](skill/SKILL.md)：任务路由与 Production Brief
简报模板（动手前先拆解）、粗模→精修分阶段、参考图分析模板与
视觉验收清单（相机先对齐、最多三轮对比）、lowpoly/stylized
风格参数表、尺寸表与面数预算、大形→细节顺序、精细感清单、
成品工序（QA→减面→UV→回导验证）、observe/act 闭环验证
（看真实状态才许报完成）、评审验收、导出/LOD/碰撞/UV 规范
（按 Godot/Unity/Unreal 分引擎，工具做不到的标注需手动）、
长跑迭代协议与分级验收（单帧→多机位→低清样片→终稿，
试渲估算渲染时间，阶段冻结+熔断+人工关卡）。

装到你的 agent：把 `skill/` 目录复制到该 agent 的 skills 目录
（如 Claude 类工具的 `~/.claude/skills/blender-3d-artist/`），
或在对话开始时让 agent 先读这个文件；各平台目录约定不同，
以平台最新文档为准。配合 MCP/DSH 的 `blender_*` 工具使用，
一句话即可走完「拼装 → 减面到预算 → UV → 导出回导」。

结构借鉴 arjun988/blender-skills、EL4CTEO/blender-skills、
majidmanzarpour/blender-game-skills、digitalkeed/blender-agent-skills、
TianyuCodings/NanoSkydive（均为 MIT，致谢见 SKILL.md 末尾）。

## 配置

优先级（后者覆盖前者）：内置默认 → 配置文件 → 环境变量 → `cordis.patch.yml` 里的插件配置。**什么都不配也能跑**，默认连 `127.0.0.1:9880`。

| 键 | 默认值 | 说明 |
| --- | --- | --- |
| `host` | `127.0.0.1` | 桥地址，建议保持回环 |
| `port` | `9880` | 桥端口，需与 Blender 插件一致 |
| `token` | 空 | 可选共享令牌，两端一致才放行 |
| `timeoutMs` | `60000` | 命令默认超时（渲染类会自动放宽） |
| `blenderPath` | 自动探测 | `blender_configure action=launch` 用的可执行文件 |
| `outputDir` | `<工作区>/blender-outputs` | 渲染图与导出模型的落盘目录 |
| `enabled` | `true` | 设为 `false` 则不注册任何工具 |

环境变量：`DSH_BLENDER_HOST`、`DSH_BLENDER_PORT`、`DSH_BLENDER_TOKEN`、`DSH_BLENDER_OUTPUT_DIR`、`DSH_BLENDER_EXECUTABLE`。

配置文件位置：`<DSH_HOME>/.dsh-blender-studio.json`（`blender_configure action=set` 写入；目录不可写时只在本次会话生效并给出提示）。

改配置最省事的方式就是让 agent 动手：

```
blender_configure action=set port=9881
blender_configure action=launch
blender_configure action=install_addon
```

---

## 架构与线程模型

```text
┌──────────────────────── DSH 进程 ────────────────────────┐        ┌────────────── Blender 进程 ──────────────┐
│  dsh-blender-studio (lib/index.js)                       │        │  DSH Blender Bridge add-on               │
│   ├─ 34 个 blender_* 工具 (ctx.tools.register)            │        │   ├─ dsh_server.py   socket 接受线程      │
│   ├─ bridge.js  TCP + NDJSON 客户端（一请求一连接）        │  TCP   │   │     └─ queue.Queue（跨线程搬运）    │
│   └─ runtime.js 配置 / 产物目录 / Blender 定位             │ <────> │   ├─ bpy.app.timers 主线程泵（GUI）      │
│                                                          │ 127.0.0.1│   ├─ serve_forever 主线程循环（headless）│
│                                                          │  :9880 │   └─ dsh_ops_*.py  40 个命令（bpy 调用） │
└──────────────────────────────────────────────────────────┘        └──────────────────────────────────────────┘
```

要点：

- **bpy 只在主线程跑**：socket 线程只负责收发与入队，GUI 模式由 `bpy.app.timers` 每 50 ms 泵一次队列，headless 模式由主线程同步处理，天然串行、无需加锁；
- **一请求一连接**：本地 TCP 建连成本可忽略，换来的是无残留状态、Blender 重启后自动恢复；
- **协议**：一行一个 JSON（NDJSON，UTF-8）

```json
{"id":1,"cmd":"object.create","params":{"kind":"cube"},"token":""}
{"id":1,"ok":true,"result":{"created":{"name":"Cube"}}}
{"id":1,"ok":false,"error":{"message":"找不到对象：Cube","code":"OBJECT_NOT_FOUND"}}
```

Blender 侧支持的 40 个命令（`commands.list` 可以随时列出）：`ping`、`commands.list`、`scene.info`、`scene.cursor`、`scene.units`、`scene.engine`、`scene.reset`、`scene.collection_create`、`scene.collection_list`、`object.list`、`object.create`、`object.select`、`object.transform`、`object.duplicate`、`object.ops`、`object.delete`、`model.curve`、`model.lathe`、`model.text`、`model.array_radial`、`model.mirror_copy`、`model.array_path`、`batch.execute`、`mesh.edit`、`modifier.manage`、`boolean.op`、`material.create`、`material.assign`、`material.set`、`material.list`、`render.image`、`view.screenshot`、`export.file`、`import.file`、`file.op`、`python.exec`、`game.terrain`、`game.prop`、`game.scatter`、`game.atmosphere`。

---

## 安全

- 桥默认**只监听 `127.0.0.1`**，不对外网暴露；
- 可选 `token`：两端都配置后才接受请求；
- `blender_run_python` 和 `blender_file action=open/new` 能改动你的场景与文件，agent 会在动手前说明意图，重要文件请先保存；
- 如果你把 `host` 改成 `0.0.0.0`，等于把「在 Blender 里执行任意 Python」的能力开放给局域网，务必同时设置 `token`，并确认防火墙规则。

---

## 故障排查

| 现象 | 原因与处理 |
| --- | --- |
| 工具报「无法连接 Blender 桥」 | Blender 没开 / add-on 没启用 / 端口不一致。先跑 `blender_configure action=doctor`，再 `action=launch` |
| 端口被占用 | 改端口：Blender 侧（偏好设置 → 插件 → 端口）与 DSH 侧（`blender_configure action=set port=…`）都要改 |
| `blender_screenshot` 报「后台模式没有窗口」 | headless Blender 截不了图，用 `blender_render_view` 渲染 |
| 渲染出来一片漆黑 | 场景没有灯光；`blender_render_view` 默认会自动补一盏临时太阳光（`auto_light=false` 可关闭），也可以自己 `blender_create_primitive kind=light` |
| 布尔结果奇怪 | 两个网格要有体积重叠且法线一致：`blender_mesh_edit action=flip_normals` 修法线，`blender_modifier action=apply` 先把修改器烘进网格 |
| 修改器应用失败 | 链接复制（linked duplicate）的网格是多用户数据，先做单用户化再应用 |
| 后台模式 `blender_file action=undo` 不可用 | headless Blender 不维护撤销栈，改用重新执行建模命令 |
| Blender 5.x 找不到插件 | 老版本走 `Edit > Preferences > Add-ons`，4.2+ 走 `Extensions`；用 zip 安装最稳 |

---

## 开发与测试

```bash
npm run check          # JS 语法检查
npm test               # 离线单测：协议、错误分类、工具层参数传递（15 项）
npm run verify:load    # 在真实 cordis 上下文里加载插件 + 用 DSH 官方校验器验 schema
npm run test:blender   # 端到端：真的启动 Blender 后台进程建桌子、导出、渲染
npm run test:addon     # 从 zip 解压的 add-on 在真实 Blender 里启用/停用
```

`test:blender` 需要能在 `PATH` 或常见目录找到 Blender，找不到时设置 `DSH_BLENDER_EXECUTABLE`；`verify:load` 需要 DSH 应用目录，可用 `DSH_APP_ROOT` 指定。

改动 `addon/` 后不用重新安装：插件目录是链接/复制的，重跑一次安装脚本或直接复制即可。

---

## 卸载

```powershell
./uninstall.ps1                 # Windows：移除托管块 + 删除链接
./uninstall.ps1 -RemoveAddon   # 同时移除 Blender 侧 add-on
```

```bash
./uninstall.sh                 # macOS / Linux
REMOVE_ADDON=1 ./uninstall.sh
```

---

## 目录结构

```text
dsh-blender-studio/
├─ lib/                      DSH 侧插件（零依赖 ESM）
│  ├─ index.js               cordis 插件入口（注册 25 个工具）
│  ├─ toolkit.js             defineTool 等价实现 + 参数 schema 编译
│  ├─ bridge.js              TCP + NDJSON 客户端与错误分类
│  ├─ runtime.js             配置、产物目录、不覆盖命名
│  ├─ blender-locate.js      跨平台定位 blender 可执行文件与 add-on 目录
│  └─ tools/                 scene / mesh / model / look / io / admin 六组工具
├─ addon/dsh_blender_bridge/ Blender 侧插件（纯标准库）
│  ├─ __init__.py            bl_info、偏好设置、面板、开关桥
│  ├─ dsh_server.py          socket 服务 + 主线程队列/泵
│  ├─ dsh_registry.py        命令注册表
│  ├─ dsh_helpers.py         参数规范化、对象查找、场景摘要
│  ├─ dsh_ops_scene.py       场景与对象命令
│  ├─ dsh_ops_model.py       曲线、车削、文字、阵列、批量执行
│  ├─ dsh_ops_mesh.py        网格编辑、修改器、布尔
│  ├─ dsh_ops_look.py        材质、相机取景、渲染、截图
│  ├─ dsh_ops_io.py          导入导出、文件、任意 Python
│  ├─ dsh_headless.py        无界面启动桥（CI/服务器）
│  └─ blender_manifest.toml  Blender 4.2+ 扩展清单
├─ test/                     单测、加载验证、端到端、add-on 注册验证
├─ scripts/                  打包与发布辅助
├─ install.ps1 / install.sh  安装（可逆、幂等）
└─ uninstall.ps1 / uninstall.sh
```

---

## 许可

MIT，见 [LICENSE](LICENSE)。
