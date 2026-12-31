# 本地构建与验证

完整版依赖已有 HornetCrest 配套美术。源码不含游戏程序集、贴图、皮肤或编译输出。

## 完整版

需要 Windows、.NET 10 SDK、Python 3.11、UnityPy 1.25.2、Pillow、游戏 1.1.33502、BepInEx 5.4.23.3、Customizer 和对应的星见雅 2.0 皮肤。旧版插件与当前版都可作为本地资源来源。[资源导入说明](../RunLab/ImportLocalArt/README.md)列出了可配对的版本。

在仓库根目录执行。游戏目录与插件来源由自己指定。

```powershell
$game = Read-Host '游戏根目录'
$env:SILKSONG_GAME_ROOT = $game
$old = Read-Host '已有 HornetCrest.dll 的路径'
$compat = Read-Host '已有 MiyabiHornetCrestCompat.dll 的路径'
dotnet run --project RunLab/ImportLocalArt -- . "$old" "$compat"
py -3.11 -m pip install UnityPy==1.25.2 Pillow
py -3.11 -B .\extract.py "$game" --reference
.\Build.ps1 -GameRoot "$game"
```

完整构建重新生成仅供编译的引用，核对程序集、状态机、HUD 和插件依赖。通过后在 `stage` 写入校验单。保留校验和版本保护，版本不匹配时先复核输入。构建不会安装。切勿把 `BuildRefs/refs` 复制到游戏中。

## 测试工具

```powershell
.\RunLab\CombatTests\Check.ps1 -GameRoot "$game"
dotnet build RunLab/Pad/SilkPad.csproj -c Release "-p:GameRoot=$game"
dotnet build Probe/Probe.csproj -c Release "-p:GameRoot=$game"
```

- 战斗检查覆盖星结、齐射、钩子匹配和区分敌我等逻辑。静态验证无法替代实际对敌试打。
- Probe 只用于隔离副本。副本文件夹名必须是 `test-game`，存档放在副本的 `saves/default`。先核对启动日志中的重定向路径和平台离线状态。严禁把测试插件装到正式游戏。
- Pad 是独立的本地会话输入工具，常规游玩不需要它。维护者诊断命令默认关闭，实战中保持关闭。
- `package.py` 供持有原 0.2.1 管理包模板者生成本机私用安装包，依次传入模板目录、游戏目录和全新输出目录。生成物含本机资源，不进入 Git。
