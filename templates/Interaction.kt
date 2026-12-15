package example.content

import kotlin.math.exp
import kotlin.math.sqrt

/** Metres in the portal anchor's local frame. No Android or SDK dependencies. */
data class Point(val x: Float, val y: Float, val z: Float) {
    operator fun plus(b: Point) = Point(x + b.x, y + b.y, z + b.z)
    operator fun minus(b: Point) = Point(x - b.x, y - b.y, z - b.z)
    operator fun times(v: Float) = Point(x * v, y * v, z * v)
    fun length() = sqrt(x*x + y*y + z*z)
    fun limited(radius: Float): Point {
        val norm = length()
        return when {
            !norm.isFinite() -> ZERO
            norm > radius -> this * (radius / norm)
            else -> this
        }
    }

    companion object { val ZERO = Point(0f, 0f, 0f) }
}

enum class Phase { AUTHORED, FOLLOW, DRIFT, RETURN }

/** Absolute animation seconds. Use one instance per actor. */
class Interaction(
    private val start: Float,
    private val release: Float,
    private val rejoin: Float,
    private val radius: Float,
    private val response: Float = 7f
) {
    init {
        require(start >= 0 && start < release && release < rejoin && rejoin.isFinite())
        require(radius > 0 && radius.isFinite() && response > 0 && response.isFinite())
    }

    var phase = Phase.AUTHORED
        private set
    private var last = start
    private var aim = Point.ZERO
    private var lag = Point.ZERO
    private var offset = Point.ZERO

    fun accepts(time: Float) = time >= start && time < release

    fun reset() {
        phase = Phase.AUTHORED
        last = start
        aim = Point.ZERO
        lag = Point.ZERO
        offset = Point.ZERO
    }

    /** Advance the previous input to this instant; a late sample cannot steer the past. */
    fun update(time: Float, base: Point, target: Point?): Point {
        require(time.isFinite())
        if (time < last || time >= rejoin) reset()
        if (time < start || time >= rejoin) return Point.ZERO

        // Exact integration of two cascaded first-order filters. Each update is
        // a convex combination, so all offsets stay in the prechecked ball.
        val until = minOf(time, release)
        val u = (until - last) * response
        val retention = exp(-u)
        offset = aim + (offset - aim + (lag - aim) * u) * retention
        lag = aim + (lag - aim) * retention
        last = until
        if (time < release) {
            val delta = target?.minus(base)?.takeIf { it.length().isFinite() }
            phase = if (delta == null) Phase.DRIFT else Phase.FOLLOW
            aim = delta?.limited(radius) ?: Point.ZERO
            return offset.limited(radius)
        }

        // Preserve the release velocity response * (lag - offset). Smoothly
        // reduce the displacement and its derivative to zero at the deadline.
        phase = Phase.RETURN
        val elapsed = time - release
        val t = elapsed / (rejoin - release)
        val weight = 1f - t*t*t*(10f + t*(-15f + 6f*t))
        val coast = offset + (lag - offset) * (1f - exp(-response * elapsed))
        return (coast * weight.coerceIn(0f, 1f)).limited(radius)
    }
}
