# 从预编路线到可交互的回游

[Glow 的观测记录](glow.md)中，角色会在交互结束后从当前位置规划返回。这里先解决较小、可复测的问题。让同一个蒙皮角色在离窗后跟随目标，在再次过窗前按时回到原轨迹。朝向和摆鳍动作仍由作者控制。偏移球随角色移动，不能替代房间避障、自由巡游和任意初始速度下的路径规划。

## 1. 用角色全身确定可动范围

先按[穿越流程](portal-runtime.md)制作固定路线并记录角色完全出窗和再次触窗的时刻。以下命令复用该流程的路径变量，写到新文件。

```powershell
python tools/portal_route.py $actor $bundle Sources/Scenes/Tide.usda ../study/build/follow.json --project $project --center 0 1.35 0 --radius 0.49 --expect out in --track Arrival_001=0 --track Ribbon=0 --interaction 115 175 205 0.18
```

前三个数字是源动作的绝对帧，依次表示开始接受目标、停止接受目标、完全回到预编路线。最后一个数字是允许平移的最大米数。24 fps 下例中跟随 2.5 秒，返回 1.25 秒。省略整个参数可生成原版路线。将新路线复制为宿主 assets/portal.json，配套 Bundle 保持不变。

- 在开始到归位的每个采样点，用完整蒙皮、形态键和附件的最小局部 Z 减去窗面半厚度。结果必须大于偏移半径。这样在允许的任意方向平移后，角色仍处于房间侧。高速动作要提高 --steps 并复核帧间穿插。
- 构图也要覆盖偏移。对每个视锥侧面计算 z + |x| / s，s 为半视角正切乘画幅占比。半径 r 的球在该方向最多增加 r × √(1 + 1/s²)，纵向同理。这个距离只适用于假设的居中视点。
- 原创鳐鱼在第 80 帧完全出窗，第 262.5 帧再次接触检查区。选择 115–205 帧、0.18 m 后，建议距离由约 2.70 m 增加到 2.99 m。改用 2 m 时检查在第 115 帧拒绝，余量只有 0.2935 m。不要用增大窗口直径解决深度不足。

## 2. 把输入接到同一条动作时钟

复制 [PortalProbe.kt](../templates/PortalProbe.kt)、[PortalRoute.kt](../templates/PortalRoute.kt) 和 [Interaction.kt](../templates/Interaction.kt) 到宿主内容包并统一 package。先用 HomeStage() 验证无输入，再用下列可重复目标替换调用。该输入每秒有一段空窗，便于观察丢失与恢复。

```kotlin
HomeStage(TargetSource { _, seconds, base ->
    if (seconds % 1f > .75f) null else base + Point(.4f, .1f, 0f)
})
```

TargetSource 返回锚点局部坐标中的目标点，单位米。seconds 是累计动画秒数。Route 每次循环重置过滤器，只在输入期采样。Interaction 用两级一阶滤波器的解析解跟随限幅后的偏移，输入缺失时以零偏移为目标。停止接收后沿当前偏移速度继续运动，用五次曲线把偏移和相对速度一起降到零。位置与速度的连续性只针对附加平移，母版自身的急转和循环跳变仍需修正。

可选的 [HandTarget.kt](../templates/HandTarget.kt) 依赖 implementation(libs.spatial.ui.tracking)。在清单声明 com.picovr.permission.HAND_TRACKING，由宿主取得运行时授权，并检查 Full Space 和追踪支持。条件都满足后调用 HomeStage(rememberHandTarget(enabled))。失去条件时将 enabled 设为 false。适配器使用右手食指尖，按当前锚点转换坐标。关节缺失或超过 150 ms 没有新数据时返回空。超时依据本地收包时刻，无法识别持续重发的旧姿态。诊断宿主不主动申请权限。

## 3. 分开验收无输入、有输入与设备画面

```powershell
python tools/portal_log.py ../study/build/follow.json ../study/build/no-input.log
python tools/portal_log.py ../study/build/follow.json ../study/build/target.log --require-follow
```

每次用单个进程的一次运行。默认允许 DRIFT，要求一轮中采到输入期、RETURN 和归位后的 AUTHORED。严格模式还要求同轮有 FOLLOW 和非零位移。日志只记录阶段和偏移长度，不记录手部坐标。检查器无法区分合成目标与真人手势，也无法证明画面中的关节位置、朝向与遮挡正确。对照同机位画面核验伸手、移开、突然失去输入、临近截止时反向移动四种情况。

## 代码位置与回归

- tools/pico_blender/skinning.py 统一导出复核和穿窗检查的蒙皮求值，每个采样时刻共享骨骼矩阵。transforms.py 统一 USD 排演和运行路线的刚体校验与四元数符号。geometry.py 处理窗口和构图，routes.py 生成路线，files.py 处理摘要和清单。旧命令入口保留，复制工具时须保留整个 tools 目录。
- PortalProbe 管加载、选轨、实体和释放。PortalRoute 负责读路线、插值和写载体。Interaction 可独立运行于 JVM。将 [InteractionTest.kt](../tests/InteractionTest.kt) 复制到宿主 app/src/test/java 下并同步 package，使用 JUnit 4.13.2，运行 gradlew.bat :app:testDebugUnitTest :app:assembleDebug。Python 侧运行 python -m unittest discover -s tests。
- 验证范围包括原创角色的离线路线、旧模拟器日志回放、Spatial BOM 6.3.4 宿主编译与 JVM 合成输入。新手部模块的设备追踪质量、双眼构图和实机帧时间仍待实测。
