# pico-blender

面向 PICO MR 空间演出的 Blender 工具与制作工作流。让美术师在 Blender 里决定造型、表演和视觉目标，让开发者能用同一姿势和视角检查转换损失。

本仓库只维护工具源码、测试、操作文档和空白表格。请将项目母版、素材、演出数据、截图与构建产物保存在独立项目中。这里不存放角色、动画资源、应用构建产物或 SDK，提供可编译的宿主测试模板。

## 从一个能在模拟器里动起来的角色开始

[Glow 实测分析与 PICO 能力边界](docs/glow.md) · [单角色打包与运行](docs/editor.md) · [最小宿主代码](templates/actor-probe.md) · [原生 Portal 与整身穿越](docs/portal-runtime.md) · [限定范围跟随、失去输入与按时归位](docs/interaction.md)

从 Blender 导出单骨架角色，保留可替换的根路线。用官方 Spatial Editor 打出 Bundle，按实际场景键加载，再对照控制器时间和画面。原创鳐鱼已在 6.3.0 模拟器中验证双翼动作与预编路线的原生 Portal 穿越。交互模板支持受限跟随和定时归位，已做 SDK 编译与 JVM 测试。完整剧情、真实手势和真机表现需要独立验收。

## 先按作品选路线

| 要制作的内容 | 第一步 | 能交付什么 |
|---|---|---|
| 有骨骼、表情和交互的主角 | [角色导出与换路线排演](docs/actor.md) | 单骨架 USDZ、可回读的 USD 排演场景、动作片段和事件清单 |
| 角色从剧情进入房间，再游回剧情 | [Blender 交接](docs/portal.md)和[运行时穿越](docs/portal-runtime.md) | 整身过窗、构图距离、宿主路线与控制器日志 |
| 把角色放进空间应用 | [场景生成、官方打包与 APK 核对](docs/editor.md) | USD 场景、Editor Bundle、运行时加载键与摘要校验 |
| 木偶关节、机械件、道具 | [刚体交付协议](docs/contract.md) | 分件静态 USDZ 和自定义变换轨道 |

类似 Glow 的作品需要组合使用角色资产、空间场景和运行时控制。优先验证一个能动的主角在不同位置结束互动后，都能回到下一段。场景组装、Portal、粒子和时间线需要在 Spatial Editor 或应用侧完成，宿主负责追踪、交互、状态切换和资源释放。

## 从哪个阶段开始

| 阶段 | 核心工具 | 评审时要回答的问题 |
| --- | --- | --- |
| 美术设计 | 生图工具、绘画工具 | 从预定距离看，轮廓、色彩和视线能否引导注意力？ |
| 高质量建模 | Blender Sculpt | 转到侧后方，造型、厚度与手工细节是否仍然成立？ |
| 拓扑与材质 | Blender、纹理绘制工具 | 哪些细节影响轮廓，哪些可以烘进贴图？ |
| 表演设计 | Blender Rig、Graph Editor | 静音原速看，动作的意图、重量与接触能否读懂？ |
| 离线视觉母版 | Blender Cycles | 哪些光影必须保住，哪些可以随现实环境变化？ |
| 实时还原 | 本仓库的转换、烘焙、预览工具 | 同机位下损失发生在几何、材质、动作还是光照？ |
| 空间演出 | PICO 与宿主应用 | 真机上的尺度、融合、音画同步和持续性能是否达标？ |

阅读 [七阶段工作流](docs/workflow.md)，在自己的项目中填写 [镜头评审表](templates/review.md)。每轮只改一个主要变量，保留旧版和新版本的对照证据。

## 快速使用

已测试 Windows、CPython 3.11、Blender Python 4.5.3 和 AMD Radeon 890M。用独立 Python 环境运行脚本。桌面预览和可选遮蔽烘焙需要 OpenGL 3.3，视频编码另需 PATH 中有支持 libx264 的 FFmpeg。

```powershell
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m unittest discover -s tests
```

### 角色和动作

```powershell
& $py tools/actor.py ../my-show/hero.blend ../my-show/build/hero --rig Hero
```

在空工程导入生成的 rehearsal.usda，检查形变和路线。独立打开 actor.usdz 检查原地动作。[从零生成带贴图的测试角色、导出片段和复演新路线](docs/actor.md)。

### 刚体和道具

先按 [工程规范与数据格式](docs/contract.md) 准备自己的刚体演出。下面的相对路径仅为占位符。导出会拒绝覆盖已有目录。

```powershell
$scene = "../my-show/export.blend"
$out = "../my-show/build/take01"
& $py tools/export.py $scene $out --ao 0.03
& $py tools/verify.py $out
& $py tools/reference.py $scene ../my-show/master.png --view near --still 0.5
& $py tools/preview.py $out ../my-show/runtime.png --view near --still 0.5
& $py tools/preview.py $out ../my-show/motion.mp4 --view standing --clip 0 1
```

将导出目录中的文件放到已适配该协议的宿主应用 assets 根目录，打包后可验证 APK 内副本。

```powershell
& $py tools/verify.py $out --apk ../my-show/app.apk
```

## 目前能验证什么

- 导出器在单独进程打开 Blender 文件，不写回母版。它采样刚体世界变换，保留分裂法线、UV 接缝、材质分组和底色 PNG。可用集显烘焙网格自身的环境遮蔽。
- 回读工具检查 USDZ 坐标轴、单位、三角形、法线、贴图、动画长度和可选的 APK 文件一致性。参考渲染会检查 Blender 相机与桌面投影的像素误差。
- 桌面预览用近似照明对比材质和运动。与 Cycles 对照时请保留明暗差异。设备透视、动态光照、双眼视差、声音、交互、掉帧和温升要另行实测。
- export.py 限定为不透明刚体。actor.py 独立导出蒙皮及形态键，用 OpenUSD 重新计算每帧世界顶点。两种输出对应不同的加载方式。
- editor.py 通过官方 CLI 打包并核对场景清单及 APK。一次模拟器骨骼播放验证不能覆盖全部形态键、材质、Portal、时间线、空间音频或真机性能。
