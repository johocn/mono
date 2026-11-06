"""
blender_remap.py —— 把任意模型的 Action 名，自动对齐成烘焙需要的 8 个标准名。

为什么需要：下载的 CC0 人形动作名五花八门（Idle / Walk / Sword_Attack / Spell ...），
而 blender_bake.py 按固定 8 个名取帧：idle/walk/attack/cast/skill/hurt/death/dodge。
本脚本用关键词启发式 + 可选手动覆盖，把现有动作「改名/复制」成这 8 个，避免你手进 Blender 改名。

用法（本机 Blender 5.2）：
  "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" --background --python tools/blender_remap.py -- \
      --in 模型.glb            （支持 .blend/.glb/.gltf/.obj/.fbx）
      --out 对齐后.blend        （默认 原文件名_remapped.blend）
      --map idle=Idle,attack=Sword_Attack   （手动覆盖：target=源名，逗号分隔；优先级高于自动）

也可被 blender_prep.py 导入复用（prep --remap 会调用 remap_actions）。
"""
import bpy
import sys
import os

argv = sys.argv
if '--' in argv:
    argv = argv[argv.index('--') + 1:]


def getarg(k, d):
    return argv[argv.index(k) + 1] if k in argv else d


# 烘焙需要的 8 个标准动作 + 建议帧数（仅用于提示，改名不裁剪长度）
REQUIRED = {
    'idle': 16, 'walk': 12, 'attack': 10, 'cast': 16,
    'skill': 18, 'hurt': 6, 'death': 14, 'dodge': 8,
}

# 每个标准名对应的「源动作名关键词」（按顺序匹配，命中即取第一个未占用的）
KEYWORDS = {
    'idle':  ['idle', 'stand', 'breath', 'wait', 'neutral'],
    'walk':  ['walk', 'run', 'locomot', 'move', 'strafe'],
    'attack':['attack', 'atk', 'slash', 'swing', 'melee', 'stab', 'strike', 'combo'],
    'cast':  ['cast', 'spell', 'magic', 'chant', 'casting', 'conjure'],
    'skill': ['skill', 'special', 'ult', 'ultimate', 'ability', 'power', 'burst', 'nova'],
    'hurt':  ['hurt', 'hit', 'damage', 'react', 'pain', 'stagger', 'knock', 'flinch'],
    'death': ['death', 'die', 'dead', 'ko', 'down', 'fallen', 'defeat'],
    'dodge': ['dodge', 'evade', 'roll', 'dash', 'jump', 'leap', 'hop', 'backstep'],
}


def load_model(inp):
    ext = inp.lower().rsplit('.', 1)[-1]
    if ext == 'blend':
        bpy.ops.wm.open_mainfile(filepath=inp)
    elif ext in ('glb', 'gltf'):
        bpy.ops.import_scene.gltf(filepath=inp)
    elif ext == 'obj':
        bpy.ops.import_scene.obj(filepath=inp)
    elif ext == 'fbx':
        bpy.ops.import_scene.fbx(filepath=inp)
    else:
        raise SystemExit("不支持的格式: " + ext)


def remap_actions(overrides=None, verbose=True):
    """把现有 Action 对齐成 REQUIRED 的 8 个名。返回 (已映射 dict, 缺失 list)。"""
    acts = list(bpy.data.actions)
    by_lower = {a.name.lower(): a for a in acts}
    used = set()
    result = {}

    # 1) 手动覆盖优先
    ov = overrides or {}
    for tgt, src in ov.items():
        if tgt not in REQUIRED:
            if verbose:
                print(f"WARN 覆盖里的目标名 {tgt} 不是标准 8 名之一，已忽略")
            continue
        found = by_lower.get(src.lower())
        if found is None:
            found = next((a for a in acts if a.name.lower() == src.lower()), None)
        if found is None:
            if verbose:
                print(f"WARN 覆盖 {tgt}={src} 找不到源动作，已跳过")
            continue
        result[tgt] = found.name
        used.add(found.name.lower())

    # 2) 关键词自动匹配（按 REQUIRED 顺序，越靠前优先级越高）
    for tgt, kws in KEYWORDS.items():
        if tgt in result:
            continue
        for kw in kws:
            cand = None
            for a in acts:
                if a.name.lower() in used:
                    continue
                if kw in a.name.lower():
                    cand = a.name
                    break
            if cand:
                result[tgt] = cand
                used.add(cand.lower())
                break

    # 3) 落实改名：目标名已存在且是别的动作 → 复制；否则直接改名
    for tgt, src_name in result.items():
        src_act = by_lower.get(src_name.lower()) or next((a for a in acts if a.name == src_name), None)
        if src_act is None:
            continue
        existing = bpy.data.actions.get(tgt)
        if existing is not None and existing is not src_act:
            new_act = src_act.copy()
            new_act.name = tgt
        else:
            src_act.name = tgt

    missing = [t for t in REQUIRED if t not in result]
    if verbose:
        print("--- REMAP 结果 ---")
        for tgt, src in result.items():
            print(f"MAP  {src}  ->  {tgt}")
        for t in missing:
            print(f"MISS {t}  （无匹配源动作，需补做或由自动动画脚本生成）")
    return result, missing


if __name__ == '__main__':
    IN = getarg('--in', None)
    OUT = getarg('--out', None)
    MAPRAW = getarg('--map', '')
    if not IN:
        raise SystemExit("--in 必填")
    load_model(IN)
    overrides = {}
    if MAPRAW:
        for pair in MAPRAW.split(','):
            if '=' in pair:
                t, s = pair.split('=', 1)
                overrides[t.strip()] = s.strip()
    remap_actions(overrides=overrides)
    if not OUT:
        OUT = os.path.splitext(IN)[0] + '_remapped.blend'
    if not OUT.lower().endswith('.blend'):
        OUT = os.path.splitext(OUT)[0] + '.blend'
    bpy.ops.wm.save_as_mainfile(filepath=OUT)
    print(f"REMAP SAVED: {OUT}")
