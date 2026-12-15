"""Local ambient occlusion from an orthographic depth-map ensemble.
The CLI uses self visibility. Optional neighbor triangles use the same local space."""

import moderngl as gl
import numpy as np
from PIL import Image, ImageFilter

N = 96


class Baker:
    def __init__(self):
        c = self.ctx = gl.create_standalone_context()
        print(c.info["GL_RENDERER"])
        self.depth = c.depth_texture((768, 768))
        self.depth.compare_func = ""
        self.depth.filter = (gl.NEAREST, gl.NEAREST)
        self.shadow = c.framebuffer(depth_attachment=self.depth)
        self.cast = c.program(
            vertex_shader="""#version 330
        in vec3 p;uniform mat3 axis;uniform vec3 center;
        void main(){gl_Position=vec4(axis*(p-center),1);}
        """,
            fragment_shader="""#version 330
        void main(){}
        """,
        )
        self.test = c.program(
            vertex_shader="""#version 330
        in vec3 p;in vec3 n;in vec2 uv;uniform float shift;
        out vec3 pos;out vec3 norm;
        void main(){pos=p;norm=n;gl_Position=vec4(2.*(uv-vec2(shift,0))-1.,0,1);}
        """,
            fragment_shader="""#version 330
        in vec3 pos;in vec3 norm;uniform sampler2D depth;
        uniform mat3 axis;uniform vec3 center;uniform vec3 light;
        uniform float radius;uniform float reach;out vec2 amount;
        void main(){
            vec3 n=normalize(norm);
            float cosTheta=max(0.,dot(light,n));
            vec3 uvw=.5+.5*(axis*(pos-center+n*radius*.0032));
            float d=(uvw.z-texture(depth,uvw.xy).r)*radius*2.;
            float block=smoothstep(.00012,.00065,d)*(1.-smoothstep(.35*reach,reach,d));
            amount=vec2(block,1)*cosTheta;
        }
        """,
        )

    def render(self, group, name, size, reach=0.04, neighbors=None):
        c = self.ctx
        raw = np.vstack(
            [
                np.asarray(p)[np.asarray(f)].reshape(-1, 3)
                for p, n, f, *_ in group.values()
            ]
        )
        cross = neighbors is not None
        bounds = np.vstack([raw, neighbors]) if cross else raw
        center = (bounds.min(0) + bounds.max(0)) / 2
        radius = np.linalg.norm(bounds - center, axis=1).max() * 1.02
        p, n, f, uv = map(np.asarray, group[name])
        buff = c.buffer((neighbors if cross else raw).astype("f4"))
        vb = c.buffer(np.column_stack((p, n, uv))[f].astype("f4"))
        cast = c.vertex_array(self.cast, [(buff, "3f", "p")])
        test = c.vertex_array(self.test, [(vb, "3f 3f 2f", "p", "n", "uv")])
        tex = c.texture(size, 2, dtype="f4")
        target = c.framebuffer([tex])
        target.use()
        target.clear()
        c.blend_func = (gl.ONE, gl.ONE)
        for prog in (self.cast, self.test):
            prog["center"].value = tuple(center)
        self.test["radius"].value = radius
        self.test["reach"].value = reach
        for i in range(N):
            y = (i + 0.5) * 2 / N - 1
            a = i * 2.39996323
            s = np.sqrt(1 - y * y)
            light = np.array([s * np.cos(a), y, s * np.sin(a)])
            right = np.array([-np.sin(a), 0, np.cos(a)])
            axis = np.array([right, np.cross(right, light), -light]) / radius
            for prog in (self.cast, self.test):
                prog["axis"].write(axis.T.astype("f4").tobytes())
            self.shadow.use()
            c.enable_only(gl.DEPTH_TEST)
            self.shadow.clear(depth=1.0)
            cast.render()
            target.use()
            c.enable_only(gl.BLEND)
            self.depth.use(0)
            self.test["light"].value = tuple(light)
            for offset in (0.0, 1.0):
                self.test["shift"].value = offset
                test.render()
        sums = np.frombuffer(tex.read(), np.float32).reshape(size[1], size[0], 2)[::-1]
        values = sums[:, :, 0] / np.maximum(sums[:, :, 1], 1e-6)
        for obj in (cast, test, buff, vb, target, tex):
            obj.release()
        return Image.fromarray((np.clip(values, 0, 1) * 255).astype("uint8")).filter(
            ImageFilter.GaussianBlur(1.25)
        )
