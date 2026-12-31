# 60 种水生虫与生质迪娅

按 1.1.33502 离线资料，**23 处鱼群、22 个钓鱼房间** 是覆盖 60 种的静态下界。表中方案先用普通饵收 41 种，交付后领齐两份奖励，保留普通饵进海渊。这样可把海渊安排在一次航行内，全程换饵两次，回庄园交付两趟。若重复品占满 99 个网位，必须提前交付。第 22 站 `Dock_05` 的静态地形无法支持表中投距，建议按下文分池补齐。

[规划器](fishroute.py) 每次根据传入的快照返回一个目标。[物种表](水生虫.md) 提供名称和编号。[海湾攻略](海湾攻略.md) 列出领工具、开航点和首领战前置。这里没有跨房操控、按键、存档、安装、网络或会话目录访问。

## 先拿卧房钥匙

只追求先交 36 种时，推荐 `compact`。前七站按[海湾普通饵路线](HARBOR_ROUTE.md)凑 22 种。回庄园交付，核实逐种 `given` 和 `hasLavaLure`，**暂时保留普通饵**。从纺络湾进大陆，在腐殖渠补 55、56，壳木林钟道补 38、39、49，灰沼补 33–35。到 30 种后在 `Bellway_03` 长椅换熔岩饵，去 `Bone_East_07` 补 25、28、30、31，再去 `Bone_East_01` 补 26、27。回庄园交齐 36 种，继续对话确认钥匙。两处熔岩投线、一段高差很大的返程和其余断点见[内陆路线](INLAND_ROUTE.md)。

另外两种选项用于核对日志的十组下界。`journal` 后三站依次为灰沼、`Shellwood_02`、`Dock_05`，新增 4、3、7 种。49 号只计一次，25 号能在熔岩池钓到。`ten` 把壳木林下层移到同组的 `Shellwood_16`。两条都需要另行证实最后一池能投。去除 5 种蓝血饵限定后，只有一个不同的七种集合，其余集合至多四种。穷举可同时互不相交的四种集合最多三个，因此九组最多覆盖 `7 + 3×4 + 5×3 = 34` 种。普通饵六组最多 21 种。

```powershell
python -B .\fishroute.py --key-route
python -B .\fishroute.py --key-route --variant journal
python -B .\fishroute.py --key-route --variant ten --early-moor
```

`plan(snapshot, goal="key", variant="compact")` 和 `--stdin --goal key` 每次只给下一目标。若米戈还没开放海渊，可加 `early_moor=True` 或 `--early-moor`，把灰沼改到第五站，第二轮先补海渊入口右池。此时首轮会进入大陆。提前从别处补齐同种会减少后续目标，达到 22 或 36 时优先交付。仅持有不计算奖励，凑够 36 种后仍需实际交齐并核实钥匙或蓝血饵标记，才返回 `key_ready`。之后用 `goal="full"` 继续补缺。

## 60 种静态覆盖表

先在 `Bay_Mansion_Interior` 找斯克拉奇 (361.08,42.62) 领投线器、网和饵，再到上层 `Bay_Mansion_Interior_top` 长椅 (358.08,67.14) 装红槽、选普通饵。表中只列该站新增的种类。坐标指鱼饵入水范围，站位要另找安全岸边。

| 站 | 房间 | 新增编号 | 累计 | 位置或前置 |
|---:|---|---|---:|---|
| 1 | `Bay_Mansion` | 03、04、07 | 3 | 庄园外海，水面 y≈3.6 |
| 2 | `Bay_Island_Twins` | 01、02 | 5 | 双子岛 |
| 3 | `Bay_Island_Clam` | 05、06、11 | 8 | 蛤咬湾，顺便确认加莫加航点 |
| 4 | `Bay_Island_Test` | 08–10 | 11 | 尖滩礁，左、中、右任一池 |
| 5 | `Bay_04` | 50–52、54 | 15 | `Bay_01 → Bay_03 → Bay_04`，绿水 x≈15–34 或 88–108 |
| 6 | `Bay_06` | 53 | 16 | 回港经 `Bay_02` 左口，x≈8–75 |
| 7 | `Aqueduct_05` | 57–59 | 19 | 右侧苍湖 x≈189–328，先检查条件水面 |
| 8 | `Aqueduct_05` | 55、56 | 21 | 左侧腐殖渠 x≈13–40 |
| 9 | `Bonegrave` | 23–25 | 24 | `Bellway_01 → Bonetown → Bonegrave`，右池 |
| 10 | `Weave_07` | 40 | 25 | `Bonetown → Tut_01 → Tut_01b → Weave_04 → Weave_02 → Weave_07` |
| 11 | `Sprintmaster_Cave` | 32 | 26 | 从 `Bellway_03` 经远野进洞，浅水 x≈90–182，核对灵丝升腾 |
| 12 | `Greymoor_16` | 33–35、49 | 30 | 从 `Bellway_04` 进房，x≈32–90 |
| 13 | `Wisp_02` | 36 | 31 | `Bellway_04 → Greymoor_05 → Greymoor_06 → Wisp_04 → Wisp_02` |
| 14 | `Shellwood_16` | 37–39 | 34 | `Shellwood_19 → Shellwood_03 → Shellwood_16` |
| 15 | `Slab_03` | 45 | 35 | `Slab_06 → Slab_05 → Slab_03` |
| 16 | `Peak_05e` | 46–48 | 38 | 经 `Slab_16 → Peak_01 → Peak_02`，选 `Peak High` 高池 y≈39.4。低池无 48 |
| 17 | `Arborium_09` | 60 | 39 | `Bellway_City → Arborium_Tube → Arborium_01 → Arborium_09`，翠庭实景 x≈38–63 |
| 18 | `Hang_09` | 41、42 | 41 | 回管道经 `Hang_06b → Hang_06 → Hang_08`，优先找静水。42 号天使鳍与首领分开计 |
| 19 | `Bay_Cave_10` | 21、22 | 43 | **第一次交付后继续用普通饵**。最底层 `Bay Kelp Deep`，x≈13–64，y≈6.6 |
| 20 | `Bay_Cave_07` | 15–20 | 49 | **长椅换蓝血饵**。`Bay Kelp Lower`，上池 y≈35.9，下池 y≈3.1 |
| 21 | `Bay_Island` | 12–14 | 52 | 重进 10 号房打完生质迪娅后去加莫加，三处海面均可 |
| 22 | `Dock_05` | 26–31 | 58 | **艇内长椅换熔岩饵**。七种池仅作覆盖证明，建议分池补齐 |
| 23 | `Under_13` | 43、44 | 60 | `Bellway_City → Under_22 → Under_13`。回庄园交齐并领忆痕 |

**分池补齐熔岩种。** `Dock_05` 右侧站位极限约 x=29.715，理论最远只能投到 x=49.615，鱼池左界在 x=107.3。七种 `Lava` 组的动态目标带 `requires_live_arc`，不直接下发单竿选项。用 `plan(snapshot, blocked=["Dock_05"])` 或 `--stdin --block Dock_05` 排除这类大池，改由 `Bone_East_07`、`Bone_East_01`、`Room_Forge` 三处小池补齐。若按表此前已钓 25 号，三站依次新增 28、30、31，然后 26、27，最后 29。这样全表共 25 处鱼群。若已走 `compact`，这三池中只剩 29 号。锻造房仅核对了当地岸位和投距，尚未走通入口。

**苍湖备选。** `Aqueduct_05` 的 `White Lake` 在场景初值中关闭，`Aqueduct_05_festival` 可以叠加同组水面。经过 `Bay_05` 时若见 `White Lake Descent`，就地钓齐 57–59 也可以。这会给静态表多加一个钓鱼房间，鱼群数不变。实地水面优先，不能靠静态表保证可投。

**第一次交付。** 12 种完成仪式，22 种领熔岩饵，36 种领卧房钥匙。这里把符合条件的奖励集中在一次回访期间处理，需逐次对话核对 `given`、`hasLavaLure` 与 `BayMansionAttendantGaveKey`。上层 (390.10,84.61) 开门，(410.44,84.73) 取蓝血饵，确认 `HasLocketLure`。无须立刻换饵。如果主线尚未开放海渊，先核对泅海号首航、远航者记忆、纺络湾袭击和堡垒 12 号房的米戈。

**同一趟海渊完成两个目标。** 从 `Bay_Cave_01 → 09 → 06 → Sub → 04 → 12`，底部破左墙进 10。先钓 21、22。回 12 走中段右门到 07 的长椅 (99.25,40.39) 换蓝血饵。此池普通种没有专属饵限制，蓝血饵可一起补 15–20。再经 12 重进 10，确认 `Bay Kelp Deep Boss`，钓起并击败生质迪娅，拾取深海珍珠。`boss-hooked` 只代表拉起，战胜以 `defeatedBlueAngel` 为准。提前换了蓝血饵且还缺 21、22 时，先回 07 改普通饵再重进。战后普通池可以复核缺项。

**第二次交付。** 在网中加已交种类达到 60 只说明已收齐。需把逐项 `given` 交到 60，再领 `BayMansionAttendantGaveMemento`。`done` 同时要求首领击败标记。平台成就需要另行确认。

## 离线使用

在本目录运行 Python 3.11 及以上。`--reference` 输出 34 项参考步骤，其中 23 项 `kind=fish`。可用同格式的 `fishroute-reference.json` 交给猎人日志工具。以下示例最后一行使用合成快照。

```powershell
$env:PYTHONUTF8=1
python -B .\fishroute.py --reference
python -B -m unittest -v test_fishroute
python -B -c "import json,test_fishroute as t; print(json.dumps(t.snapshot('Bay_Mansion',given={3},net=[7])))" | python -B .\fishroute.py --stdin --deadline 160
```

`fishroute.plan(snapshot, blocked=(), deadline=None)` 可直接接收已在内存中的观测字典。`fishroute.OBSERVE` 列出所需的字段筛选。`state.scene` 与 `room.scene` 须一致，`fish` 必须有完整 60 项 `name/given/bag` 和去重后的 `count`。`bag.tools` 提供投线器归属和装备状态，`progress` 提供饵料、奖励和剧情标记。`waters` 使用未筛饵的 `lure=-1`。缺少本房水面时只能得到静态候选，不会生成单房策略选项。

- `counts.given` 是已交种数，`known` 是已交与持有的并集，`net` 是重复品也计入的总条数，`free` 是空位。每次拾取、换饵、交付、领奖或换房后用更新过的快照重算。
- `kind=fish` 包含 `scene`、`group`、`targets`、`lure`、`bounds`。仅本房观察匹配、工具槽有效且至少有 1 丝时才提供 `angler` 选项。它们适用于[单房规划器](多钓点规划.md)，角色安全、岸边、轨迹和拾取仍由单房策略单独判断。首领目标不提供 `angler` 选项。
- 当前水面能覆盖整站缺种时优先就地补齐。水域使用默认鱼群、余量显示 0 或已知不可用时另选。`blocked` 可传房间名或 `(房间名, 鱼群名)`，命令行用 `--block "Aqueduct_05/White Lake"`。外层须保留尚未恢复的禁用项。`verify_pool`、`verify_access`、`verify_boss` 和 `observe` 均要求复核，不能计为完成。
- `deadline` 按 `room.timer` 的绝对秒数计算。默认不设截止时间，指定后不足 43 秒会暂缓下一竿。预留值参考[单竿策略](单竿策略.md)的调用窗口，游戏时钟与实际耗时可能有差别。高兴趣等待 3–9 秒、低兴趣 10–22 秒都可能接多次轻扯，拾取延迟约 0.10 秒，钓物可能早于 30 秒消失。不可用固定等待代替信号或承诺完成时间，详见[钓鱼信号](钓鱼信号.md)。

## 最少钓点的依据和验证范围

[逐房鱼群](reelbugs-by-scene.json) 有 152 个场景、248 处候选。取 01、04、05、08、13、15、21、23、26、32、34、36、37、40、41、43、45、46、50、53、55、58、60 这 23 种。每处静态候选最多只含其中一种，故至少需要 23 处。去掉 58 后，每个场景也最多只含其余 22 种中的一种。表中路线达到两个下界。普通、蓝血、熔岩三种饵至少需要两次切换。专属种必须先领奖才能钓到，领饵和交齐至少分两次回访。

[离线测试](test_fishroute.py) 按[原始权重表](fishing.json)核对每个目标的正权重与饵料，逐种回放，枚举全部 60 个单独缺项，另用固定种子检查 250 组部分进度。跨房检查使用 [Atlas](../Atlas/README.md) 的门点、长椅和交通表，假设相应站点已开放。模拟假设目标可以成功钓起、拾取和交付。没有证明跨房最短耗时、岸边安全、随机出货、机关通行、NPC 连续发奖或实机成就解锁。
