# 精细建模配方（给 agent 看的）

一句话建出精细模型，靠的不是单个工具，而是**打法**：先规划、再批量建、最后看图迭代。
这份文档就是打法 + 五个完整配方。用户只说一句话，你按这里的流程走完。

## 通用工作流（每次建模都走）

1. **定尺寸表**：先把真实尺寸写下来（单位：米）。椅子座高 0.45、桌面高 0.75、门高 2.1、
   汽车长 4.6、马克杯高 0.095。比例对了，模型就成功了一半；凭感觉缩放是粗糙感的头号来源。
2. **拆部件**：把物体拆成 5–15 个部件，每个部件选对工具：
   - 盒状/板状 → `blender_create_primitive` cube + scale，或 cube 后改 dimensions；
   - 旋转体（花瓶、杯、碗、灯罩、桌腿、棋子）→ `blender_lathe`；
   - 弯曲件（把手、管线、绳索、花茎、扶手）→ `blender_create_curve` + radius；
   - 重复件（花瓣、轮辐、栏杆、踏步）→ `blender_array` radial/path；
   - 左右对称 → 只建一半，`blender_array mode=mirror`；
   - 开孔/挖槽 → `blender_boolean` DIFFERENCE；拼合 → UNION 或 join。
3. **批量执行**：部件清单定好后，用 `blender_batch` 一次传完所有创建/材质步骤
   （cmd 用桥命令名：object.create、model.lathe、model.curve、model.array_radial、
   material.create、material.assign、modifier.manage、boolean.op、object.transform…）。
   每步给对象起**有意义的名字**（Seat、Leg_FL、Shade），后面修正时才找得到。
4. **精细感三件套**（粗糙模型和精细模型的分界）：
   - **倒角**：所有硬边加 BEVEL 修改器（width 0.003–0.01，segments 2–3），真实物体没有刀刃边；
   - **细分**：曲面部件加 SUBSURF（levels 1–2）+ shade_smooth；
   - **程序材质**：`blender_material preset=wood/marble/brushed_metal/fabric/leather/stone/plastic/ceramic/glass/emissive`，
     用 hex 定主色、texture_scale 定纹理密度。纯色材质永远显得像玩具。
5. **多视角自检**：`blender_render_view views=["front","side","top","iso"]` 一次出四图，
   逐张 read_image：front 查左右比例与对称，side 查深度/倾斜，top 查平面布局，iso 看整体。
   发现问题改对应部件（transform / 重建该部件），再渲染一轮。**至少迭代一轮再交付。**
6. **收尾**：join 同材质部件（可选）、导出 GLB、把渲染图发给用户，并说明尺寸与部件构成。

常见翻车与修法：
- 模型悬空/沉地：建完用 blender_list_objects 看 dimensions 与 location，最低点应落在 z=0；
- 布尔结果破面：两物体要有体积重叠、法线一致；先 apply 修改器再布尔；
- 镜像件发黑：法线翻了，对它 mesh.edit flip_normals；
- 曲线管子太细/太粗：radius 按真实直径的一半给（把手直径约 0.02 → radius 0.01）；
- 车削容器是实心的：profile 要走「外壁上 → 口沿折回 → 内壁下」。

## 配方一：餐椅（木质，四腿 + 靠背）

尺寸：座面 0.45×0.42、座高 0.45、靠背高至 0.85、腿粗 0.04。
批量步骤要点（cmd/params 摘要）：
- object.create cube name=Seat，scale 后尺寸 0.45×0.42×0.04，location z=0.45；
- object.create cube name=Leg，0.04×0.04×0.45，location (0.19,0.17,0.225)；
  model.array_radial count=4 center=[0,0,0] angle=360 —— 注意四腿是矩形分布，
  径向阵列只适合方形座面；矩形座面改用 mirror 两次（先 mirror X 再对两条 mirror Y），
  或 object.duplicate offset 复制。**选工具前先想分布形状。**
- 靠背：两根后腿向上延伸的立柱 cube 0.04×0.03×0.45 z=0.675，y=-0.19；
  靠背板 cube 0.42×0.03×0.18 z=0.78，rotation x=-6° 微倾；
- 全部部件 modifier.manage BEVEL width=0.005 segments=2；
- material.create name=Oak preset=wood hex=#9a6b40 texture_scale=5，assign 全部；
- render views 四图自检：座高、靠背倾角、腿是否落地。

## 配方二：台灯（车削灯座 + 曲线灯臂 + 布艺灯罩）

尺寸：总高 0.55，底座直径 0.18，灯罩上口 0.14、下口 0.20、高 0.18。
- model.lathe name=Base profile=[[0,0],[0.09,0],[0.09,0.02],[0.03,0.05],[0.025,0.30]]
  （底座+立柱一条 profile 搞定）；
- model.lathe name=Shade profile=[[0.10,0],[0.07,0.18],[0.065,0.18],[0.095,0.005]]
  location z=0.34（外壁上、口沿折回、内壁下 = 空心灯罩）；
- sphere name=Bulb radius=0.03 z=0.40，material preset=emissive hex=#ffd9a0 emission_strength=4；
- material Base preset=brushed_metal hex=#c8c8cc；Shade preset=fabric hex=#f2e6d0；
- 可选 light POINT energy=8 放在灯泡处，渲染时真发光；
- 四图自检：灯罩是否罩住灯泡、立柱是否居中。

## 配方三：花瓶 + 花（车削 + 曲线花茎 + 径向花瓣）

- model.lathe name=Vase profile=[[0,0],[0.09,0],[0.13,0.10],[0.14,0.22],[0.07,0.38],[0.075,0.44],[0.065,0.44],[0.06,0.36]]
  segments=64；material preset=ceramic hex=#7fa8c9；
- model.curve name=Stem points=[[0,0,0.40],[0.03,0.01,0.62],[0.10,0.02,0.80]] radius=0.006；
  material preset=plastic hex=#3e7d3a roughness=0.7；
- 花瓣：sphere name=Petal radius=0.035 scale=[1,0.45,0.25]，location 偏移到花心旁 (0.145,0.02,0.82)，
  model.array_radial count=6 center=[0.10,0.02,0.82] axis=Z —— 花瓣绕花心一圈；
  material preset=fabric hex=#e88bb0（或 plastic + roughness 0.6）；
- sphere name=Center radius=0.02 location=[0.10,0.02,0.83]，hex=#f5c542；
- 复制整朵花改 stem 弯曲方向与高度，错落成一束；
- 四图自检：花茎是否从瓶口出、花瓣是否围成圈不穿插。

## 配方四：简化汽车（盒体雕形 + 圆角 + 车轮阵列）

尺寸：长 4.6（X）、宽 1.85（Y）、高 1.45（Z），轴距 2.8，轮径 0.68。
- cube name=Body 尺寸 4.6×1.85×0.55，z=0.55；BEVEL width=0.08 segments=3 出圆角车身；
- cube name=Cabin 尺寸 2.3×1.7×0.5，x=-0.15，z=1.05；BEVEL width=0.12；
  material preset=glass hex=#22303a；
- cylinder name=Wheel radius=0.34 depth=0.24 rotation x=90°，location (1.4,0.82,0.34)；
  mirror Y 得对侧，再 duplicate offset x=-2.8 得后轮；
  轮毂 cylinder radius=0.19 depth=0.25 preset=brushed_metal；轮胎 preset=stone hex=#1a1a1a roughness=0.95；
- 车灯：cube 小盒 ×2 前脸，preset=emissive hex=#fff2cc；尾灯 hex=#c02020；
- 车身 material preset=plastic hex=#b03030 roughness=0.25（coat 已在预设里）；
- 四图自检：轮子是否贴地（轮心 z=半径）、座舱是否居中偏后、车身离地间隙。
  这是**风格化**汽车；要更像真车，靠 bevel 宽度与座舱位置调，别堆细节。

## 配方五：小房子（墙体布尔开窗 + 屋顶 + 门窗框）

尺寸：平面 6×5、墙高 3、屋顶高 1.8。
- cube name=Walls 6×5×3 z=1.5；material preset=stone hex=#e8ded0 texture_scale=3；
- 屋顶：cube 6.6×5.6×0.15 后 mesh.edit 或用 cylinder segments=3 拉成三棱柱：
  cylinder vertices=3 radius=3.4 depth=6.6 rotation=[0,90,0] 再 scale 压扁，z=3.9；
  material preset=stone hex=#9a4a38（瓦色）texture_scale=8；
- 门窗洞：cube cutter 与墙重叠，boolean DIFFERENCE 逐个开（门 0.9×2.1、窗 1.2×1.2 z=1.7）；
- 窗框/门框：curve closed=true 沿洞口矩形走一圈 radius=0.03，preset=wood；
  玻璃 plane 填洞 preset=glass；门板 cube 0.86×0.05×2.05 preset=wood hex=#6b4a2f；
- 烟囱 cube 0.5×0.5×1.2 穿出屋顶；台阶 cube 两级；
- 四图自检：屋顶是否盖住墙体、门窗洞是否开透、台阶是否对门。

## 一句话示例（用户这样说，你按配方走）

- 「用 Blender 建一把木质餐椅，渲染四视图给我看，再导出 GLB」
- 「建一个陶瓷花瓶插三朵粉色花，放在桌上那种感觉」
- 「做一盏布艺灯罩的台灯，灯泡要发光」
- 「建一辆红色小汽车，风格化一点没关系，轮子要贴地」
- 「盖一栋小房子，有门有窗有烟囱，傍晚的感觉」

## 游戏场景：低多边形村庄（精致版完整配方）

一句话示例：「用 Blender 搭一个精致的低多边形游戏村庄：起伏地形、一条土路、五栋
配色不同的房子、散布松树石头和草花，黄昏光照，渲染给我看，再导出 Godot 用的 GLB。」

### 精致感清单（粗糙场景 vs 精致场景的分界，逐项打勾）

1. **变化**：每棵树/每栋房子 seed 不同（配色、层数、朝向、大小全变），散布开
   `vary_color` + 倾斜——同色同形复制粘贴是廉价感头号来源；
2. **细节件**：烟囱、窗框、窗台、台阶、屋檐、路灯横臂——小件决定精致度，
   `blender_prop` 默认已带，别关 `details`；
3. **地面过渡**：地形顶点色平滑渐变 + 陡坡露岩，不要大块纯色硬分界；
4. **点缀层**：草丛几百株 + 小花几十朵 + 路边石，地面立刻「活」起来；
5. **光影氛围**：黄昏低角度太阳拉长阴影，视口切材质预览看效果
   （实色模式永远是平的，别拿它判断精致度）。

### 步骤（顺序重要：地形先行，散布才能贴地）

1. **地形** `blender_terrain size=60 resolution=64 height=4 flat_radius=13 seed=7`
   ——中心压平，顶点色按高度+坡度平滑过渡。海岛村用 `shape=island`。
2. **道路** `blender_prop kind=road points=[[-28,0,0.02],[-10,2,0.02],[8,-2,0.02],[28,0,0.02]] width=3.5 seed=4`
   ——自带路肩、双车辙、路边石。
3. **房子**×5 `blender_prop kind=house`，沿路两侧错开，**每栋 seed 不同**自动换配色：
   `location=[-9,6,0] rotation_z=170 seed=11`、`[-3,-7,0] rotation_z=10 seed=23`、
   `[4,7,0] rotation_z=185 seed=37`、`[10,-6,0] rotation_z=-8 seed=41`、
   `[0,11,0] rotation_z=160 seed=53`；width 4.5–6、wall_height 2.6–3.2 微调。
   正面（门窗）在 -Y 侧，rotation_z 让正面朝路。
4. **路灯**×4 `blender_prop kind=lamp location=[-12,2.5,0] rotation_z=-90` 等沿路布点，
   横臂朝路（rotation_z 调方向），黄昏场景灯光点亮。
5. **围栏** `blender_prop kind=fence location=[-3,-10,0] length=8 seed=6` 围院子。
6. **散布植被**：先建源对象藏到地下，再散布（默认逐个换色+倾斜）：
   - 树：`blender_prop kind=tree name=Tree location=[0,0,-50] seed=2` →
     `blender_scatter source=Tree count=140 area_radius=28 avoid_radius=14 seed=3`；
     想要秋色林再建一棵 `variant=autumn` 的源散布 40 棵点缀；
     松/圆树默认枝骨架+叶卡（v0.9 枝叶分明，深浅三档叶色；
     `jitter` 0-1 调不规则度、`branches` 调分枝数、
     `branch_levels=2` 加二级细枝、`leaf_density` 调叶卡密度，
     `leaf_cards=false` 回退团块树冠），
     池边/河边用 `style=willow` 垂柳（默认旧柳丝垂帘更整，
     显式 `leaf_cards=true` 才挂柳叶卡），换 seed 剪影明显不同；散布换色按
     档位重抽，秋/春/雪变体不会被换成绿；
   - 石头：`blender_prop kind=rock name=Rock location=[0,0,-50]` →
     `blender_scatter source=Rock count=60 area_radius=26 avoid_radius=12 seed=5 collection=Props`；
   - **点缀层**：`blender_prop kind=grass name=Grass location=[0,0,-50]` →
     `blender_scatter source=Grass count=500 area_radius=27 avoid_radius=6 seed=8 scale_range=[0.7,1.6]`；
     `blender_prop kind=flower name=Flower location=[0,0,-50]` →
     `blender_scatter source=Flower count=90 area_radius=24 avoid_radius=7 seed=9`。
7. **氛围** `blender_atmosphere preset=sunset`（9° 低太阳长阴影 + 暖雾 + Standard 保饱和）。
8. **自检** `blender_render_view views=["iso","top"]`：iso 看氛围与阴影，top 查布局
   （房子压路、树长进屋里）；有问题调 avoid_radius/位置重散布。至少迭代一轮。
9. **导出** `blender_export preset=godot`（GLB，顶点色保留）/ `preset=unity` / `preset=unreal`。

组织约定：对象自动进 Terrain / Buildings / Props / Vegetation / Lighting 集合。
散布默认 linked 共享网格 + OBJECT 链接材质逐个换色——改源树全森林跟着变，
导出 GLB 展开为独立节点，叶卡程序纹理随 GLB 嵌入（FBX/OBJ 需另打包贴图）；草花几百株面数很低，文件体积可控，上千请考虑引擎实例化。

常见翻车：树长在屋顶上 → avoid_radius 太小；道路被地形埋掉 → 道路 z 抬到 0.05
或加大 flat_radius；画面发灰 → atmosphere 默认已设 Standard，若被改回 AgX 颜色会变淡；
视口里看着平 → 切材质预览（Z 键），实色模式不显示光影；导出比例不对 → 场景单位保持米。

## 赛博朋克场景：花海地铁 Bloomline（完整配方）

一句话示例：「用 Blender 搭一个赛博朋克花海地铁站：站台带屏蔽门和发光站名牌、
一列粉色色带的列车停在轨道上、轨道两侧和站台边铺满发光的粉紫花海、霓虹灯牌、
深蓝紫夜景氛围，站台低机位渲染给我看。」

先说清边界：这是**风格化复刻**同类场景的构成与氛围（站台+列车+花海+霓虹），
不是逐帧还原某个原作视频；人物、复杂贴图/海报细节、写实材质不在范围内。
出片靠的是真实比例 + 发光件 + 氛围光 + 机位，这四样齐了就很像。

### 尺寸表（真实地铁比例，单位米）

- 轨距 1.435，轨面高 0.42（道砟+轨枕+钢轨）；列车宽 2.8、高 3.8、单节长 18；
- 站台长 60、深 6，台面高 1.47（高出轨面 1.05，与车门地板对齐）；
- 站台前缘距轨道中心 1.6（车体半宽 1.4 + 0.2 间隙）→ 站台 location y=4.6；
- 屏蔽门高 2.3、吊顶高约 5.6、拱顶半径 7（罩住轨道+站台，圆心 y=2）。

### 步骤（顺序：轨道→站台→列车→花海→霓虹→氛围→机位）

1. **轨道** `blender_prop kind=track name=Track length=84` ——道砟床、轨枕阵列、
   双钢轨金属面，轨面 z=0.42。想要第三轨加 `third_rail=true`。
2. **站台** `blender_prop kind=station_platform name=Platform location=[0,4.6,0]
   length=60 sign_text="花海站 BLOOMLINE" accent_color=#ff4fa3`
   ——屏蔽门玻璃+顶部霓虹灯带、黄警戒线、立柱、吊顶灯带、广告灯箱、
   双面发光站名牌、长椅，自带粉/白/青三盏点光。地面先铺一块深色大平面
   （`blender_create_primitive kind=plane` scale 到 90×30，材质 #1a1d26）
   接住花海和阴影，不然花浮在虚空里。
3. **列车** `blender_prop kind=train name=Train location=[-2,0,0.42] cars=3
   accent_color=#ff4fa3 sign_text=BLOOMLINE` ——原点在轨面所以 z=0.42；
   发光车窗带、车门、转向架轮对、受电弓、车头流线+车灯+目的地牌。
   车头朝 +X；想让列车「进站」感，车头探出站台一端（x 偏移 +6 左右）。
4. **花海**（点缀层放大版，粉/紫/白发光花）：
   - 源：`blender_prop kind=flower name=GlowFlower location=[0,0,-50] glow=true
     height=0.55`（glow 花瓣自带 Emission，散布换色仍保持发光）；
   - 轨道外侧花带：`blender_scatter source=GlowFlower count=900 center=[0,-4.5,0]
     area_size=[76,5] align_ground=false seed=12 scale_range=[0.9,1.9]`；
   - 站台边花带：`blender_scatter source=GlowFlower count=500 center=[0,1.9,1.47]
     area_size=[58,0.9] align_ground=false seed=13 scale_range=[0.7,1.3]`
     （z=台面高，花沿屏蔽门前一线铺开，是画面记忆点）；
   - 再散布普通花/草打底：`kind=flower glow=false` 与 `kind=grass` 各几百株
     混在发光花之间，避免满屏一个亮度。总量控制在 2000 株内，
     超了视口明显变卡（上限 5000 是给渲染机留的）。
5. **霓虹灯牌** `blender_prop kind=neon_sign text="花海地铁 BLOOMLINE"
   color=#ff4fa3 size=1.3 location=[-16,6.85,2.2]` 挂站台后墙前方；
   再一块青色 `text="赛博朋克 CYBER" color=#22d3ee location=[16,6.85,2.2]`
   粉青对撞是赛博感核心。注意 y 避让：站台后墙面在 y=7.30–7.60，
   霓虹牌放 y=7.6 会把发光字整个嵌进墙里看不见，牌面须前移到 y≈6.85
   （墙面前方约 0.45）；站台 depth 改了按「后墙面 y − 0.75」重算。中文等字自动加载系统字体，无中文字体时退默认字体。
6. **拱顶（可选，地下站氛围）** `blender_prop kind=tunnel_arch length=76
   radius=7.5 location=[0,2,0] accent_color=#22d3ee` ——半圆柱壳+发光环。
   开放式地面站就跳过，换 `blender_atmosphere preset=bloom_dusk` 走黄昏花海版。
7. **氛围** `blender_atmosphere preset=cyberpunk` ——深蓝紫环境、粉/青/紫
   霓虹点光、紫雾、Standard 保饱和。黄昏版用 `preset=bloom_dusk`。
8. **机位与自检**：站台低机位沿轨道透视最出片——相机放站台一端
   （x≈-26, y≈3.2, z≈2.0）朝 +X 望向列车与花海，焦段偏广角；
   `blender_render_view views=["iso","front"]` 先看整体与站台面，
   再按上面机位单独渲染一张。检查：列车轮底是否贴轨面（z=0.42）、
   车门与屏蔽门是否大致对位、花是否穿进轨道/站台台体、站名牌字是否完整。
9. **导出** `blender_export preset=godot`（GLB 保留发光材质与顶点色）；
   雾与霓虹点光是 Blender 侧氛围，引擎里需重设，导出前心里有数。

常见翻车：列车悬空/沉轨 → train location z 没给 0.42；站台与列车重叠 →
站台 y 不是 4.6（depth 改了要按 y=1.6+depth/2 重算）；花海一片死亮 →
发光花与普通花/草混散、glow_strength 降到 1.0–1.4；站名牌变方块 →
系统无中文字体，sign_text 改拼音/英文或装 Noto Sans CJK；画面发灰 →
atmosphere 已设 Standard，别切回 AgX；视口里没霓虹感 → 切材质预览（Z 键），
实色模式不显示发光与光影。

## 从粗模到成品：装配 → QA → 减面 → UV → 导出回导（完整工序）

一句话示例：「建一架双涵道巡检无人机，机身长 1.2 米，左右涵道带三叶桨、
底部云台相机，深灰哑光+橙色色带；减面到 2500 三角面以内，展开 UV，
导出 Godot 用的 GLB 并回导验证。」灯塔、载具、道具同理——
先按参考图拆解（轮廓/比例/材质/光影），再走下面工序。
经验总纲见 `skill/SKILL.md`（3D 美术 Skill）。

### 面数预算（三角面，先定再建）

| 用途 | 单件道具 | 角色/载具 |
| --- | --- | --- |
| 手游 | 300–2,000 | 3,000–15,000 |
| 主机/PC 独立游戏 | 1,000–8,000 | 10k–60k |
| 影视/渲染图 | 不设硬上限 | — |

### 步骤

1. **拆解与尺寸表**：机身 1.2×0.35×0.25、涵道外径 0.42/内径 0.36、
   桨叶 3 片、云台球径 0.12、起落架高 0.18。预算 2,500 三角面。
2. **大形拼装**：机身 cube 倒角、涵道用 `blender_lathe` 车削环形截面
   或 torus+圆柱布尔、桨叶一片建好 `blender_array` 径向 3 份、
   云台 sphere+镜头 cylinder。先 `blender_render_view views=[front,side,iso]`
   看剪影比例，不对先改尺寸表，别急着加细节。
3. **装配对齐**：涵道 `blender_assemble action=align target=Body mode=center axes=yz
   offset=[±0.55,0,0.05]` 左右对称落位（offset 三轴独立生效，axes=yz 时
   x 偏移照样加）；**桨叶必须 `align_by=origin`**——三叶桨包围盒中心≠旋转
   轴心（实测差约 0.035m），按 bbox 对齐会偏心，转起来晃；轮子同理。
   云台 `mode=min axes=z` 挂机身底部；整机 `snap_to_ground` 贴地检查起落架高度。
4. **细节与材质**：色带、进气口、天线、螺丝点缀；深灰哑光
   （roughness 0.7）+ 橙色色带 + 镜头玻璃（glass 预设）。
5. **QA 体检** `blender_mesh_qa triangle_budget=2500`：看总三角面
   （粗模常在 8k–12k，如 9,664）、非流形/松散/法线问题清单，逐个修。
6. **减面** 逐件 `blender_decimate name=Duct_L target_triangles=600`
   （大件分预算：机身 800、双涵道各 600、桨叶云台余量），
   或 join 后整机 `target_triangles=2500`。报告减幅（9,664→2,352 约少 76%）。
   减完 QA 复查 + 渲染对比轮廓，塌了就提高目标重减。
7. **UV 展开** `blender_uv_unwrap method=smart angle_limit=66`，
   覆盖率 0.5–0.85 健康；涵道内壁拉伸明显可单独 cylinder 投影。
   顺序记死：**先减面后 UV**，反了 UV 全碎。
8. **整理**：枢轴 `blender_assemble action=pivot mode=bottom_center`
   （或机身中心，飞控类资产常用几何中心，交付说明写清）、
   命名 `Drone_Body/Duct_L/Rotor_R…`、集合归类、apply_transform。
9. **导出回导** `blender_export preset=godot verify_roundtrip=true`：
   自动导回核对对象数/三角面/尺寸/材质并清理临时对象；
   `verification.ok=true` 才算交付。FBX 给 Unity/Unreal 同理换 preset。
10. **参考图迭代**（有图时）：轮廓轮→结构轮→氛围轮，每轮渲染对比只改一类。

常见翻车：桨叶偏心/旋转晃动 → 对齐时加 `align_by=origin`（bbox 中心不是轴心）；
减面把涵道内壁减穿 → 提高该件预算或 symmetry 减面；
UV 覆盖率 <0.3 → angle_limit 加大到 80 或先三角化；
回导尺寸差 100 倍 → FBX 单位 cm/m，preset 已处理仍差就查 scale；
回导三角面差很多 → 修改器未烘焙（apply_modifiers 保持默认 true）。


## 古典建筑：大教堂 Cathedral（完整配方，v0.7，v0.7.1 实测修正）

一句话示例：「建一座圣彼得式大教堂：宽台阶、科林斯柱廊立面、三角楣、
大穹顶带采光亭、两侧小塔，广场弧形柱廊环抱、中间方尖碑，黄昏光照，
正面广角渲染给我看。」构件是风格化低多边形（抓剪影与比例），
不是测绘复刻；坐标约定：正面朝 -Y、广场在 -Y、原点底部中心。

### 尺寸表（单位米，圣彼得式缩小版）

| 部件 | 尺寸 | 构件 |
| --- | --- | --- |
| 台阶 | 宽 32，7 级 × 高 0.22 × 踏面 0.55，台基顶 z=1.54 | `stairs` |
| 正立面 | 宽 36 × 高 15，2 层 7 开间，拱窗发光 | `facade glow=true` |
| 门廊柱廊 | 9 柱，间距 4，柱高 11，半径 0.65，科林斯 | `colonnade` |
| 三角楣 | 宽 33 × 高 3.6，坐在柱廊檐部上（z≈13.7） | `pediment` |
| 中殿 | 30 × 30 × 高 13，双坡屋顶，侧立面各一 | `facade`×2 + 盒体 |
| 大穹顶 | 半径 8，鼓座高 4.4，16 肋，采光亭+十字，顶高约 42 | `dome` |
| 双塔 | 塔身 6.4×6.4×19，拱窗洞+栏杆+小穹顶半径 2.9 | `arch`+`balustrade`+`dome` |
| 广场柱廊 | 左右弧臂半径 30、扫角 64°、11 柱高 7，多立克 | `colonnade arc_radius=30` |
| 方尖碑 | 总高 13，柱身底宽 1.7，广场中心 y=-42 | `obelisk` |

### 步骤（顺序：台阶→立面→柱廊→中殿→穹顶→双塔→广场）

1. **地面与台基**：广场铺装圆盘（半径 58）+ 台基盒体（46×34×1.54），
   `stairs steps=7 width=32 location=[0,-6.9,0]` 低端朝广场（-Y）。
2. **立面**：`facade width=36 height=15 floors=2 bays=7 glow=true
   location=[0,-1.5,1.54]`；侧立面 `width=30 height=13` 旋转 ±90°
   贴中殿两侧（x=±15.5）。立面背后是实墙，贴主体正好。
3. **门廊**：`colonnade count=9 spacing=4 height=11 radius=0.65
   style=corinthian location=[0,-4.6,1.54]`，檐部顶 z≈13.7；
   `pediment width=33 height=3.6 location=[0,-4.6,13.7]`；
   柱廊与立面之间补一块门廊顶板盒体，别留缝。
4. **中殿**：盒体 30×30×13（中心 y=14）+ 两块斜置屋面板 + 屋脊；
   穹顶基座盒体 19×19×3.2 放在中殿后段（y=19）。
5. **大穹顶**：`dome radius=8 drum_height=4.4 ribs=16 glow=true
   location=[0,19,18.74]`（原点在鼓座底，z=基座顶面）。
   铜绿色 `dome_color` 默认 #64857a；想要石色穹顶传石材色。
6. **双塔**：x=±20.5 塔身盒体，`arch` 做钟楼拱窗洞贴塔正面，
   `balustrade` 围塔顶，`dome radius=2.9` 扣塔顶。
7. **广场**：弧形柱廊圆心对准广场中心 C=(0,-42)——
   `arc_radius=30 arc_angle=64 count=11 height=7`，左右臂
   `rotation_z=∓58°`。定位公式（v0.7.1 写死，别再自己推）：
   弧柱廊构件原点不在圆心，圆心在构件 +Y 方向 arc_radius 处，
   所以 `loc = C - Rot(θ)·(0, R)`，θ 为 rotation_z、R=arc_radius。
   数值例子：C=(0,-42)、R=30 → θ=+58° 时 loc≈(25.44,-57.9,0)，
   θ=-58° 时 loc≈(-25.44,-57.9,0)，两臂对称环抱。
   方尖碑用 `obelisk height=13 base_width=1.7 location=[0,-42,0]`
   ——**y=-42 偏移写死**，漏了它会落在原点跑进中殿里被吞掉，
   广场只剩基座（v0.7.0 实测坑）；也别拿 `column style=plain`
   圆柱冒充方尖碑，v0.7.1 起有专用 kind。
   两侧 `arch` 做广场侧门，`balustrade` 围台基前缘。
8. **氛围与机位**：`blender_atmosphere preset=sunset fog=false
   sun_azimuth=-32 sun_elevation=22`（低角度长阴影、暖窗发光）；
   正面广角机位 **(0,-108,40) 看向 (0,-22,9)、镜头 24mm**
   （v0.7.0 的 33mm 机位在弧形柱廊处水平半宽仅约 18.7m，
   柱廊全在画外只剩影子，实测补 24mm 才拍全环抱）；
   侧俯瞰 (66,-58,34) 看向 (0,8,13) 查穹顶与弧形柱廊平面关系。
   至少渲染两角度再交付。
9. **局部修正**：用户指着某处说「这里不对」时，先
   `blender_marker action=place location=[x,y,z] radius=22` 放坐标
   标尺，看回报的附近物体清单再动手，修完 `action=clear`。
   radius 别用 8：每个 prop 是 joined 单对象、包围盒巨大，
   在穹顶处 radius=8 只回报穹顶自己；放大到 22 才看得到
   基座、屋脊、屋面板、中殿。回报里 `center_distance`
   （到包围盒中心距离）比 `distance`（到包围盒最近距离，
   大件常为 0）更能分远近，已按它排序。

常见翻车：穹顶悬空/沉进屋顶 → dome 原点在鼓座底，z 必须等于
基座顶面；柱廊檐部与三角楣错位 → pediment 的 z = 台基顶+0.3+
柱高+0.86；弧形柱廊开口朝反 → 圆心在 +Y 方向 arc_radius 处，
先算圆心再旋转；立面窗朝里 → facade 正面朝 -Y，旋转侧立面时
左右别弄反（左侧 rotation_z=-90、右侧 +90 时窗朝外）。

## 国风庭院 Chinese Courtyard（完整配方，v0.8）

参考国风庭院「白模 VS 渲染」叙事：飞檐楼亭 + 月洞门 + 假山 +
莲池 + 石灯笼 + 清晨体积光。诚实边界：叶片是低多边形团块、
瓦面是凹曲面网格+瓦垄线（无瓦片贴图）、水面是低粗糙假反射；
追构图与氛围，近景叶片/材质细节差资产一档。真体积丁达尔
`god_rays=true` 在 Cycles CPU 极慢，终稿在本机 Eevee/GPU 渲；
无头预览可用半透明锥体假光束示意，但交付时必须明说。

### 尺寸表（单位米）

| 部件 | 尺寸 | 工具 |
| --- | --- | --- |
| 重檐亭 | 台基 5.2×5.2，总高约 7.3（height=6.4+宝顶），坐 0.55 高台 | `pavilion layers=2` |
| 月洞门墙 | 宽 8.5 × 高 4.4，门洞半径 1.55 | `moon_gate` |
| 假山 | 主峰高 3.6、占地 4.2；侧峰高 2.2 | `rockery` |
| 莲池 | 半径 5.2，水面 z≈0.12，莲 8 朵/叶 34 | `lotus_pond` |
| 石灯笼 | 高 1.6~1.9，成对沿路 | `stone_lantern` |
| 散屋顶 | 歇山顶宽 8 深 5 高 2.2，盖 facade 墙顶 | `chinese_roof` |

### 步骤（顺序：地面→背景层→亭→月洞门→假山→莲池→中景填充→柳→氛围→机位）

丰富版原则：一池一柳是主角，但环境要满——背景/中景/前景
三层都要有东西，空地是庭院图显假的头号原因。

1. **地面**：苔绿圆盘（半径 30）或 `blender_terrain height=0.6`
   微起伏；石板路用扁圆柱逐块铺（池边→亭台阶），路边散
   `grass` 草丛和落花瓣小圆片。
2. **背景层**：`bamboo_fence length=16 height=1.9` 沿后场
   横贯做边界（可两段折角）；篱后远树林剪影——`tree
   style=round/pine` 大号暗色成排压在篱外（只做剪影，
   颜色压暗），再远一层低多边形远山（大锥/地形隆起、
   青灰色）收天际线。背景树不算「种树抢戏」，是布景。
3. **亭**：`pavilion size=5.2 height=6.4 layers=2
   location=[6.5,6,0.55] rotation_z=-18`，正面台阶朝 -Y，
   旋转后入口对莲池；台基下垫石台盒体。亭内加石桌石凳
   （圆柱+扁盒）点缀，单檐小亭 layers=1。
4. **月洞门**：`moon_gate width=8.5 height=4.4 gate_radius=1.55
   location=[-6.8,7.5,0] rotation_z=14`；门洞底距地约 0.12，
   石板路穿门而过，门后透出竹篱和远树才有「一步一景」。
5. **假山组团**：`rockery size=4.2 height=3.6 count=9` 亭前
   主峰 + 侧峰 + 池边小石组三处呼应，山脚塞 `shrub`
   灌木和 `grass`，别让假山光秃秃立在草地上。
6. **莲池+前景**：`lotus_pond radius=5.2 lotus_count=12
   leaf_count=48 location=[-2.2,-3.4,0]` 前景占画下三分
   之一；池岸一圈 `reed` 芦苇（count/height 换 seed 错落，
   靠柳一侧密、对岸疏）、`rock` 池边岩石半埋水线、
   `flower` 点缀；水面低粗糙假反射吃到柳丝和亭的倒影感。
7. **中景填充**：`shrub` 灌木丛沿墙脚/路边/亭基成组
   （radius 0.7~1.2 换 seed）、`stone_lantern` 成对沿路
   （高 1.9/1.6，发光芯是暖色锚点）、草地 `grass` 散布
   几百株压满空地、落花瓣（粉色小圆片散在池边路面上）、
   天空几只飞鸟小点（两片三角翼面片）添生气。
8. **树**：一池一柳——庭院只留池边一颗大柳树框景，
   不要满院种树，构图靠这一棵（背景剪影树除外）。
   默认即大柳量级（高约 8m、冠幅约 10m、喷泉圆顶冠、
   柳丝分层成簇外层垂近地面），`tree style=willow` 放
   池岸，柳丝探向水面做前景遮挡；`wind`（默认 0.45）/
   `wind_angle` 让柳丝静态朝下风向飘移，`sway=true` 再加
   120 帧摆动动画。柳丝密度/长度调 `strand_count`
   （默认 900）/`strand_length`，主枝数 `branches`
   （默认 6），倾斜 `lean`（默认 0.5）。
9. **氛围与机位**：`blender_atmosphere preset=morning_garden
   fog=false sun_azimuth=-38 sun_elevation=16`（暖阳低角度、
   青绿暗部）；要真光束加 `god_rays=true` 并切 Eevee/GPU，
   CPU 渲染别开。机位拉远保证整棵柳入画、月洞门圆洞
   可见、亭子不被柳帘挡：低角度约 (-9,-23,5.5) 看向
   (0.5,3,2.6)、32mm，柳+莲池+亭+竹篱远山四层纵深。
10. **白模对照**：同机位把全部材质换白、隐藏假光束再渲一张，
    白模 VS 渲染对照交付——轮廓先立住，光影再说话。

常见翻车：树长在屋顶上 → avoid_radius 太小；道路被地形埋掉 → 道路 z 抬到 0.05
或加大 flat_radius；画面发灰 → atmosphere 默认已设 Standard，若被改回 AgX 颜色会变淡；
视口里看着平 → 切材质预览（Z 键），实色模式不显示光影；导出比例不对 → 场景单位保持米。

## 赛博朋克场景：花海地铁 Bloomline（完整配方）

一句话示例：「用 Blender 搭一个赛博朋克花海地铁站：站台带屏蔽门和发光站名牌、
一列粉色色带的列车停在轨道上、轨道两侧和站台边铺满发光的粉紫花海、霓虹灯牌、
深蓝紫夜景氛围，站台低机位渲染给我看。」

先说清边界：这是**风格化复刻**同类场景的构成与氛围（站台+列车+花海+霓虹），
不是逐帧还原某个原作视频；人物、复杂贴图/海报细节、写实材质不在范围内。
出片靠的是真实比例 + 发光件 + 氛围光 + 机位，这四样齐了就很像。

### 尺寸表（真实地铁比例，单位米）

- 轨距 1.435，轨面高 0.42（道砟+轨枕+钢轨）；列车宽 2.8、高 3.8、单节长 18；
- 站台长 60、深 6，台面高 1.47（高出轨面 1.05，与车门地板对齐）；
- 站台前缘距轨道中心 1.6（车体半宽 1.4 + 0.2 间隙）→ 站台 location y=4.6；
- 屏蔽门高 2.3、吊顶高约 5.6、拱顶半径 7（罩住轨道+站台，圆心 y=2）。

### 步骤（顺序：轨道→站台→列车→花海→霓虹→氛围→机位）

1. **轨道** `blender_prop kind=track name=Track length=84` ——道砟床、轨枕阵列、
   双钢轨金属面，轨面 z=0.42。想要第三轨加 `third_rail=true`。
2. **站台** `blender_prop kind=station_platform name=Platform location=[0,4.6,0]
   length=60 sign_text="花海站 BLOOMLINE" accent_color=#ff4fa3`
   ——屏蔽门玻璃+顶部霓虹灯带、黄警戒线、立柱、吊顶灯带、广告灯箱、
   双面发光站名牌、长椅，自带粉/白/青三盏点光。地面先铺一块深色大平面
   （`blender_create_primitive kind=plane` scale 到 90×30，材质 #1a1d26）
   接住花海和阴影，不然花浮在虚空里。
3. **列车** `blender_prop kind=train name=Train location=[-2,0,0.42] cars=3
   accent_color=#ff4fa3 sign_text=BLOOMLINE` ——原点在轨面所以 z=0.42；
   发光车窗带、车门、转向架轮对、受电弓、车头流线+车灯+目的地牌。
   车头朝 +X；想让列车「进站」感，车头探出站台一端（x 偏移 +6 左右）。
4. **花海**（点缀层放大版，粉/紫/白发光花）：
   - 源：`blender_prop kind=flower name=GlowFlower location=[0,0,-50] glow=true
     height=0.55`（glow 花瓣自带 Emission，散布换色仍保持发光）；
   - 轨道外侧花带：`blender_scatter source=GlowFlower count=900 center=[0,-4.5,0]
     area_size=[76,5] align_ground=false seed=12 scale_range=[0.9,1.9]`；
   - 站台边花带：`blender_scatter source=GlowFlower count=500 center=[0,1.9,1.47]
     area_size=[58,0.9] align_ground=false seed=13 scale_range=[0.7,1.3]`
     （z=台面高，花沿屏蔽门前一线铺开，是画面记忆点）；
   - 再散布普通花/草打底：`kind=flower glow=false` 与 `kind=grass` 各几百株
     混在发光花之间，避免满屏一个亮度。总量控制在 2000 株内，
     超了视口明显变卡（上限 5000 是给渲染机留的）。
5. **霓虹灯牌** `blender_prop kind=neon_sign text="花海地铁 BLOOMLINE"
   color=#ff4fa3 size=1.3 location=[-16,6.85,2.2]` 挂站台后墙前方；
   再一块青色 `text="赛博朋克 CYBER" color=#22d3ee location=[16,6.85,2.2]`
   粉青对撞是赛博感核心。注意 y 避让：站台后墙面在 y=7.30–7.60，
   霓虹牌放 y=7.6 会把发光字整个嵌进墙里看不见，牌面须前移到 y≈6.85
   （墙面前方约 0.45）；站台 depth 改了按「后墙面 y − 0.75」重算。中文等字自动加载系统字体，无中文字体时退默认字体。
6. **拱顶（可选，地下站氛围）** `blender_prop kind=tunnel_arch length=76
   radius=7.5 location=[0,2,0] accent_color=#22d3ee` ——半圆柱壳+发光环。
   开放式地面站就跳过，换 `blender_atmosphere preset=bloom_dusk` 走黄昏花海版。
7. **氛围** `blender_atmosphere preset=cyberpunk` ——深蓝紫环境、粉/青/紫
   霓虹点光、紫雾、Standard 保饱和。黄昏版用 `preset=bloom_dusk`。
8. **机位与自检**：站台低机位沿轨道透视最出片——相机放站台一端
   （x≈-26, y≈3.2, z≈2.0）朝 +X 望向列车与花海，焦段偏广角；
   `blender_render_view views=["iso","front"]` 先看整体与站台面，
   再按上面机位单独渲染一张。检查：列车轮底是否贴轨面（z=0.42）、
   车门与屏蔽门是否大致对位、花是否穿进轨道/站台台体、站名牌字是否完整。
9. **导出** `blender_export preset=godot`（GLB 保留发光材质与顶点色）；
   雾与霓虹点光是 Blender 侧氛围，引擎里需重设，导出前心里有数。

常见翻车：列车悬空/沉轨 → train location z 没给 0.42；站台与列车重叠 →
站台 y 不是 4.6（depth 改了要按 y=1.6+depth/2 重算）；花海一片死亮 →
发光花与普通花/草混散、glow_strength 降到 1.0–1.4；站名牌变方块 →
系统无中文字体，sign_text 改拼音/英文或装 Noto Sans CJK；画面发灰 →
atmosphere 已设 Standard，别切回 AgX；视口里没霓虹感 → 切材质预览（Z 键），
实色模式不显示发光与光影。

## 从粗模到成品：装配 → QA → 减面 → UV → 导出回导（完整工序）

一句话示例：「建一架双涵道巡检无人机，机身长 1.2 米，左右涵道带三叶桨、
底部云台相机，深灰哑光+橙色色带；减面到 2500 三角面以内，展开 UV，
导出 Godot 用的 GLB 并回导验证。」灯塔、载具、道具同理——
先按参考图拆解（轮廓/比例/材质/光影），再走下面工序。
经验总纲见 `skill/SKILL.md`（3D 美术 Skill）。

### 面数预算（三角面，先定再建）

| 用途 | 单件道具 | 角色/载具 |
| --- | --- | --- |
| 手游 | 300–2,000 | 3,000–15,000 |
| 主机/PC 独立游戏 | 1,000–8,000 | 10k–60k |
| 影视/渲染图 | 不设硬上限 | — |

### 步骤

1. **拆解与尺寸表**：机身 1.2×0.35×0.25、涵道外径 0.42/内径 0.36、
   桨叶 3 片、云台球径 0.12、起落架高 0.18。预算 2,500 三角面。
2. **大形拼装**：机身 cube 倒角、涵道用 `blender_lathe` 车削环形截面
   或 torus+圆柱布尔、桨叶一片建好 `blender_array` 径向 3 份、
   云台 sphere+镜头 cylinder。先 `blender_render_view views=[front,side,iso]`
   看剪影比例，不对先改尺寸表，别急着加细节。
3. **装配对齐**：涵道 `blender_assemble action=align target=Body mode=center axes=yz
   offset=[±0.55,0,0.05]` 左右对称落位（offset 三轴独立生效，axes=yz 时
   x 偏移照样加）；**桨叶必须 `align_by=origin`**——三叶桨包围盒中心≠旋转
   轴心（实测差约 0.035m），按 bbox 对齐会偏心，转起来晃；轮子同理。
   云台 `mode=min axes=z` 挂机身底部；整机 `snap_to_ground` 贴地检查起落架高度。
4. **细节与材质**：色带、进气口、天线、螺丝点缀；深灰哑光
   （roughness 0.7）+ 橙色色带 + 镜头玻璃（glass 预设）。
5. **QA 体检** `blender_mesh_qa triangle_budget=2500`：看总三角面
   （粗模常在 8k–12k，如 9,664）、非流形/松散/法线问题清单，逐个修。
6. **减面** 逐件 `blender_decimate name=Duct_L target_triangles=600`
   （大件分预算：机身 800、双涵道各 600、桨叶云台余量），
   或 join 后整机 `target_triangles=2500`。报告减幅（9,664→2,352 约少 76%）。
   减完 QA 复查 + 渲染对比轮廓，塌了就提高目标重减。
7. **UV 展开** `blender_uv_unwrap method=smart angle_limit=66`，
   覆盖率 0.5–0.85 健康；涵道内壁拉伸明显可单独 cylinder 投影。
   顺序记死：**先减面后 UV**，反了 UV 全碎。
8. **整理**：枢轴 `blender_assemble action=pivot mode=bottom_center`
   （或机身中心，飞控类资产常用几何中心，交付说明写清）、
   命名 `Drone_Body/Duct_L/Rotor_R…`、集合归类、apply_transform。
9. **导出回导** `blender_export preset=godot verify_roundtrip=true`：
   自动导回核对对象数/三角面/尺寸/材质并清理临时对象；
   `verification.ok=true` 才算交付。FBX 给 Unity/Unreal 同理换 preset。
10. **参考图迭代**（有图时）：轮廓轮→结构轮→氛围轮，每轮渲染对比只改一类。

常见翻车：桨叶偏心/旋转晃动 → 对齐时加 `align_by=origin`（bbox 中心不是轴心）；
减面把涵道内壁减穿 → 提高该件预算或 symmetry 减面；
UV 覆盖率 <0.3 → angle_limit 加大到 80 或先三角化；
回导尺寸差 100 倍 → FBX 单位 cm/m，preset 已处理仍差就查 scale；
回导三角面差很多 → 修改器未烘焙（apply_modifiers 保持默认 true）。


## 古典建筑：大教堂 Cathedral（完整配方，v0.7，v0.7.1 实测修正）

一句话示例：「建一座圣彼得式大教堂：宽台阶、科林斯柱廊立面、三角楣、
大穹顶带采光亭、两侧小塔，广场弧形柱廊环抱、中间方尖碑，黄昏光照，
正面广角渲染给我看。」构件是风格化低多边形（抓剪影与比例），
不是测绘复刻；坐标约定：正面朝 -Y、广场在 -Y、原点底部中心。

### 尺寸表（单位米，圣彼得式缩小版）

| 部件 | 尺寸 | 构件 |
| --- | --- | --- |
| 台阶 | 宽 32，7 级 × 高 0.22 × 踏面 0.55，台基顶 z=1.54 | `stairs` |
| 正立面 | 宽 36 × 高 15，2 层 7 开间，拱窗发光 | `facade glow=true` |
| 门廊柱廊 | 9 柱，间距 4，柱高 11，半径 0.65，科林斯 | `colonnade` |
| 三角楣 | 宽 33 × 高 3.6，坐在柱廊檐部上（z≈13.7） | `pediment` |
| 中殿 | 30 × 30 × 高 13，双坡屋顶，侧立面各一 | `facade`×2 + 盒体 |
| 大穹顶 | 半径 8，鼓座高 4.4，16 肋，采光亭+十字，顶高约 42 | `dome` |
| 双塔 | 塔身 6.4×6.4×19，拱窗洞+栏杆+小穹顶半径 2.9 | `arch`+`balustrade`+`dome` |
| 广场柱廊 | 左右弧臂半径 30、扫角 64°、11 柱高 7，多立克 | `colonnade arc_radius=30` |
| 方尖碑 | 总高 13，柱身底宽 1.7，广场中心 y=-42 | `obelisk` |

### 步骤（顺序：台阶→立面→柱廊→中殿→穹顶→双塔→广场）

1. **地面与台基**：广场铺装圆盘（半径 58）+ 台基盒体（46×34×1.54），
   `stairs steps=7 width=32 location=[0,-6.9,0]` 低端朝广场（-Y）。
2. **立面**：`facade width=36 height=15 floors=2 bays=7 glow=true
   location=[0,-1.5,1.54]`；侧立面 `width=30 height=13` 旋转 ±90°
   贴中殿两侧（x=±15.5）。立面背后是实墙，贴主体正好。
3. **门廊**：`colonnade count=9 spacing=4 height=11 radius=0.65
   style=corinthian location=[0,-4.6,1.54]`，檐部顶 z≈13.7；
   `pediment width=33 height=3.6 location=[0,-4.6,13.7]`；
   柱廊与立面之间补一块门廊顶板盒体，别留缝。
4. **中殿**：盒体 30×30×13（中心 y=14）+ 两块斜置屋面板 + 屋脊；
   穹顶基座盒体 19×19×3.2 放在中殿后段（y=19）。
5. **大穹顶**：`dome radius=8 drum_height=4.4 ribs=16 glow=true
   location=[0,19,18.74]`（原点在鼓座底，z=基座顶面）。
   铜绿色 `dome_color` 默认 #64857a；想要石色穹顶传石材色。
6. **双塔**：x=±20.5 塔身盒体，`arch` 做钟楼拱窗洞贴塔正面，
   `balustrade` 围塔顶，`dome radius=2.9` 扣塔顶。
7. **广场**：弧形柱廊圆心对准广场中心 C=(0,-42)——
   `arc_radius=30 arc_angle=64 count=11 height=7`，左右臂
   `rotation_z=∓58°`。定位公式（v0.7.1 写死，别再自己推）：
   弧柱廊构件原点不在圆心，圆心在构件 +Y 方向 arc_radius 处，
   所以 `loc = C - Rot(θ)·(0, R)`，θ 为 rotation_z、R=arc_radius。
   数值例子：C=(0,-42)、R=30 → θ=+58° 时 loc≈(25.44,-57.9,0)，
   θ=-58° 时 loc≈(-25.44,-57.9,0)，两臂对称环抱。
   方尖碑用 `obelisk height=13 base_width=1.7 location=[0,-42,0]`
   ——**y=-42 偏移写死**，漏了它会落在原点跑进中殿里被吞掉，
   广场只剩基座（v0.7.0 实测坑）；也别拿 `column style=plain`
   圆柱冒充方尖碑，v0.7.1 起有专用 kind。
   两侧 `arch` 做广场侧门，`balustrade` 围台基前缘。
8. **氛围与机位**：`blender_atmosphere preset=sunset fog=false
   sun_azimuth=-32 sun_elevation=22`（低角度长阴影、暖窗发光）；
   正面广角机位 **(0,-108,40) 看向 (0,-22,9)、镜头 24mm**
   （v0.7.0 的 33mm 机位在弧形柱廊处水平半宽仅约 18.7m，
   柱廊全在画外只剩影子，实测补 24mm 才拍全环抱）；
   侧俯瞰 (66,-58,34) 看向 (0,8,13) 查穹顶与弧形柱廊平面关系。
   至少渲染两角度再交付。
9. **局部修正**：用户指着某处说「这里不对」时，先
   `blender_marker action=place location=[x,y,z] radius=22` 放坐标
   标尺，看回报的附近物体清单再动手，修完 `action=clear`。
   radius 别用 8：每个 prop 是 joined 单对象、包围盒巨大，
   在穹顶处 radius=8 只回报穹顶自己；放大到 22 才看得到
   基座、屋脊、屋面板、中殿。回报里 `center_distance`
   （到包围盒中心距离）比 `distance`（到包围盒最近距离，
   大件常为 0）更能分远近，已按它排序。

常见翻车：穹顶悬空/沉进屋顶 → dome 原点在鼓座底，z 必须等于
基座顶面；柱廊檐部与三角楣错位 → pediment 的 z = 台基顶+0.3+
柱高+0.86；弧形柱廊开口朝反 → 圆心在 +Y 方向 arc_radius 处，
先算圆心再旋转；立面窗朝里 → facade 正面朝 -Y，旋转侧立面时
左右别弄反（左侧 rotation_z=-90、右侧 +90 时窗朝外）。

## 国风庭院 Chinese Courtyard（完整配方，v0.8）

参考国风庭院「白模 VS 渲染」叙事：飞檐楼亭 + 月洞门 + 假山 +
莲池 + 石灯笼 + 清晨体积光。诚实边界：叶片是低多边形团块、
瓦面是凹曲面网格+瓦垄线（无瓦片贴图）、水面是低粗糙假反射；
追构图与氛围，近景叶片/材质细节差资产一档。真体积丁达尔
`god_rays=true` 在 Cycles CPU 极慢，终稿在本机 Eevee/GPU 渲；
无头预览可用半透明锥体假光束示意，但交付时必须明说。

### 尺寸表（单位米）

| 部件 | 尺寸 | 工具 |
| --- | --- | --- |
| 重檐亭 | 台基 5.2×5.2，总高约 7.3（height=6.4+宝顶），坐 0.55 高台 | `pavilion layers=2` |
| 月洞门墙 | 宽 8.5 × 高 4.4，门洞半径 1.55 | `moon_gate` |
| 假山 | 主峰高 3.6、占地 4.2；侧峰高 2.2 | `rockery` |
| 莲池 | 半径 5.2，水面 z≈0.12，莲 8 朵/叶 34 | `lotus_pond` |
| 石灯笼 | 高 1.6~1.9，成对沿路 | `stone_lantern` |
| 散屋顶 | 歇山顶宽 8 深 5 高 2.2，盖 facade 墙顶 | `chinese_roof` |

### 步骤（顺序：地面→亭→月洞门→假山→莲池→灯笼→树→氛围→机位）

1. **地面**：苔绿圆盘（半径 26）或 `blender_terrain height=0.6`
   微起伏；石板路用扁圆柱逐块铺（池边→亭台阶）。
2. **亭**：`pavilion size=5.2 height=6.4 layers=2
   location=[6.5,6,0.55] rotation_z=-18`，正面台阶朝 -Y，
   旋转后入口对莲池；台基下垫石台盒体。单檐小亭 layers=1。
3. **月洞门**：`moon_gate width=8.5 height=4.4 gate_radius=1.55
   location=[-6.8,7.5,0] rotation_z=14`；门洞底距地约 0.12，
   石板路穿门而过才有「一步一景」。
4. **假山**：`rockery size=4.2 height=3.6 count=9` 亭前错落，
   侧峰小一号呼应；换 seed 换堆法，苔藓色自动混。
5. **莲池**：`lotus_pond radius=5.2 lotus_count=8 leaf_count=34
   location=[-2.2,-3.4,0]` 前景占画下三分之一；池边散
   `grass/flower` 补细节。
6. **石灯笼**：`stone_lantern height=1.9/1.6` 成对沿路，
   发光芯+点光，清晨氛围里是暖色锚点。
7. **树**：一池一柳——庭院只留池边一颗大柳树框景，
   不要满院种树，构图靠这一棵。默认即大柳量级（高约
   7m、冠幅约 10m、垂帘包干），`tree style=willow` 放
   池岸，柳丝探向水面做前景遮挡；`wind`（默认 0.45）/
   `wind_angle` 让柳丝静态朝下风向飘移，`sway=true` 再加
   120 帧摆动动画。柳丝密度/长度调 `strand_count`
   （默认 880）/`strand_length`，主枝数 `branches`
   （默认 6），倾斜 `lean`（默认 0.5）。背景只用假山
   和石灯笼压边，不再加任何树。
8. **氛围与机位**：`blender_atmosphere preset=morning_garden
   fog=false sun_azimuth=-38 sun_elevation=16`（暖阳低角度、
   青绿暗部）；要真光束加 `god_rays=true` 并切 Eevee/GPU，
   CPU 渲染别开。机位低角度（-8,-19.5,5）看向
   (1.5,3.5,2.2)、32mm，大柳垂帘+莲池+亭形成三层纵深。
9. **白模对照**：同机位把全部材质换白、隐藏假光束再渲一张，
   白模 VS 渲染对照交付——轮廓先立住，光影再说话。

常见翻车：亭子入口背对池子 → pavilion 正面朝 -Y，先算
rotation_z 再放；月洞门门洞被石板堵住 → 门洞底 0.12，
石板厚度别超；莲池水面和地面共面闪烁 → 池原点 z=地面，
水面自带 0.12 高度别再抬；god_rays 开着 CPU 渲一夜 →
关掉用假光束预览，终稿本机 Eevee/GPU。
