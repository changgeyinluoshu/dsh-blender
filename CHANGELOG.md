# Changelog

本文件记录 dsh-blender-studio 的所有重要变更。版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## 0.10.0

树形重做（论坛/GitHub 学习：Blender Artists skin-modifier
枝骨架、Weber–Penn 冠形包络、Games Artist 多瓣冠）+
batch 事务回滚版（借鉴 EL4CTEO/rust-blender-mcp 的事务设计经验）：

- **`batch.execute` 默认事务化**（`atomic=true`）：执行前压一个
  undo 步、整批只占一个撤销步（用户 Ctrl+Z 一次撤整批），
  任一步失败自动回滚到执行前，不再留半成品场景；
- **回复附 `scene_diff`**：新增/删除/修改对象名列表
  （执行前后快照对比；失败时 diff 显示回滚前尝试的变更）；
- **atomic 批拒绝写文件步骤**：`export.file` 与
  `file.op` 的 save/save_as/open/new/revert/undo/redo
  直接报错并指引拆分（回滚撤不回磁盘）；保存/导出请在
  batch 成功后单独调用。旧批里若混了导出步骤，需拆分
  或传 `atomic=false`；
- **兼容回退**：`atomic=false` 回到旧行为（遇错即停、
  已执行步骤保留，仍附 scene_diff）；
- **松不再大葱**：非线性冠廓（下部外张/中部收腰/上部
  渐收不尖）、轮生枝缺枝留缝、枝长参差、下层长垂上层
  短扬、干更短粗冠更宽；
- **圆树不再西蓝花**：低分叉粗主枝、主枝平展冠底露
  骨架、多瓣不规则冠（大瓣中心小瓣外围）、叶簇大小
  分级+透光缺口、内层暗卡减半；灌木簇大小同步分级。
  柳保持旧垂帘默认不动。单棵松约 1,030 面、圆约 900 面；
- 诚实边界：后台（无头）模式没有撤销栈，失败时
  `rolled_back=false` 并说明原因，不假装回滚；
  `python.exec` 任意代码的写文件动作无法拦截。
  GUI 回滚路径待本机实测。

## 0.9.0

叶片卡片版（枝叶分明）：

- **松/圆/灌木默认叶卡**（`leaf_cards=true`）：完整枝
  骨架（主枝→次枝→细枝）+ 枝端叶卡——带叶形 alpha 的面片，
  阔叶/针叶/柳叶三张纹理程序生成（柳叶卡仅显式开启时用；
  灰度明暗×三档叶色，
  alpha 裁切非半透明混合，双面，Cycles 阴影透叶形、
  Eevee DITHERED 兼容），打包进 .blend、导出 GLB 嵌入贴图，
  无外部素材。冠内暗卡垫底、外层亮卡受光、束间透光缝；
  `variant` 绿/秋/春/雪沿用三档色（雪顶改白雪卡）；
  `leaf_density` 0.4–1.8 调密度。单棵松/圆约 1,050 面，
  散布 linked 共享
  网格、换色重建叶卡材质不丢纹理；
- **柳树例外**：willow 默认回退旧版柳丝垂帘（约 4,600 面，
  垂帘更整；叶卡垂帘偏潦草），显式 `leaf_cards=true` 才挂
  柳叶卡（约 2,050 面）；
- **兼容回退**：`leaf_cards=false` 回到 v0.8 团块/裙边/柳丝带，
  面数与旧场景一致；默认开启会改变旧场景树的面数与观感，
  要复现旧版显式关掉；
- 诚实边界：叶卡近看是面片（交叉双卡缓解）、alpha 边缘
  256 纹理近看发糊；导出 FBX/OBJ 需另行打包贴图文件，
  GLB 直接嵌入。

## 0.8.0

国风庭院版（参考国风庭院白模/渲染对照视频）：

- **国风构件 6 个新 kind**（原点底部中心、正面朝 -Y、旧调用兼容）：
  `pavilion` 中式亭（台基/朱红柱/额枋/美人靠/飞檐瓦顶，
  layers=1|2 单/重檐）、`chinese_roof` 歇山/庑殿瓦顶（凹曲面
  网格+四角起翘+垂脊+瓦垄线，可单独盖 facade）、`moon_gate`
  月洞门（粉墙径向网格开圆洞+瓦压顶，不用布尔）、`rockery`
  假山（竖石堆叠+苔藓色层）、`lotus_pond` 莲池（反射水面+
  石沿+缺口荷叶+层叠莲花）、`stone_lantern` 石灯笼
  （发光火袋+真实点光）；
- **氛围预设 `morning_garden`**：清晨暖阳低角度+青绿暗部+薄雾；
  `god_rays=true` 开真体积丁达尔（高密度体积+前向散射），
  Cycles CPU 极慢、推荐本机 Eevee/GPU，文档与工具描述均明说；
- **国风庭院配方**（docs/recipes.md）：尺寸表、搭建顺序、
  低机位三层纵深、白模对照交付法、常见翻车；
- **柳树 `tree style=willow`**：对照真实垂柳照片修形，默认
  即池边大柳量级（高约 8m、冠幅约 10m）：短粗倾斜主干
  朝 -Y 探向水面（`lean` 默认 0.5）、低分叉粗主枝先向上
  拱起再外抛成喷泉/圆顶冠（冠顶圆润隆起），900 条柳丝
  分层成簇从枝端成束下垂——外层长帘近乎垂到地面、内层
  短簇错落成多层瀑布、束间留缝透光（`strand_count`/
  `strand_length`，银绿/灰绿低饱和三档，单棵默认约
  4500 面）；`wind`/`wind_angle` 让柳丝静态
  朝下风向飘移、`sway=true` 加 Sway 形态键 120 帧摆动
  动画；庭院配方定「一池一柳」构图（只留池边一颗大柳
  框景）；普通树新增 `branch_levels`
  分叉层级（默认 1 形态不变，2 加二级细枝）；
- SKILL.md 路由表加国风场景行；README 中英同步；
- **Skill §10 长跑迭代与分级验收**：长跑判据、开跑前锁定
  （目标/参考/预算/熔断线）、阶段冻结（每阶段只改一个域、
  过门才进下一阶段）、分级验收（单帧静帧→短动画/多机位→
  低清样片→终稿，无相机动画工具时多机位静帧替代并标注）、
  渲染时间估算（试渲 1 帧计时→帧数线性推算、显存检查、
  本地 vs 云端 GPU 决策）、工程可重开（.blend+参数清单+种子、
  换机位重拍流程）。工作流经验借鉴王温特持续模式实测与
  blender-strata 阶段冻结，注明出处、文字原创。
- 诚实边界：叶片为低多边形团块、瓦面无贴图、水面假反射，
  追构图氛围不冒充资产级细节。

## 0.7.2

文档补齐版（纯文档，不加工具、不改工具行为）。对照
arjun988/blender-skills（MIT）做差距核对后，补它成体系的
四块文档，文字重写并落到 blender_* 工具与配方上：

- **路由与简报**（SKILL.md 新增节）：需求类型→工具/配方组合
  路由表 + Production Brief 模板（目标/风格/关键尺寸/
  面数预算/机位/导出引擎/验收标准/假设标注），
  一句话任务先拆解填简报再动手；
- **参考图分析模板+视觉验收清单**（补强 §5）：分析模板
  （构图/主体比例/色板/光线/相机角度/看不见的面标推测）、
  相机先对齐再建模、截图对比最多 3 轮、8 项验收清单打勾；
- **lowpoly/stylized 风格参数表**（§3.5）：面数区间、曲面段数、
  倒角、材质/色板、散布密度、光照氛围，对应 terrain/prop/
  scatter/atmosphere 的真实参数名（jitter/branches/layers/
  vary_color/preset 等）；
- **导出/LOD/碰撞/UV 规范细化**（§9.1–9.4）：Godot/Unity/
  Unreal 各引擎单位/轴向/命名/碰撞约定表，LOD 逐级生成与
  切换距离、碰撞代理策略、texel density 经验值；
  工具做不到的（碰撞代理一键生成、texel 自动统一、烘焙、
  引擎侧 LODGroup 配置）明确标注需手动；
- **observe/act 闭环验证**（§8.5，借鉴 NanoSkydive，MIT）：
  动作后必须重新观察真实状态（QA 数字/面数/位置/回导差异）
  才许报 done，白名单单入口、步数上限、运行日志；
- README 中英双语 Skill 描述同步，致谢扩写。

## 0.7.1

大教堂实测修复（用户本机 WorkBuddy + Blender 5.2.2 建大教堂成功，
66 对象/20910 面，报告三个坑 + 标记半径问题）：

- **新增 `obelisk` 方尖碑 kind**：台阶基座+四棱锥台柱身+金字塔尖
  （`height`/`base_width`/`color`），不再拿 `column style=plain`
  圆柱冒充；配方方尖碑位置 y=-42 偏移写死，防漏偏移被中殿吞掉；
- **配方机位修正**：正面广角改 24mm、机位 (0,-108,40) 看向
  (0,-22,9)——33mm 在弧形柱廊处水平半宽仅约 18.7m，柱廊全在画外；
- **弧形柱廊定位公式写进配方**：`loc = C - Rot(θ)·(0, R)` 并给
  数值例子 (±25.44,-57.9,0)，不再让 agent 自己推；
- **`blender_marker` 改进**：nearby 新增 `center_distance`
  （到包围盒中心距离）并按它排序；radius 内结果 ≤1 时 hint
  提示放大到 22——prop 是 joined 单对象、包围盒巨大，
  radius=8 在穹顶处只回报穹顶自己。旧字段兼容；
- **facade 拱窗饰条修复**：半圆拱玻璃原高出方窗框且无拱券饰条、
  正面与方玻璃共面 z-fighting，转角壁柱半悬墙外、层间线脚探出
  墙宽，近景看破碎；现窗框收至拱脚+拱券饰条垫底+拱面错开共面，
  壁柱内收、线脚不超墙宽（大门拱同步修）；
- **树去假**（用户反馈「树太假了」）：树冠噪声位移打乱顶点、松树
  改波浪下垂裙边代替规则锥体、圆树叶团凹凸收平；主干微弯+
  分枝进冠+根部外张；叶色深/中/亮三档（内暗外亮，autumn/spring/
  snow 同步，散布换色按档位重抽不丢层次）；新增 `jitter`
  （0-1 不规则度）/`branches` 参数，旧参数全兼容。

## 0.7.0

古典建筑版（灵感来自抖音圣彼得大教堂教程的「粗建模→精修→调光→包装」
流水线；33 → 34 个工具）：

- **古典建筑构件库**：`blender_prop` 新增 8 个 kind——`column` 柱子
  （多立克/爱奥尼/科林斯/光面四种柱式，凹槽柱身、柱础柱头）、
  `colonnade` 柱廊（直排或 `arc_radius` 弧形环抱广场，带檐部三层）、
  `arch` 凯旋门式拱门（拱券面砖+拱心石+壁柱）、`dome` 穹顶
  （鼓座拱窗+肋壳+采光亭尖顶十字，`dome_color` 铜绿）、
  `pediment` 三角楣山花、`stairs` 台阶、`balustrade` 栏杆、
  `facade` 立面（壁柱+成排拱窗/方窗+檐口，`glow` 暖窗）。
  全部参数化、原点底部中心、正面朝 -Y、石材色板，归 Architecture 集合；
- **坐标标尺工具** `blender_marker`：在指定坐标放发光标记
  （小球+XYZ 三色轴+1m 刻度+坐标文字），回报半径内物体清单
  （名称/到包围盒距离/位置/尺寸），方便精准修局部；
  `action=clear` 一键清除，渲染/导出前清干净；
- **配方**：`docs/recipes.md` 新增「大教堂 Cathedral」完整配方
  （尺寸表、台阶→立面→柱廊→中殿→穹顶→双塔→广场弧形柱廊顺序、
  机位、排错）；
- **Skill**：新增「粗模→精修分阶段」——便宜视觉模型先 blockout
  定体量/剪影、渲染对照参考，再换旗舰模型精修，写清成本思路与
  每阶段验收（剪影/比例/细节）。

## 0.6.1

双涵道巡检机实测修复（用户本机 WorkBuddy + Blender 5.2.2 踩坑反馈；
成品工序本身验证通过：QA 0 非流形、UV 覆盖率 0.500–0.802、
Godot GLB 回导 tri_diff=0 / dim_error=0.0）：

- **assemble 按轴心对齐**：新增 `align_by=origin`，以对象轴心为对齐参考点。
  三叶桨包围盒中心≠旋转轴心（差约 0.035m），按 bbox 对齐会偏心；
  桨叶/轮子等旋转件用 origin，配方已同步；
- **assemble offset 语义修复**：offset 独立于 axes 生效（axes 只决定对齐
  哪些轴，offset 三轴都加）。此前 axes=yz 时 offset 的 x 被连带跳过；
- **render 返回实际分辨率**：`resolution` 改为本次实际渲染像素
  （设置×百分比），另加 `resolution_setting` / `resolution_percentage` /
  `restored_resolution`，此前返回的是恢复后的场景设置（如 1920×1080）。

## 0.6.0

把 3D 美术经验做成 Skill + 成品工序工具（29 → 33 个工具），
参考 arjun988/blender-skills、EL4CTEO/blender-skills、
majidmanzarpour/blender-game-skills、digitalkeed/blender-agent-skills
（均 MIT，只借鉴结构与经验要点）：

- **Skill**：新增 `skill/SKILL.md`（Agent Skill 格式）——参考图拆解、
  尺寸表/面数预算、建模路线选择、大形→细节、精细感清单、成品工序、
  参考图三轮迭代、证据优先评审、LOD/命名规范、翻车修法、交付模板；
  README 增加安装说明；
- **成品工序工具**：`blender_mesh_qa`（三角面/非流形/边界/松散/零面积/
  法线一致性/n-gon/UV/材质/包围盒 + 中文问题清单 + 面数预算检查）、
  `blender_decimate`（按目标三角面二分试算减面，collapse/planar 两模式，
  报告减幅）、`blender_uv_unwrap`（smart/cube/cylinder/sphere +
  覆盖率/岛数）、`blender_assemble`（包围盒对齐 on_top/center/min/max、
  贴地、枢轴底部中心）；
- **导出回导验证**：`blender_export verify_roundtrip=true` 导出后自动导回
  核对对象数/三角面/尺寸误差/材质数，临时对象清理干净；
- **配方**：`docs/recipes.md` 新增「从粗模到成品」完整工序
  （双涵道巡检机示例：装配→QA→减面 9,664→2,500 量级→UV→回导）。

## 0.5.1

花海地铁实测修复（用户本机 WorkBuddy + Blender 5.2.2 踩坑反馈）：

- **fog 参数**：`game.atmosphere` 显式传 `fog=true` 不再报 `'bool' object is not subscriptable`——`true`=预设雾、`false`=关雾、字典=自定义密度/颜色，非法类型中文友好报错；新增 `exposure` 参数；
- **cyberpunk 调亮**：太阳 0.25→0.7、雾密度 0.0055→0.0032、曝光 +0.22，霓虹点光扩到站台侧+列车侧共 6 盏（原三盏照不到列车朝站台那侧，整面全黑）；bloom_dusk 雾降至 0.003 并加站台侧补光；
- **配方坐标**：花海地铁霓虹牌 y 7.6→6.85（后墙面 y=7.30–7.60，原坐标把发光字嵌进墙里），并注明避让算法。

## 0.5.0

赛博朋克「花海地铁」场景（工具数不变，仍 29 个；新资产进 `blender_prop` kind 扩展）：

- **地铁资产**：`kind=station_platform`（站台台体/黄警戒线/屏蔽门玻璃/立柱/吊顶灯带/广告灯箱/双面发光站名牌 `sign_text`/长椅，自带粉白青点光）、`kind=train`（多节拼接 `cars`、发光车窗带、车门、转向架轮对、受电弓、车头流线+车灯+目的地牌，`accent_color` 色带换色）、`kind=track`（道砟床/轨枕阵列/双钢轨，轨距 1.435、轨面 z=0.42）、`kind=neon_sign`（发光字+背板边框+点光）、`kind=tunnel_arch`（半圆柱拱顶+发光环）；真实地铁比例，对象归 Transit 集合。发光字自动加载系统中文等字体（默认字体无汉字）；
- **发光花海**：`flower glow=true` 粉/紫/白发光花瓣，散布换色保持发光；花色板扩充，`blender_scatter` 上限 3000→5000（常规花海 800–1500 株足够，>2000 视口变卡已注明）；
- **氛围**：`blender_atmosphere preset=cyberpunk`（别名 neon：深蓝紫环境+粉/青/紫霓虹点光+紫雾）与 `bloom_dusk`（粉橙黄昏+玫瑰雾），切回其它预设自动移除霓虹光；
- **配方**：`docs/recipes.md` 新增「花海地铁 Bloomline」完整配方（尺寸表、站台低机位、翻车修法；风格化复刻、非逐帧还原原作）。

## 0.4.0

游戏场景「精致化」（工具数不变，仍 29 个；新参数均有默认值，旧调用兼容）：

- **树**：松树 4–5 层错落树冠（半径/高度/偏移/色相逐层扰动）、树干加粗带锥度+根部隆起、圆树多球簇；`variant=autumn/spring/snow` 秋色/春色/雪顶。颜色走有限色板材质池，散布几百棵材质不爆炸；
- **房子**：地基石座、屋檐出挑、屋脊、烟囱+顶盖、窗框/十字棂/窗台/百叶、四面窗、门框/把手/台阶/雨棚；墙/顶配色按 seed 从色板抽（奶油/浅粉墙 × 红棕/墨绿/深灰顶），每栋换 seed 即不同。`details=false` 可关细节件；
- **地形**：顶点色按高度+坡度 smoothstep 平滑过渡（沙→草→岩→雪、陡坡露岩）+ 细噪声斑驳，替代四档硬分色；`shape=island` 圆形岛屿边缘沉降，方形也做边缘淡出；噪声增至五倍频；
- **道路**：路肩+路面顶点色斑驳+双车辙+路边石；**路灯**加底座/横臂/斜撑/灯罩；**围栏**加柱帽、木色变化；**石头**灰阶色板+半埋入地；
- **点缀层**：新增 `kind=grass` 草丛、`kind=flower` 小花，散布几百株；`blender_scatter` 默认逐个换色（材质槽 OBJECT 链接）+ 倾斜 + 更宽缩放范围，副本不再像复制粘贴；
- **出片**：atmosphere 黄昏太阳降至 9° 拉长阴影、软阴影角度、默认 Standard 色彩管理保饱和（AgX 会让 low-poly 色板发灰）、Eevee 开阴影/AO；
- **配方**：`docs/recipes.md` 村庄配方升级精致版 +「精致感清单」。

## 0.3.0

多智能体接入 + 游戏场景搭建（29 个工具、40 个桥命令）：

- **MCP server** `mcp/server.mjs`（零依赖，bin `dsh-blender-mcp`）：stdio 模式供豆包工作（自定义连接器）、WorkBuddy（`~/.workbuddy/mcp.json`）、Claude Desktop / Cursor / VS Code 等本地客户端接入；`--http` 本地 Streamable HTTP 简化版（默认绑 127.0.0.1，Bearer 令牌，非回环绑定强制令牌）供远程场景。工具定义与 DSH 插件共用同一份。接入说明见 `docs/multi-agent.md`（含 ChatGPT 只能远程 MCP、需隧道+令牌的如实说明）；
- **游戏场景工具**：`blender_terrain`（种子噪声地形、中心压平、按高度分色）、`blender_prop`（低多边形 tree/rock/house/lamp/fence/road 参数化生成）、`blender_scatter`（种子散布、避开中心、射线贴地、linked 实例）、`blender_atmosphere`（day/sunset/night/overcast 太阳+天空+雾预设），对象按 Terrain/Buildings/Props/Vegetation/Lighting 集合归类；
- **引擎导出预设**：`blender_export preset=godot|unity|unreal` 自动填格式/轴向/三角化并返回引擎注意事项；
- **配方**：`docs/recipes.md` 新增低多边形村庄完整配方；
- 离线单测增至 18 项（MCP 协议子进程测试、游戏工具与导出预设转发）。

## 0.2.0

为「一句话建精细模型」补齐建模能力（25 个工具、36 个桥命令）：

- **新工具** `blender_create_curve`（贝塞尔曲线 + bevel 管线/把手）、`blender_lathe`（车削旋转体：花瓶/杯子/灯罩）、`blender_create_text`（3D 文字）、`blender_array`（径向/镜像/沿路径阵列）、`blender_batch`（一次执行最多 200 步命令）；
- **程序材质预设**：`blender_material preset=wood/marble/brushed_metal/fabric/leather/stone/plastic/ceramic/glass/emissive`，节点图自动拼装，color/hex 定主色、texture_scale 定纹理密度；
- **多视角自检**：`blender_render_view views=[front,side,top,iso]` 一次出四张取景图，agent 看图修正比例；
- **建模配方** `docs/recipes.md`：精细建模工作流（尺寸表、拆部件、倒角+细分+程序材质、四图自检迭代）+ 餐椅/台灯/花瓶插花/汽车/房子五个完整配方；
- 离线单测增至 15 项（新工具参数传递、batch 转发、预设与多视角透传）。

## 0.1.0

首个可用版本。

### DSH 侧（`lib/`）

- 20 个 `blender_*` 工具：状态与清单、基础几何体、选择与变换、复制阵列、对象运算、网格编辑、修改器、布尔、材质、渲染预览、视口截图、导入导出、文件与历史、任意 Python、安装与诊断；
- **零 npm 依赖**：自带 `defineTool` 等价实现与参数 schema 编译器，`git clone` 后无需 `pnpm install`；
- 传输层：TCP + NDJSON，一请求一连接，错误分类（离线 / 超时 / 中止 / 协议 / 远端）并附可操作提示；
- 渲染与导出产物自动落到 `<工作区>/blender-outputs`，同名文件自动编号不覆盖；
- `blender_render_view` 在场景无灯时自动补一盏临时太阳光（渲染后移除），避免全黑预览。

### Blender 侧（`addon/dsh_blender_bridge/`）

- 纯标准库实现的 socket 桥（`dsh_server.py`），29 个命令（`dsh_ops_*.py`）；
- 线程模型：socket 线程只收发与入队，bpy 调用全部在 Blender 主线程（GUI 用 `bpy.app.timers` 泵，headless 用同步循环），天然串行无需加锁；
- GUI：`bl_info` + 偏好设置（端口 / token / 自动启动）+ 3D 视图侧栏 DSH 面板；
- headless：`dsh_headless.py` 支持 `--port / --token / --once / --open / --ready-file`；
- Blender 4.2+ 扩展清单 `blender_manifest.toml`，同时兼容 3.6+ 的旧式 add-on 安装。

### 安装与发布

- `install.ps1` / `install.sh`：幂等安装（node_modules 链接 + `cordis.patch.yml` 托管块 + Blender add-on 复制），改前自动备份；
- `uninstall.ps1` / `uninstall.sh`：可逆卸载；目录联接只删链接、不碰仓库内容；
- `addon/install-addon.ps1` / `.sh`：跨平台定位 Blender 与用户插件目录；
- `scripts/pack-addon.mjs`：无依赖 ZIP 打包（`npm run pack:addon`），供 Blender 的 Install from Disk 使用；
- 包内 `cordis.patch.yml` 声明 `dsh.bundle.patch`，支持 `dsh plugin add` 一键接线。

### 验证

- `npm test`：11 项离线单测（协议、错误分类、超时/中止、工具层参数传递与产物命名）；
- `npm run verify:load`：在真实 cordis 上下文里执行 `apply`，并用 DSH 官方 `assertSupportedJsonSchema` 校验全部工具的 schema；
- `npm run test:addon`：打包 → 解压 → 真实 Blender 启用/停用插件（19 项检查）；
- `npm run test:blender`：真实 Blender 5.2.2 后台进程端到端建模（建桌子、布尔、倒角、材质、导出 GLB/STL、相机取景渲染 PNG，20 项检查）；
- `npm run check`：全部 JS 语法检查 + Blender 侧 Python 编译检查。
