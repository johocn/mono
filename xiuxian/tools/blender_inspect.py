"""
blender_inspect.py —— 候选 CC0 模型「适配度体检」。

用法（本机 Blender 5.2）：
  "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" --background --python tools/blender_inspect.py -- --in 候选.glb

支持：.blend / .glb / .gltf / .fbx / .obj
输出：网格数/顶点、骨架与骨骼名样例、全部 Action 名+帧数、与我们要的 8 个动作名比对、包围盒尺寸、结论。
"""
import bpy, sys, os, mathutils

argv = sys.argv
if '--' in argv:
    argv = argv[argv.index('--') + 1:]


def getarg(k, d):
    return argv[argv.index(k) + 1] if k in argv else d


inp = getarg('--in', '')
if not inp:
    raise SystemExit("ERROR: 必须传 --in 文件路径")

ext = os.path.splitext(inp)[1].lower()
if ext == '.blend':
    bpy.ops.wm.open_mainfile(filepath=inp)
elif ext in ('.glb', '.gltf'):
    bpy.ops.import_scene.gltf(filepath=inp)
elif ext == '.fbx':
    bpy.ops.import_scene.fbx(filepath=inp)
elif ext == '.obj':
    bpy.ops.import_scene.obj(filepath=inp)
else:
    raise SystemExit(f"ERROR: 不支持的扩展名 {ext}")

# 网格
meshes = [o for o in bpy.data.objects if o.type == 'MESH']
print("MESH_COUNT =", len(meshes))
for o in meshes[:30]:
    v = len(o.data.vertices) if o.data else 0
    mats = [m.name for m in o.data.materials] if o.data else []
    print(f"  mesh: {o.name}  verts={v}  mats={mats}")

# 骨架
arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
print("ARMATURE_COUNT =", len(arms))
for a in arms:
    pb = a.pose.bones
    print(f"  arm: {a.name}  bones={len(pb)}  sample={[b.name for b in pb[:8]]}")

# 动作
acts = list(bpy.data.actions)
print("ACTION_COUNT =", len(acts))
print("ACTION_NAMES =", [a.name for a in acts])
for act in acts:
    fs, fe = act.frame_range
    print(f"  action: {act.name}  frames={int(fs)}..{int(fe)} (len {int(fe - fs) + 1})")

# 与我们要的 8 个比对
REQ = ['idle', 'walk', 'attack', 'cast', 'skill', 'hurt', 'death', 'dodge']
names = {a.name for a in acts}
present = [r for r in REQ if r in names]
missing = [r for r in REQ if r not in names]
print("REQ_PRESENT =", present)
print("REQ_MISSING =", missing)

# 包围盒
if meshes:
    coords = []
    for o in meshes:
        for c in o.bound_box:
            coords.append(o.matrix_world @ mathutils.Vector(c))
    if coords:
        xs = [c.x for c in coords]; ys = [c.y for c in coords]; zs = [c.z for c in coords]
        print(f"BBOX size = ({max(xs) - min(xs):.2f}, {max(ys) - min(ys):.2f}, {max(zs) - min(zs):.2f})")

print("--- VERDICT ---")
if not meshes:
    print("✗ 无网格：文件可能为空或导入失败")
if not arms:
    print("✗ 无骨架：需先绑骨（Rigify）才能烘焙动画")
if missing:
    print(f"△ 缺动作 {missing}：需补做，或让我用自动动画脚本生成")
if meshes and arms and not missing:
    print("✓ 基本可用：骨架 + 8 动作齐全，改色后可直接 prep+bake")
