# pico-blender

把 Blender 制作的角色和表演交给 PICO，检查导出后哪里变了。

**已经有能在 Spatial Editor 中正确导入、播放的角色？直接从 PICO 开始。** 先用目标场景检验效果。需要修改造型、绑定、蒙皮或表演时，再回到 Blender。普通静态道具和已有动作资源无需经本仓库转一遍。

## 先决定在哪里解决问题

| 看到的问题 | 首选工具 | 验收依据 |
|---|---|---|
| 鱼鳍弯折时塌陷，眼睑穿过眼球 | Blender 编辑拓扑、骨骼、权重和修正形态键 | 检查极限姿势和过渡帧，比较导出前后的顶点位置 |
| 同一个笑容需要先动嘴角、再抬眼 | Blender 的形态键、动作曲线和逐帧表演 | 在母版以原速看表情，导入后单独播放该动作 |
| 角色游动正常，进入空间窗时尾巴突然消失 | PICO Spatial Editor 和 SDK | 在实际 Portal 中检查实体层级、裁剪和穿越时机 |
| 伸手后角色跟随，移开后要按时游回剧情 | PICO Spatial SDK | 用实际输入、坐标系和动画时钟检查跟随、丢失输入与回游 |
| 水下氛围、粒子、声音和剧情节拍不协调 | PICO Spatial Editor 的场景和 Timeline，配合宿主控制 | 在目标渲染环境中检查材质、节拍和声音同步 |

**PICO 工具链的价值在于把资产变成可体验的空间应用。** Spatial Editor 组织场景、材质、特效和时间线，产出应用加载的 Bundle。Spatial SDK 让宿主根据观众输入和空间状态控制角色、切换剧情、释放资源。CLI 与模拟器用于反复安装、运行和排查问题。真实手势、双眼观看、空间尺度和持续运行性能最终要在真机上验收。

以 Glow 式的鱼为例，鱼身弯曲时的轮廓值得在 Blender 里反复修。鱼要向谁游、何时停、怎样绕开边界并赶上下一段，要由应用根据现场状态决定。PICO 提供追踪、实体和动画接口，避障与回游算法仍由开发者编写。

## 本仓库只保留一条角色交付流程

1. 在 Blender 准备单骨架角色、蒙皮、形态键和动作标记。
2. 运行 `tools/actor.py`。工具采样母版，在独立进程裁权并剥离对象根运动，再回读 USDZ，逐帧逐顶点对照母版。
3. 将 `actor.usdz` 导入 Spatial Editor。`performance.json` 供开发者查阅根运动、片段、事件与误差。可选的 `review.blend` 供美术复查。

[角色准备、误差定位与交接](docs/actor.md)

## 用一个五骨权重样例试跑

已测试 Windows、CPython 3.11 和 bpy 4.5.3。使用独立 Python 环境，bpy 与外部 OpenUSD 分进程运行。无需安装 PICO SDK、Editor 或启动模拟器。

```powershell
py -3.11 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
$dir = New-Item -ItemType Directory ../rig-study -ErrorAction Stop
& $py tests/build_actor.py "$dir/study.blend" --five
& $py tools/actor.py "$dir/study.blend" "$dir/full" --rig Stem --review-blend
& $py -m unittest discover -s tests
```

用 Blender 打开生成的 `full/review.blend`，检查裁权后的网格。正式导出使用新的输出目录，工具不会覆盖已有目录或保存母版。

## 旧版迁移

沿用 `tools/actor.py` 命令。新版本不再生成 rehearsal.usda。原来的场景转换、桌面渲染、Portal、Editor 打包、Kotlin 宿主和日志工具可从[最后一个完整旧版](https://github.com/taowen/pico-blender/tree/787cfa37911afe04231a3c730f404a9f0ed62d5d)查阅。依赖这些命令的项目可先固定到该提交。
