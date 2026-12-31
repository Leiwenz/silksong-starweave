# 丝之歌离线房间导航

本机 1.1.33502 场景资源调查。Steam 安装目录内的 BuildMetadata.json 标记 revision 33502，UnityPlayer 为 6000.0.61f1。只读取安装资源中的元数据和程序集中已定义的交通站点。未启动游戏或 Steam，未读取存档与成就。这里的启用状态都是资源初值，无法反映当前进度。

## 快速使用

房内落脚点、普通跳、二段跳、冲刺、蹬墙与原生灵丝升腾参考 [原生跳台离线查询](PLATFORMS.md)。跨房间查询继续使用下方命令。

在本目录运行 Python 3.11。查询仅读取本地生成的数据，使用标准库。

```powershell
python -B .\atlas.py Tut_01
python -B .\atlas.py Tut_01 --at 48 6.568 --radius 15 --json
python -B .\atlas.py Aqueduct_05 Bay_01 --first-bay
python -B .\atlas.py Bonetown Bay_02 --first-bay --network bellway
python -B .\atlas.py Bellway_Aqueduct Bay_02 --block Bellway_Aqueduct.right1
python -B .\atlas.py Bay_01 Bay_Island_Clam --boat
python -B .\atlas.py Bay_01 Bay_Armada --network sub
python -B .\atlas.py Tube_Hub Under_22 --network tube
```

- 只有起点时列出房间门和交互点。加 `--at X Y` 后按世界坐标筛选附近对象和地形，默认半径 20。坐标向右、向上增加，切换场景后必须重新定位。
- 两个房间名表示查跨场景路线，忽略大小写。默认 `--mode startup` 使用可配对且初始启用的出口。选 `--mode paired` 只取双向互指的门。选 `--mode all` 允许初始未启用的门。选 `--block 场景.门名` 可避开已知挡路处，可以重复。
- 路线先按跨场景次数排序，同次数优先条件项较少、房内门间直线距离总和较短的路径。该距离没有避墙，也没有模拟移动。即使最短路线只有一扇门，仍可能需要先去别的房间绕到高层。
- `--first-bay` 避开 Shadow_23.right1 回程挡板。默认不假定任何交通网络已开放。可重复传入 `--network bellway`、`--network tube`、`--network sub`，各自假定该线路和目的站已解锁。钟道选择主交互点，剧情也可能改用 Travel Interaction Alt。`--boat` 增加 Bay_01 的出发航线，船费及发现条件需要在游戏里确认。剧情切换不自动加入可走路线。
- `--json` 输出 UTF-8 JSON。找不到符合筛选条件的路线时输出 null 并以状态码 1 退出。

## 关键位置

本版文件里没有 Moss_ 开头的独立场景，起始区域先看 Tut_01、Tut_01b、Tut_02、Tut_03，再看 Mosstown_ 开头的场景。

- Tut_01 初始重生点 (47.945,6.568)，附近地面 x=23–62、y=3。低处左门 left3 通 Tut_02.right2，Tut_02 高门 right1 返回 Tut_01.left2。中层 right2 通 Tut_01b.left2，高层经 Tut_01b.left1 返回 Tut_01.right1。Tut_01 左上 left1 通 Tut_03。各层互通性需按角色实际能力确认。
- Tut_03 从右门进入后，长椅在 (90.404,3.7)，Mossbone Mother 初始点在 (54.774,25.76)，向 Bonetown 的 door1 和首次离开门重叠于 (28.02,16.89)。
- Aqueduct_05 右侧先打金属矿 (328.01,17.21)。矿物的 Control 状态机常规命中计数初值 4，击破后发送 TOOL METAL BREAK。后方墙体 (329.711,17.127) 的 Custom Control 收到该事件后激活。墙体自身命中计数初值也是 4。右门 (331.5,17) 通 Bay_05。Shadow_23 的挡板与 Bay_04 单向墙共用 BayReturnOnewayWall 标记，首次进入建议走 Aqueduct_05 的水道入口。
- Bay_05 下方有三处可破坏墙体。底门 (67.5,-0.5) 通 Bay_02.top1 (203.5,185.5)。Bay_02 的 Present 状态下有 Crest Get Shrine (206.06,168.27) 和转往 Bay_Pirate_Intro 的剧情。
- Bay_01 长椅 (103.22,9.8) 与商店门 (131.21,9.85) 都有不同剧情分支。渡船商人约在 (149.72,11.88)。Bay_Submersible 内的 Machine 在 (27.79,7.839)，top1 的目标随当前停靠位置改变。

## 文件说明

| 文件 | 内容与使用边界 |
|---|---|
| rooms.json、gates.csv、points.csv | 662 场景、1,768 处 TransitionPoint、2,545 条交互等组件记录。JSON 主键是场景名，值含 gates、points。一个对象可有多个组件，以房间和 id 辨别。门的 x、y 是逐级应用父节点缩放和旋转后的对象位置。box 为触发框的世界坐标外接矩形 [左,下,右,上]。dx、dy 为原始 entryOffset，未加入门坐标。active 包含父节点，enabled 是组件开关，inactive 是门自身 isInactive。 |
| graph.json、links.csv | 1,555 条互指门、54 条单向匹配、108 个空目标、45 条动态目标、3 个缺目标场景和 3 个缺目标门。按门记录计数，双向往返各占一条。arrivals 保存所有同名目标候选。目标位置仅为门锚点，角色的最终落点还可能受偏移、剧情、移动对象影响。 |
| terrain/场景名.json | floors 和 ceilings 为地形层分块碰撞边界推算的水平段 [左,右,高度]，已经抵消分块接缝。地形外壳顶面也可能在表内。obstacles 是额外碰撞物的包围框，斜面、多边形、开关门、动态物件不能当成完整实心矩形。圆形和胶囊等未建模的形状记在 stats.otherShapes。markers 记录伤害、血量组件、复位、拾取物等初始坐标，血量组件也可能属于可破坏物。244 个拾取组件中 190 个解析到物品资源名。 |
| special.json、special.csv | 253 个按名称和组件筛选的重要对象、101 条 PlayMaker 跳转动作、8 条船运。跳转动作中 36 条直接匹配到目标门。变量值、对象位置和默认参数都不能证明剧情已经发生。 |
| travel.json、travel.csv | FastTravelScenes 对应的 12 个钟道站、7 个管道站、13 个潜艇站。宝藏岛存在多个剧情版本的落点。 |
| layers.json | 37 条条件叠加场景记录和 232 条与门、物件启用有关的组件记录。reposition 为真时不能照搬叠加场景内的坐标。字段清单不构成完整剧情条件表达式。 |
| status.json、各类 *_status.json | 每轮扫描进度、异常和计数。 |

## 复查与重建

```powershell
python -B .\verify.py
```

如需从相同版本重新扫描，先将环境变量 `SILKSONG_GAME_ROOT` 指向含主程序的游戏安装目录。未设置时使用相对本目录的 `game` 路径。然后按顺序运行下面的命令。程序单进程逐场景读取。提取使用本目录 .libs 中的 UnityPy 1.25.2，交通表还使用本机 ilspycmd。验证固定在 33502 的已知计数上，游戏更新后需要重新核查。

```powershell
python -B .\extract.py
python -B .\terrain.py
python -B .\special.py
python -B .\layers.py
python -B .\travel.py
python -B .\atlas.py --build
python -B .\verify.py
```
