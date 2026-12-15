package example.content

import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.TransformComponent
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import org.json.JSONObject

/** Return a fresh target in anchor coordinates, or null for no valid input. */
fun interface TargetSource {
    fun sample(anchor: Entity, elapsedSeconds: Float, base: Point): Point?
}

private data class Pose(val position: Vector3, val rotation: Quat)
internal class Route(val json: JSONObject) {
    val uri = json.getString("assetUri")
    val key = json.getString("runtimeSceneKey")
    val fps = json.getInt("fps")
    val first = json.getInt("firstFrame")
    val radius = json.getDouble("radiusM").toFloat()
    private val poses = json.getJSONArray("poses").let { rows ->
        List(rows.length()) { i ->
            val r = rows.getJSONArray(i)
            fun v(j: Int) = r.getDouble(j).toFloat()
            Pose(Vector3(v(0),v(1),v(2)), Quat(v(3),v(4),v(5),v(6)))
        }
    }
    val duration = poses.lastIndex.toFloat() / fps
    private val follow = json.optJSONObject("interaction")?.let {
        fun seconds(key: String) = (it.getInt(key) - first).toFloat() / fps
        require(it.getInt("rejoin") <= first + poses.lastIndex)
        Interaction(seconds("start"), seconds("release"), seconds("rejoin"),
            it.getDouble("radius").toFloat())
    }
    private var lastCycle = -1
    var phase = Phase.AUTHORED
        private set
    var shift = Point.ZERO
        private set

    // The controller time accumulates across repetitions on the tested SDK.

    fun apply(transform: TransformComponent, time: Float, anchor: Entity, input: TargetSource?): Int {
        require(time.isFinite() && time >= 0)
        val cycle = (time / duration).toInt()
        if (cycle != lastCycle) follow?.reset()
        lastCycle = cycle
        val seconds = time % duration
        val frame = (seconds * fps).coerceIn(0f, poses.lastIndex.toFloat())
        val i = frame.toInt()
        val a = poses[i]
        val b = poses[minOf(i+1,poses.lastIndex)]
        val p = Vector3.lerp(a.position,b.position,frame-i)
        val base = Point(p.x, p.y, p.z)
        val target = if (follow?.accepts(seconds) == true) input?.sample(anchor, time, base) else null
        shift = follow?.update(seconds, base, target) ?: Point.ZERO
        phase = follow?.phase ?: Phase.AUTHORED
        transform.setPosition(Vector3(p.x + shift.x, p.y + shift.y, p.z + shift.z))
        transform.setQuaternion(Quat.slerp(a.rotation,b.rotation,frame-i))
        return first + i
    }
}
