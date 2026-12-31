# 远航者试炼、换装与港口袭击

游戏 1.1.33502，完整组合 0.3.1 与 1.1.1。此次行动使用 SilkPad 1.2.1 和分段的普通按键。角色能力、战斗结果、物品和保存均由游戏结算。[输入记录](../records/inputs/2027-01-01-004805-live.txt)包含失败和接管。部分请求号按行号脱敏，不能直接重播整份记录。

## 从堡垒到神龛

1. 从 02 号房进入 06。通过炮位和钩环来到 12，找到米戈并在内厅休息。开放了回艇的炮位。返场时靠[吊炮](../records/bay/fort01-cannon4.csv)、[蹬墙](../records/bay/fort01-up.csv)和[翻檐](../records/bay/fort06-cliff.csv)重新进入 06。
2. 08 花了一把[简易钥匙](../records/bay/fort08-keyused.csv)，用望远镜[发现庄园](../records/bay/mansion-open.jpg)。在神龛[取得远航者](../records/bay/seafarer-bound.jpg)，游戏自动切换纹章。猎人专属的织星效果此时不生效。
3. 经过十轮尝试，第三波最后的重型敌人在[最后一段](../records/bay/fort08-10final.csv)后倒下。只剩两格生命。等闸门收起后检查[战后标记](../records/bay/fort08-after-progress.json)，确认试炼和记忆均已完成，升级仍为假。[战后画面](../records/bay/fort08-after.jpg)与[前五轮受击分析](../RunLab/CombatTests/Review/SEAFARER_STATS.md)分开保留。曾试用短循环战斗，数次在受伤或观测变化时停止。最终由人工根据实时画面和位置调整。

## 返程和换装

- [原生升腾](../records/bay/fort08-reopen.csv)碰到战场顶板，回不到神龛上层。改走 13 的双环和中台。两次倒下后均回收丝茧。打破[东端木板](../records/bay/fort13-plank.csv)，从 10 号房高处向右落到拉杆层。
- [击中拉杆](../records/bay/fort10-lever.csv)后站在 x59.56 附近，向左走落到 y123.65 出[左钩爪](../records/bay/fort10-claw.csv)，落在 x36.54、y121.57。移至 x25.50 再[升腾](../records/bay/fort10-launch.csv)，左行至 14 号房[长椅](../records/bay/fort14-seat.csv)。
- 实机纹章页最下方的换装提示显示 None。输入映射的 T 可打开工具，w 进入纹章列表，y 没有切换页面。由远航者向左六格时出现[大黄蜂](../records/bay/fort14-crest-l7.jpg)。这张图拍摄前曾先向右翻到萨满。检查当前屏幕后按 z 确认、x 返回，等长椅恢复 Resting，背包和[实机](../records/bay/fort14-hunter-equipped.jpg)都回到 Hunter_v3。位置不能当作固定菜单序号使用。
- 从 14 回到 10，下到横洞平台即停。试图向左边移动边挥针会走进刺。朝右走下平台，在 x47.43 处用[跳跃和空冲](../records/bay/fort10-gap.csv)越过缺口。经 05 回到 06，从[第二炮](../records/bay/fort06-cannon2-back.csv)接钩环，再[向左长落](../records/bay/fort06-rest-drop.csv)。战斗期间提前落入 01 号房，入水后回艇。

## 港口首战与米戈

靠岸时 Bay_01 仍是当前房间。第一波和后面候场的敌人同时可见。[越过三段平台](../records/bay/assault-cross.csv)后，处理[首波](../records/bay/assault-wave1.csv)、[增援](../records/bay/assault-wave2.csv)、[首领入场](../records/bay/assault-wave3.csv)和[船长](../records/bay/assault-captain.csv)。首领倒下后必须[交谈](../records/bay/assault-outro.jpg)，等他退场才有[结算](../records/bay/assault-complete-progress.json)。Steam 仍为 48/56。

回堡垒途中用[修正后的起跳](../records/bay/migo-bow2.csv)进入吊炮。06 上层遇敌失手，随后又[冲过台沿](../records/bay/migo06-cresttop-stopped.csv)。消灭追击敌人后两血[落到台上](../records/bay/migo06-top4.csv)，回 12 休息。从[左侧竖井](../records/bay/migo12-up.csv)上到米戈层，[承接祈愿](../records/bay/migo12-wish.jpg)并[发现新地点](../records/bay/migo12-deepcave.jpg)。[原路下井](../records/bay/migo12-return.csv)后，在 06 高处左跳、冲刺、钩爪，避开敌群并[落到 x318.82](../records/bay/migo06-fastfall.csv)，再左移到 x317.53 过门。复核[艇内任务](../records/bay/migo-sub-save-progress.json)及[阶段摘要](../records/bay/fort-assault.json)。

## 验证范围

本轮公开工作树中，客户端、路线、钓鱼、日志、指南、地形和战斗证据共 1,000 项 Python 测试，860 项通过，140 项跳过。部分检查需要本机保留的观测或地形。战斗事件模拟另有 62 项断言通过。同进程卸载再安装没有重挂三个事件，正式切换版本前仍应正常退出。独立版 0.3.1 重新验证游戏指纹和自身版本，未替换正在运行的完整组合。

执行器已核对 29 个路线入口的观察字段和调用签名。实机确认了潜艇长椅目标，连续无人跑通所有房间仍待验证。支线规划和钢魂模拟均不计入已解锁成就。
