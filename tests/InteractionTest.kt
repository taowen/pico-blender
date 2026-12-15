package example.content

import org.junit.Assert.*
import org.junit.Test

class InteractionTest {
    private val origin = Point.ZERO
    private val far = Point(9f, -2f, 1f)
    private fun controller() = Interaction(1f, 3f, 4f, .18f)

    @Test fun boundedAndRejoins() {
        val c = controller()
        for (i in 0..420) {
            val p = c.update(i / 100f, origin, if (i % 31 < 12) far else far * -1f)
            assertTrue(p.length() <= .180001f)
            if (i <= 100 || i >= 400) assertEquals(origin, p)
        }
        assertEquals(Phase.AUTHORED, c.phase)
    }

    @Test fun lossAndReplay() {
        val c = controller()
        c.update(1f, origin, far)
        val a = c.update(1.5f, origin, Point(Float.NaN, 0f, 0f))
        assertEquals(Phase.DRIFT, c.phase)
        assertTrue(a.length() > .1f)
        assertTrue(c.update(2.8f, origin, null).length() < .001f)
        assertEquals(origin, c.update(1f, origin, far))
        assertEquals(origin, c.update(4.1f, origin, far))
    }

    @Test fun skipsReleaseWithoutUsingLateTargets() {
        val a = controller()
        val b = controller()
        a.update(1f, origin, far)
        for (i in 100..350) b.update(i / 100f, origin, far)
        val p = a.update(3.6f, origin, far * -1f)
        assertEquals(Phase.RETURN, a.phase)
        assertTrue((p - b.update(3.6f, origin, null)).length() < 1e-5f)
    }

    @Test fun velocityContinuousAtReleaseAndRejoin() {
        val c = controller()
        c.update(2.9f, origin, far)
        val x = listOf(2.999f, 3f, 3.001f, 3.999f, 4f).map { c.update(it, origin, null).x }
        assertEquals((x[1]-x[0])*1000, (x[2]-x[1])*1000, .01f)
        assertEquals(0f, (x[4]-x[3])*1000, .001f)
    }
}
