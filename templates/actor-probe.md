# 单角色运行探针

以下代码在独立测试应用内以 Spatial BOM 6.3.4 编译，作为 DefaultStage 的 HomeStage 调用。包名改为本应用的内容包。将 AssetBundle URI 与 loadModelSuspend 的参数改为[审核回执](../docs/editor.md)给出的值。示例用于一次性观察资源、位置和时间，不含生产交互或时间线。

```kotlin
package example.content

import android.util.Log
import androidx.compose.runtime.*
import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.animation.AnimationPlaybackController
import com.pico.spatial.core.ecs.resource.AssetBundle
import com.pico.spatial.core.math.Vector3
import com.pico.spatial.ui.foundation.content.SpatialView
import kotlinx.coroutines.*

private class Session {
    var bundle: AssetBundle? = null
    var root: Entity? = null
    val players = mutableListOf<AnimationPlaybackController>()
    fun release() {
        players.forEach { if (it.valid) it.stop(); it.close() }
        players.clear()
        root?.destroy()
        root = null
        bundle?.close()
        bundle = null
    }
}

@Composable
fun HomeStage() {
    val session = remember { Session() }
    SpatialView(initial = { content, _ ->
        try {
            val bundle = withContext(Dispatchers.IO) { AssetBundle.load("asset://ActorProbe.bundle") }
            session.bundle = bundle
            val scene = bundle.loadModelSuspend("Scenes/Tide")
            session.root = scene
            requireNotNull(scene.components[TransformComponent::class.java])
                .setPosition(Vector3(0f, 1.66f, -1.36f))
            content.addEntity(scene)
            val skins = scene.findSkinnedMeshEntity()
            Log.i("ActorProbe", "loaded skins=${skins.size}")
            for ((index, entity) in skins.withIndex()) {
                val resources = entity.getAnimationResources()
                Log.i("ActorProbe", "skin=$index name=${entity.getName()} animations=${resources.map { it.getName() }}")
                resources.firstOrNull()?.let { session.players.add(entity.playAnimation(it.repeat(8))) }
            }
            check(session.players.isNotEmpty()) { "No skeletal controllers" }
            repeat(36) {
                delay(600)
                for ((i, controller) in session.players.withIndex()) {
                    if (controller.valid) Log.i("ActorProbe",
                        "controller=$i playing=${controller.isPlaying()} time=${controller.getTime()} duration=${controller.getDuration()}")
                }
            }
        } catch (failure: CancellationException) {
            throw failure
        } catch (failure: Exception) {
            Log.e("ActorProbe", "Load or playback failed", failure)
        }
    })
    DisposableEffect(session) { onDispose { session.release() } }
}
```

首次诊断只尝试每个实体的第一个资源，重复八次。控制器时间和资源名称应与画面一起记录。若存在多个同名资源，依次改变索引并隔离播放，制作时记录明确的实体、资源和动作对应关系。不要直接把这项诊断选择沿用到生产。投产前还需处理加载取消、重复进入、失败释放、资源预热和生命周期切换。
