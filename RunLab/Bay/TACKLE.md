# 长椅装备投线器与核对鱼饵

[tackle.py](tackle.py) 离线核对一组观测和人工看图标注，只给出下一步要核对的内容。模块不接入游戏或会话，不读取屏幕，不生成按键，未加入 runner。已有实机记录只覆盖坐姿、关包和潜艇选目的地。工具页、空槽选择、鱼饵面板和退出方式仍需实测。

## 最少的观察

在每次必须核对的节点，将已有观测合在同一批。以下是传给宿主的只读观察词，仍须由宿主检查同房间、在线、空闲、无其他请求和人工接管情况。

```text
room near scan bag waters read=Linecaster,Lure,atBench,respawn snap status
```

最后放 `status`，避免其 `remaining` 还含截图命令。取同一回执的 id、`status.id` 和截图标签。截图在这一帧结束时生成，观测数据在请求处理时生成，如切页动画与数据不一致就停下。下一次采样会覆盖上一批，保存装备前后的必要字段即可。

| 时机 | 判断与停机点 |
|---|---|
| 已经站在长椅旁或已坐稳 | 先记当前纹章、所有工具的 `owned/equipped`、实际绑定和饵。起身状态已经符合要求时一批即可结束。若已坐下且装备和饵正确，无须打开工具页。 |
| 确认已坐在长椅且需要改装 | 仅单独打开工具页，再观察。若仍是坐姿画面、出现设置、页面不明或未稳定，不重复尝试。 |
| 工具页首次稳定 | 逐格核对已解锁红槽。只有空红槽、当前焦点确为投线器且提示是装备时，才考虑一次确认。全满、槽位锁定、提示为替换或卸下时停止。不切纹章，不解锁，不重排，不替换其他工具。 |
| 每次实际变更后 | 立即核对同一纹章、其他工具、全部红槽位置以及投线器和饵的变化。一次确认没有按预期生效时不重按。只换饵时跳过装备动作。已有正确鱼饵时跳过选饵。 |
| 需要选饵 | 必须看清投线器所在槽、饵料面板、目标饵料和选择提示。每次确认后同样复核。 |
| 退出并起身 | 仅按实际画面的退出提示操作。人物恢复站立控制后再核对一次 `bag`、`progress` 与 `waters.slot`。若槽位暂时为 null，可只读刷新一次。仍不匹配就停。 |

不必单独取一次 `fish`、`map` 或大范围进度。每次需要换页、移动焦点或确认时，一次只处理一个明确动作，再看结果。已有证据不足以指定方向、次数、初始焦点或选饵顺序。不要把切页与确认合并。

## 可用证据及限制

- [SilkPad.cs](../Pad/SilkPad.cs) 的状态文本包含 GameState、角色状态和 EventSystem 最多六层路径。现有艇内长椅截图与同批房间记录中，角色坐稳时为 `PLAYING`、`lock air>`，且 `enabledStates` 仍含 `falling`，按键采样为 `F`、速度为零。坐稳和起身两种记录都残留 `/NewPauseMenuScreen/Container/Controls/ContinueButton`。该路径不能证明当前焦点。真实暂停、自动暂停、设置、按键映射或存档菜单一律停止。
- 已在两个房间的 `scan` 记录确认 `/Inventory|Inventory Control|Closed`。其他状态名、工具页是否保持 PLAYING、长椅是否提供公开 `atBench` 字段尚无实证。重生点只说明休息记录，必须有同批坐姿画面。若画面明确但状态矛盾，保留相关行和截图排查，先停止。
- [Observe.cs](../Pad/Observe.cs) 输出当前纹章 `bag.CurrentCrestID`，每个工具的 `name/type/owned/equipped/uses`。它没有给全套装备的槽位顺序、光标指向或空槽数量。消耗品余量可能随长椅补给改变，核对装备时比较工具名称、持有和装备状态。完整红槽位置依靠画面核对，无法独立证明其他工具从未被移动。
- [FishingWaters.EquippedSlot](FishingDrive.cs) 读取当前可用的攻击工具绑定，`f/uf/df` 分别指中立、上、下。工具未激活、绑定重建中可能返回 null，已激活却没有投线器会返回 `none`。不能从工具列表顺序推定按键。此时也不要试按工具键。
- `LinecasterToolState` 必须是整数 0、1、2，分别为普通、熔岩、蓝血。后两者还要核实 `hasLavaLure`、`HasLocketLure` 为真。只读过滤器仅返回公开的简单字段。缺字段时暂停判断。`waters.lure` 只表示本次水域查询的筛选条件。
- Pad 中大写 `T` 映射到 `openInventoryTools`，`i` 指向普通背包。该映射没有证明在椅上能直达工具页。现有通用 runner 的动作白名单不支持 `T`，常规 guard 也不允许它。不要绕过保护、加 `menu` 或试发确认。任何菜单操作都需由主控单独按当前界面核验，人工接管立即停止。

## 回放接口

为同一次长椅操作保留一个内存字典。如需要蓝血饵，传入 `memory = {"lure":2}`。普通饵和熔岩饵分别用 0、1。`review(sample, memory)` 不改输入快照。遇到 `STOP` 后当前轮冻结，不能靠重复同一帧继续。开始新一轮前先人工核实停机原因与原始装备。

```python
sample = dict(state=status, room=room, near=near, bag=bag, waters=waters,
              progress=progress, fsms=fsms_text, receipt_id=receipt_id,
              view={"id": screen_id, "page": "seated"})
result = tackle.review(sample, memory)
```

`view` 必须来自同批截图，由看图者填写。没有证据的字段不能猜。以下是接口约定，示例槽名仅用于合成测试。

| 字段 | 含义 |
|---|---|
| `page` | `standing` 已站稳，`seated` 坐稳且背包关闭，`tools` 工具页，`bait` 鱼饵面板。其他页面停止。 |
| `stable` | 工具或鱼饵页需要明确确认画面稳定。 |
| `complete_red` 与 `red` | 已逐项看清所有解锁红槽时，前者为 true，后者为位置到工具内部名的映射。null 只表示已证实的空槽。例如 `{"left":"First","right":null}`。看不清、无法辨认内部名称或被遮挡时停止。 |
| `slot`、`tool`、`intent` | 当前焦点位置、工具名称和画面提示。装备要求位置为空、工具是 `Linecaster`、提示确为 `equip`。换饵要求位置上已有该工具，提示为 `bait`。 |
| `focus_lure` | 只有选饵时填写，必须是清楚识别的当前选项编号。 |

`OPEN_TOOLS`、`CHECK_EQUIP` 和 `CHECK_BAIT` 是需要主控核验的节点，没有附带按键。`READY` 仅表示当前装备与绑定符合要求。仍需看图确认已领网具，再按[单竿策略](单竿策略.md)核对余丝和岸位。

在本目录运行 `python -B -m unittest -v test_tackle` 可执行 16 项合成测试。也可将含 `lure` 和顺序排列的 `samples` 的 JSON 通过标准输入交给 `python -B tackle.py` 复核。本模块没有实机装备成功记录。
