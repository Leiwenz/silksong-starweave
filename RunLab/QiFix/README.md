# 附赠剑气重复触发风铃的候选修复

适用于游戏 1.1.33502、HornetCrest 0.3.1 基线。仅做离线检查，未安装，未启动游戏。

## 改动和取舍

实机记录 `reef-counter-aa-switches.json` 中，A 铃先收到 `Slash`，10 帧后又收到 `HornetCrestSwordQi`，两个来源都标为第一次命中。原生近战与附赠波各有独立碰撞体。候选保留完整的出剑、飞行、音效、范围、攻击方向和回收流程。

- 在 `SwordQiProjectile.Uninstall` 清除发射器后清除房间缓存。在 `Fire` 已安排两秒回收后，把过滤组件附加到刚创建的剑气克隆。
- 仅按 `HitSequence.hitTargets[].Target` 的静态成员关系查找目标。要求目标为 `HitRigidbody2D`，在互动层，且同物体有触发型 `BoxCollider2D`。不读谜题进度，不读取命中次数，不按场景名、目标名或解法判断。
- 仅在附赠剑气的 `HERO_ATTACK` 碰撞体与上述有效触发器之间调用 `Physics2D.IgnoreCollision`。不改全局层矩阵，不操作近战本体、模板、命中记录、关卡数据或成就。剑气仍能命中敌人及其他非序列物件。组件随一次性克隆销毁，无全局监听。
- 附赠剑气无法在远距离单独敲这些序列触发器。原生近战和其他技能仍按游戏规则互动。所有具有相同成员关系与碰撞体结构的机关都使用这条规则。

## 合并情况

本仓库 0.3.2 与 1.1.2 已合入以下改动，不要重复应用。下面的补丁与命令仅供 0.3.1 基线参考。公开检查使用[双命中观察记录](../../records/bay/reef-counter-aa-switches.json)，本机构建日志不随仓库发布。

只需把 `Candidate/SwordQiSequenceGuard.cs` 放进本体工程，并对 `SwordQiProjectile.cs` 添加两行。完整差异见 `QiFix.patch`。在项目根目录可先执行只读检查。

```powershell
git apply --check --ignore-space-change .\RunLab\QiFix\QiFix.patch
```

基线 `SwordQiProjectile.cs` 的 SHA-256 为 `EE9A3E98BF5593112DEC347CDFC0AC8C9B1B0D0BF850A8A141032045D09BE801`。若上游已有其他改动，请按补丁的两个上下文合入，保留上游改动。项目已自动包含本体目录下的 C# 文件。独立织星版不包含这套继承剑气，无需合入。

## 离线复核

需要本机现有编译引用、.NET 10 SDK、已缓存的构建依赖和本次双命中观察记录。场景审查另需 Python 3.11 及 UnityPy。都在项目根目录执行。

```powershell
$game = Read-Host '游戏安装目录'
dotnet run --project BuildRefs/BuildRefs.csproj "-p:GameRoot=$game" -p:NuGetAudit=false -- $game
if ($LASTEXITCODE) { throw "BuildRefs failed" }
.\RunLab\QiFix\Check.ps1 -GameRoot $game
py -3.11 -B .\RunLab\QiFix\Inspect\survey.py "$game"
```

- `compile.log` 记录首次完整 C# 编译，18 条既有警告，0 错误。`references.log` 记录 1137 处非系统引用，0 缺失。
- `assets.log` 记录四个序列触发器及五种剑气的碰撞体。普通、交替、上斩还有延迟启用的 `Filler`。原生 `NailSlashTravel` 的脚本顺序为 0，`NailSlash` 为 500，候选的执行顺序标记为 30000，以便在重新启用后检查过滤关系。
- `tests.log` 中 35 项通过。测试直接编译两份候选文件，用替身模拟碰撞对，重放观测来源并核对真实程序集元数据。它无法模拟 Unity 物理调度或证明真实风铃已只响一次。
- 缓存在当前活动场景标识或已加载场景数量变化时重建，卸载发射器时清空。没有场景变化、运行时才新增的目标不会自动纳入已建缓存。过滤只覆盖本版观察到的同物体触发器布局。

## 安装前还需验证

隔离编译产物没有内嵌美术，绝不可安装。合入后须重新跑根目录 `Build.ps1` 和 `RunLab/CombatTests/Check.ps1`，用正式构建的本体与配套兼容插件验证。若修改本体版本，需同步工程版本、兼容插件的依赖和启动版本检查、构建目标，以及本地资源导入工具支持的版本对。

实机重点是单击一次只由近战触发一次、连续两次独立输入可各触发一次，以及横斩、上斩、下斩、墙斩、换场和重复穿戴。还需确认同屏敌人与普通道具仍能被剑气击中，原生萨满攻击未受影响。若出现首帧漏过滤，应先核实该次克隆的启用时间和物理回调顺序。
