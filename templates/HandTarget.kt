package example.content

import android.os.SystemClock
import androidx.compose.runtime.*
import com.pico.spatial.tracking.hand.*

/** Host must gate on Full Space, runtime permission and tracking support. */
@Composable
fun rememberHandTarget(enabled: Boolean): TargetSource? {
    if (!enabled) return null
    val provider = remember { HandTrackingProvider() }
    class Latest {
        var source: TargetSource? = null
    }
    val latest = remember(provider) { Latest() }
    DisposableEffect(provider) {
        provider.start()
        onDispose {
            latest.source = null
            provider.stop()
        }
    }
    LaunchedEffect(provider) {
        provider.dataFlow.collect { pose ->
            val tip = pose.right?.get(HandJoint.Index.INDEX_TIP)
            latest.source = tip?.let {
                val world = it.position
                val received = SystemClock.elapsedRealtimeNanos()
                TargetSource { anchor, _, _ ->
                    if (SystemClock.elapsedRealtimeNanos() - received > 150_000_000L) null
                    else anchor.convertPositionFrom(world, null).let { p -> Point(p.x, p.y, p.z) }
                }
            }
        }
    }
    return remember(latest) { TargetSource { anchor, time, base ->
        latest.source?.sample(anchor, time, base)
    } }
}
