# 从本机插件恢复构建资源

公开源码省略了图集和配套资源。这个工具从你已有且有权使用的两份插件 DLL 中读取构建所需的 19 个文件。工具使用 .NET 10 自带的 PE 元数据读取器，无需启动游戏或加载插件代码。

| 支持的配套版本 | HornetCrest | MiyabiHornetCrestCompat |
| --- | --- | --- |
| 旧版 | 0.2.3 | 1.0.5 |
| 早期测试版 | 0.3.0 | 1.1.0 |
| 当前版 | 0.3.1 | 1.1.1 |

## 导入

需要 .NET 10 SDK。把源码放在游戏目录以外的普通本地文件夹。在本工具目录打开 PowerShell，输入源码根目录和两份 DLL 的完整路径。源码根目录应同时包含 `HornetCrest/HornetCrest.csproj` 和 `Source/MiyabiCompat.csproj`。

```powershell
$root = Read-Host '源码根目录'
$hornet = Read-Host 'HornetCrest.dll 路径'
$miyabi = Read-Host 'MiyabiHornetCrestCompat.dll 路径'
dotnet run --project . -- "$root" "$hornet" "$miyabi" --check
```

`--check` 只核对资源，列出已有文件数和预计新增文件数。首次运行时 .NET SDK 会在工具目录生成 `bin` 和 `obj`。核对通过后去掉 `--check` 即可导入。

```powershell
dotnet run --project . -- "$root" "$hornet" "$miyabi"
```

- `HornetCrest/Resources` 接收 17 张 PNG 和 1 份 HUD 动画 JSON。
- `Source/Resources` 接收 `NativeHUD.png`。
- 工具核对项目声明、内置白名单、程序集标识、配套版本、资源长度和 SHA-256。所有资源检查通过后才开始写入。
- 已有同内容文件会跳过。内容冲突、项目声明变更、路径联接或不匹配的插件会中止导入。请先核实冲突文件的来源，保留本地改动。写入期间如磁盘空间不足，腾出空间后可以重新运行。

## 重新生成本地验证数据

构建还需要与 `BuildTarget.json` 一致的本机游戏、BepInEx、两个皮肤加载插件和已启用的星见雅 2.0 皮肤。提取脚本已用 Python 3.11、UnityPy 1.25.3 和 Pillow 12.3.0 验证。在准备好这些依赖的环境中运行以下命令。

```powershell
Set-Location -LiteralPath $root
$game = Read-Host '游戏安装目录'
py -3.11 -B .\extract.py "$game" --reference
if ($LASTEXITCODE) { throw '验证数据与当前构建目标不一致。' }
.\Build.ps1 -GameRoot "$game"
```

`--reference` 会比对游戏、皮肤和本地资源的校验记录。若版本不同，去掉该选项可将结果写入 `current` 供检查。构建只会生成暂存文件，不会安装插件。

请将两份 DLL、还原的资源、提取数据、编译引用和本地构建产物留在自己的电脑上。
