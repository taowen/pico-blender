# 将一个动画角色交给 Spatial Editor 和 PICO 宿主

实际验证环境为 Windows、Python 3.11、Blender Python 4.5.3、OpenUSD 26.11、pico-cli 1.0.0、Spatial Editor 6.3.8、Spatial BOM 6.3.4、PICO 模拟器 6.3.0。Editor 及 SDK 需另行安装。下面以单角色测试场景为例，不需要 Glow 素材。

## 1　准备可复用的角色

按[角色导出说明](actor.md)准备母版。先在 Spatial Editor 中新建一个独立项目，保存默认场景并关闭编辑器。用项目根目录作为 $project。请保留一份未修改的角色母版。工具在新文件中写入角色与场景，官方打包过程可能保存当前场景和项目设置。

```powershell
$project = "../study/EditorLab"
$actor = "../study/verified"
$bundle = "../study/build/ActorProbe.bundle"
python tools/actor.py ../study/Actor.blend $actor --rig Swimmer
python tools/editor.py stage $actor $project Tide
python tools/editor.py pack $project $bundle Sources/Scenes/Tide.usda
```

没有角色时可用 [tests/build_actor.py](../tests/build_actor.py) 生成自测方块，将 --rig 改成 Stem。方块仅验证管线。stage 需要一个含 .spatialproject 和 Sources/Scenes 的项目目录。它将原地角色放到 Sources/Actors/Tide.usdz，写入 Sources/Scenes/Tide.usda，通过相对引用挂在 Root/Actor 下。原有同名文件会阻止写入。新版 performance.json 带有资产 SHA-256，复制前会比对。

pack 调用官方 pico-cli editor pack。工具只选项目入口和目标场景。本次项目入口 Hi 为空，只提交 Tide 会被打包器拒绝，而打包所有场景又会重复带入早期试验资产。输出包含 .bundle、.scenes.json 和 .provenance.json。示例只用于单角色试验。需要其他场景时，用官方 --scene-files 明确列出所有场景，再执行 audit。

## 2　选对场景并验证交付物

```powershell
python tools/editor.py audit $bundle Sources/Scenes/Tide.usda
```

- 按 sourcePath 精确匹配目标。复制回执里的 runtimeSceneKey 原值。本次入口为 Scenes/Hi，角色实际加载键为 Scenes/Tide。不要去掉前缀，也不要把入口或文件名当成固定的加载键。
- 检查 actorPath、descendants、materials 和 warnings。自定义层级用 --actor-path。运行时对实体的查找从返回的场景根开始，不能把清单的相对地址当成全局唯一名称。
- 工具比对官方 provenance 中的两个 SHA-256，检查 packageGate、场景清单和角色子树。非托管打包会有 UNMANAGED_EDITOR_PACKAGE 提示，表示没有托管工作流的验收证明。不能把技术打包成功当成美术审批。
- bundleResources 是对这版 ZIP 归档的整包计数。多个场景可以共享或重复资源，计数无法证明某个实体可播。遇到其他格式应更新检查器。components 为空也不能推断运行时缺少动画。
- 默认在包旁找两份清单。使用 --sidecars 可指定另一个目录。只把 .bundle 放到 Android 项目的 app/src/main/assets 根目录，保留同名文件，清单放在 app 外。

## 3　编译并核对 APK

下面假定已经有一个配置好 SDK 的 Spatial Android 应用。先将[测试宿主代码](../templates/actor-probe.md)放进现有 DefaultStage，核对包名、位置和加载键，再执行构建。请使用独立测试包名，保留原项目。

```powershell
$app = "../study/Probe"
Copy-Item -LiteralPath $bundle -Destination "$app/app/src/main/assets/ActorProbe.bundle" -ErrorAction Stop
& "$app/gradlew.bat" -p $app :app:assembleDebug
python tools/editor.py audit $bundle Sources/Scenes/Tide.usda --apk "$app/app/build/outputs/apk/debug/app-debug.apk"
```

apkChecked 为 true 表示 APK 内指定文件与原始 Bundle 逐字节一致。未安装、启动或截屏时不要填写运行通过。工具不执行设备操作。

## 4　检查运行结果

1. 确认目标模拟器和测试包。记录冷启动、场景就绪、第一帧角色可见、首次动作变化。启动请求成功只代表请求已发送。
2. 记录每个蒙皮实体名称、资源列表、实际启动的索引和控制器时间。分别检查主网格和附件。颜色、法线和面部形态键单独验收。
3. 至少取同一机位的两个不同姿态。在本次鳐鱼测试中，第一张截图只有房间，后续能看见双翼先向下再向上。确认取景后再测性能。
4. 用[原生 Portal 模板](portal-runtime.md)验证完整路线，再在剧情应用里加入时间线、输入和声音。完成[交接与重播检查](workflow.md)。本例只验证一个原地角色，不会根据 JSON 自动创建这些内容。

## 失败定位

| 症状 | 第一项检查 |
|---|---|
| 打包器报告缺少入口 | 项目文件中的 scene 是否也在 --scene-files 内 |
| 能打开应用但只看到房间 | 目标 runtimeSceneKey、实际可见时间、锚点位置、角色层级是否为空 |
| 只有一部分在动 | 按每个蒙皮实体枚举资源，保留同名条目，分别隔离测试 |
| 桌面姿势正确但设备变形 | 查看 weightChanges 和 maxInfluences，检查骨骼、蒙皮方法、形态键与动作绑定 |
| 刚改完却看到旧内容 | 核对 USDZ 指纹、清单与 Bundle 摘要、APK 副本和安装版本 |
| 重播后计时或提示音重复 | 看控制器时钟是否跨周期累加、上一次订阅和资源是否已释放 |
