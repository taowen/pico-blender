package example.content

import android.util.Log
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import com.pico.spatial.core.ecs.*
import com.pico.spatial.core.ecs.animation.AnimationPlaybackController
import com.pico.spatial.core.ecs.resource.*
import com.pico.spatial.core.math.Color4
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import com.pico.spatial.ui.foundation.content.SpatialView
import kotlinx.coroutines.*
import org.json.JSONObject
import java.security.MessageDigest

private const val TAG = "PortalProbe"
private data class Pose(val position: Vector3, val rotation: Quat)
private class Route(val json: JSONObject) {
    val uri = json.getString("assetUri")
    val key = json.getString("runtimeSceneKey")
    val fps = json.getInt("fps")
    val first = json.getInt("firstFrame")
    val radius = json.getDouble("radiusM").toFloat()
    val poses = json.getJSONArray("poses").let { rows ->
        List(rows.length()) { i ->
            val r = rows.getJSONArray(i)
            fun v(j: Int) = r.getDouble(j).toFloat()
            Pose(Vector3(v(0),v(1),v(2)), Quat(v(3),v(4),v(5),v(6)))
        }
    }
    val duration = poses.lastIndex.toFloat() / fps
    fun apply(transform: TransformComponent, seconds: Float): Int {
        val frame = (seconds * fps).coerceIn(0f, poses.lastIndex.toFloat())
        val i = frame.toInt()
        val a = poses[i]
        val b = poses[minOf(i+1,poses.lastIndex)]
        transform.setPosition(Vector3.lerp(a.position,b.position,frame-i))
        transform.setQuaternion(Quat.slerp(a.rotation,b.rotation,frame-i))
        return first + i
    }
}

private class Session {
    var bundle: AssetBundle? = null
    var root: Entity? = null
    val players = mutableListOf<AnimationPlaybackController>()
    var disposed = false
    fun release() {
        disposed = true
        players.forEach { if (it.valid) it.stop(); it.close() }
        players.clear()
        root?.destroy()
        root = null
        bundle?.close()
        bundle = null
    }
}

private fun node(x: Float, y: Float, z: Float) = Entity().apply {
    components.set(TransformComponent().apply { setPosition(Vector3(x,y,z)) })
}

private fun backdrop(world: Entity) {
    fun paint(r: Float,g: Float,b: Float) =
        UnlitMaterial.create().apply { setBaseColor(Color4(r,g,b,1f)) }
    fun add(mesh: MeshResource, mat: Material, x: Float, y: Float, z: Float) {
        world.addChild(node(x,y,z).apply { components.set(ModelComponent(mesh, mat)) })
    }
    add(MeshResource.createBox(Vector3(5f,5f,.02f)),paint(.008f,.055f,.13f),0f,0f,-3f)
    add(MeshResource.createSphere(.21f),paint(1f,.69f,.31f),.4f,.48f,-2.35f)
    val fleck = MeshResource.createSphere(.012f)
    val gold = paint(.88f,.8f,.53f)
    for (j in 1..29) add(fleck,gold,(j*37%97-48)*.016f,(j*23%61-30)*.025f,-1.95f)
    for (j in 0..5) add(MeshResource.createSphere(.51f),
        paint(.01f,.12f+j*.018f,.17f+j*.018f),(j-2.5f)*.38f,-1.04f+(j%3)*.075f,-1.75f-j*.12f)
}

@Composable
fun HomeStage() {
    val assets = LocalContext.current.assets
    val session = remember { Session() }
    SpatialView(initial = { content, _ ->
        try {
            val route = withContext(Dispatchers.IO) {
                val r = Route(JSONObject(assets.open("portal.json").bufferedReader().use { it.readText() }))
                val hash = MessageDigest.getInstance("SHA-256")
                assets.open(r.uri.removePrefix("asset://")).use { stream ->
                    val chunk = ByteArray(65536)
                    while (true) {
                        val n = stream.read(chunk)
                        if (n < 0) break
                        hash.update(chunk,0,n)
                    }
                }
                check(hash.digest().joinToString("") { "%02x".format(it) } == r.json.getString("sha256"))
                r
            }
            val bundle = withContext(NonCancellable) { withContext(Dispatchers.IO) { AssetBundle.load(route.uri) } }
            val actor = try {
                withContext(NonCancellable) { bundle.loadModelSuspend(route.key) }
            } catch (e: Throwable) { bundle.close(); throw e }
            if (session.disposed) {
                actor.destroy()
                bundle.close()
                return@SpatialView
            }
            session.bundle = bundle
            val distance = route.json.getJSONObject("check").getJSONObject("framing")
                .getDouble("distanceM").toFloat()
            val anchor = node(0f,1.60f,-distance)
            session.root = anchor
            val world = node(0f,0f,0f).apply { components.set(PortalWorldComponent()) }
            anchor.addChild(world)
            val r = route.radius
            val portal = node(0f,0f,0f).apply {
                components.set(ModelComponent(MeshResource.createPlane(2*r,2*r,r),PortalMaterial()))
                components.set(PortalComponent(world,true,true,true,true))
            }
            anchor.addChild(portal)
            backdrop(world)
            val carrier = node(0f,0f,0f).apply { components.set(PortalCrossableComponent()) }
            world.addChild(carrier)
            carrier.addChild(actor)
            val transform = requireNotNull(carrier.components[TransformComponent::class.java])
            route.apply(transform,0f)
            content.addEntity(anchor)
            val tracks = route.json.optJSONObject("tracks")
            val seen = mutableSetOf<String>()
            for (skin in actor.findSkinnedMeshEntity()) {
                val resources = skin.getAnimationResources()
                val name = skin.getName()
                check(seen.add(name)) { "Ambiguous skin name $name" }
                val selected = tracks?.getInt(name) ?: 0
                require(selected in resources.indices) { "Missing track $selected on $name" }
                Log.i(TAG,"skin=$name resources=${resources.map { it.getName() }} index=$selected")
                val controller = skin.playAnimation(resources[selected].repeat(60))
                session.players.add(controller)
                check(kotlin.math.abs(controller.getDuration()-route.duration)<.01f)
            }
            require(tracks == null || seen.size == tracks.length()) { "Unknown skin in track map" }
            val clock = session.players.first()
            var last = -1
            while (currentCoroutineContext().isActive && !session.disposed && clock.valid) {
                kotlinx.coroutines.android.awaitFrame()
                if (session.disposed || !clock.valid) break
                val time = clock.getTime()
                if (clock.isComplete()) break
                val frame = route.apply(transform,time % route.duration)
                if (last / 6 != frame / 6 || last < 0) {
                    val delta = session.players.maxOf { kotlin.math.abs(it.getTime()-time) }
                    Log.i(TAG,"frame=$frame time=$time skew=$delta")
                }
                last = frame
            }
        } catch (failure: CancellationException) {
            throw failure
        } catch (failure: Exception) {
            session.release()
            Log.e(TAG,"Portal probe failed",failure)
        }
    })
    DisposableEffect(session) { onDispose { session.release() } }
}
