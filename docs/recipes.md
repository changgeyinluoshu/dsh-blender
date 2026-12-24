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

## 游戏场景：低多边形村庄（完整配方）

一句话示例：「用 Blender 搭一个低多边形游戏村庄：起伏地形、一条土路、五栋房子、
散布松树和石头，黄昏光照，渲染给我看，再导出 Godot 用的 GLB。」

按这个顺序走（顺序重要：地形先行，散布才能贴地）：

1. **地形** `blender_terrain size=60 resolution=48 height=4 flat_radius=13 seed=7`
   ——中心压平放村庄，四周起伏，按高度分色（沙/草/岩/雪）。
2. **道路** `blender_prop kind=road points=[[-28,0,0.02],[-10,2,0.02],[8,-2,0.02],[28,0,0.02]] width=3.5`
   ——折线带状路面，略高于地面防穿插。
3. **房子**×5 `blender_prop kind=house`，沿路两侧错开：
   `location=[-9,6,0] rotation_z=170`、`[-3,-7,0] rotation_z=10`、`[4,7,0] rotation_z=185`、
   `[10,-6,0] rotation_z=-8`、`[0,11,0] rotation_z=160`；wall_color/roof_color 每栋换一档
   （奶油/浅蓝/浅粉墙 + 红/棕/灰蓝屋顶），width 4.5–6、wall_height 2.6–3.2 微调。
   正面（门窗）在 -Y 侧，rotation_z 让正面朝路。
4. **路灯**×4 `blender_prop kind=lamp location=[-12,2.5,0]` 等沿路布点，黄昏场景灯光点亮。
5. **围栏** `blender_prop kind=fence location=[-3,-10,0] length=8` 给一栋房子围院子。
6. **散布植被**：先 `blender_prop kind=tree name=Tree location=[0,0,-50]`（藏到地下当源对象，
   或建完移到散布区外），再
   `blender_scatter source=Tree count=140 area_radius=28 avoid_radius=14 seed=3`
   ——避开村庄中心、射线贴地、随机缩放旋转、linked 共享网格。
   石头同理：`blender_prop kind=rock name=Rock` 后
   `blender_scatter source=Rock count=60 area_radius=26 avoid_radius=12 seed=5 collection=Props`。
7. **氛围** `blender_atmosphere preset=sunset`（或 day/night/overcast）。
8. **自检** `blender_render_view views=["iso","top"]`：iso 看整体氛围，top 查布局
   （房子有没有压路、树有没有长进屋里）；有问题调 avoid_radius/位置重散布。
9. **导出** `blender_export preset=godot`（GLB）/ `preset=unity`（FBX）/ `preset=unreal`（FBX 三角化）。

组织约定：对象自动进 Terrain / Buildings / Props / Vegetation / Lighting 集合，
引擎里可按集合分层。散布默认 linked 共享网格——Blender 里改源树全森林跟着变，
导出 GLB 时展开为独立节点，几百棵树文件体积可控，上千棵请考虑引擎侧实例化。

常见翻车：树长在屋顶上 → avoid_radius 太小或房子在平坦区外；道路被地形埋掉 →
道路 z 抬高到 0.05 或加大 flat_radius；黄昏太暗 → atmosphere 换 day 或加 sun_energy；
导出到引擎比例不对 → 确认场景单位为米，preset 已处理轴向，引擎导入缩放保持 1。
