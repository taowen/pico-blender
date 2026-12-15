import moderngl as gl

ctx = gl.create_standalone_context()
fb = ctx.simple_framebuffer((1920, 1080))
fb.use()
ctx.enable(gl.DEPTH_TEST)
prog = ctx.program(
    vertex_shader="""#version 330
in vec2 st;out vec2 uv;in vec3 p; in vec3 n; uniform mat4 model; out vec3 normal;out vec3 pos;uniform mat4 camera;
void main(){uv=st;vec3 a=(model*vec4(p,1)).xyz;pos=a;
gl_Position=camera*vec4(a,1);normal=mat3(model)*n;}""",
    fragment_shader="""#version 330
in vec3 pos;uniform vec3 eye;in vec2 uv;uniform sampler2D paint;uniform bool mapped;in vec3 normal;out vec4 col;uniform vec3 base;uniform vec3 glow;uniform float roughness;uniform float metal;
void main(){vec3 n=normalize(normal); vec3 V=normalize(eye-pos);if(dot(n,V)<0.)n=-n;
float k=max(0.,dot(n,normalize(vec3(-.5,.7,.6))));
float rim=pow(1.-clamp(dot(n,V),0.,1.),3.);
vec3 halfDir=normalize(normalize(vec3(-.5,.7,.6))+V);
float expn=clamp(2./pow(roughness,4.)-2.,2.,120.);
float highlight=.004*(expn+2.)*pow(max(dot(n,halfDir),0.),expn)*k;
vec3 color=mapped?pow(texture(paint,uv).rgb,vec3(2.2)):base;
vec3 R=reflect(-V,n);
float softbox=.24+.48*max(0.,R.y)+.94*pow(max(0.,dot(R,normalize(vec3(.7,.6,-.4)))),8.);
vec3 diffuse=color*(vec3(.26,.28,.34)+k*vec3(1.2,1.,.78));
vec3 finish=mix(diffuse+highlight,color*(softbox+highlight*3.),metal);
col=vec4(pow(glow+finish+.095*rim,vec3(.4545)),1);}""",
)
assets = {}
