#!/usr/bin/env python3
"""
trees_convert.py — the user's "LowPoly_Tree_Collection_01" pack (one FBX, palette texture) -> the game's tree model
file assets/trees/SOLARA_Trees.glb (a chosen set of conifers and broadleaf trees; dead trees, bushes and blocky
topiary left out).

Each tree is split into solid-colour parts (the palette is flat colours, so no texture upload is needed):
  Tree_<Kind>_<NN>_<Role>_<rrggbb>     Kind: Pine | Leafy;  Role: Trunk (brown) | Leaf (everything else)
The game (WorldGen/TreeModels.lua) colours each part from its name, gives trunks collision and leaves none.
Conventions: +Y up, metres, each tree's origin = the centre of its trunk foot on the ground.
The game scales every tree to the height the map asks for, so the importer's scale does not matter.

Usage: python3 -I tools/trees_convert.py <LowPoly_Tree_Collection_01_fbx.FBX> <color_512x512.jpg>
Writes assets/trees/SOLARA_Trees.glb, assets/trees/trees.json, docs/trees_preview.png. Only reads data.
"""
import colorsys
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "godot_export"))
import cosmo_cars_convert as C  # noqa: E402
import convert_packs as CP  # noqa: E402
import lowpoly_cars_convert as LC  # noqa: E402  (palette sampling, colour merging)

ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "assets", "trees")
OUT_GLB = os.path.join(OUT_DIR, "SOLARA_Trees.glb")
OUT_JSON = os.path.join(OUT_DIR, "trees.json")
OUT_PREVIEW = os.path.join(ROOT, "docs", "trees_preview.png")

# object names in the pack (its own numbering) chosen by looking at the whole collection
PINE = ["21", "32", "36", "37", "38", "87", "88", "152", "153", "156", "158", "160"]
LEAFY = ["51", "53", "57", "65", "66", "71", "72", "77", "81", "121", "122", "131", "133", "135"]


def is_trunk(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return (h < 0.11 or h > 0.95) and s > 0.12 and v < 0.75 and not (0.17 < h < 0.5)


def main():
    fbx, palette_path = sys.argv[1], sys.argv[2]
    pal = np.asarray(Image.open(palette_path).convert("RGB"))
    objs = {o["name"]: o for o in CP.load(fbx, True)}
    os.makedirs(OUT_DIR, exist_ok=True)
    w = C.GlbWriter()
    roots, info, back_parts = [], {}, {}
    for kind, names in (("Pine", PINE), ("Leafy", LEAFY)):
        for i, src in enumerate(names):
            key = src if src in objs else src.zfill(2)
            o = objs[key]
            T = o["T"].copy()
            cols = LC.quantise(LC.face_colours(o, pal))
            trunk = [ti for ti in range(len(T)) if is_trunk(cols[ti])]
            P = T.reshape(-1, 3)
            ground = P[:, 1].min()
            foot = T[trunk].reshape(-1, 3) if trunk else P
            foot = foot[foot[:, 1] < ground + 0.3 * (P[:, 1].max() - ground) + 1e-6]
            origin = np.array([(foot[:, 0].min() + foot[:, 0].max()) / 2, ground, (foot[:, 2].min() + foot[:, 2].max()) / 2])
            T = T - origin
            name = "Tree_%s_%02d" % (kind, i + 1)
            parts = {}
            for ti in range(len(T)):
                role = "Trunk" if ti in set(trunk) else "Leaf"
                parts.setdefault("%s_%s_%s" % (name, role, LC.hexof(cols[ti])), ([], cols[ti]))[0].append(T[ti])
            children = []
            for pname in sorted(parts):
                tris, rgb = parts[pname]
                children.append(w.mesh_node(pname, [{"tri": t, "nor": None} for t in tris], rgb, np.zeros(3)))
            roots.append(w.group(name, children))
            P = T.reshape(-1, 3)
            info[name] = {"Source": "LowPoly_Tree_Collection_01 #%s" % src, "Kind": kind, "Triangles": int(len(T)),
                          "Parts": len(parts), "HeightM": round(float(P[:, 1].max()), 3),
                          "CrownRadiusM": round(float(np.max(np.hypot(P[:, 0], P[:, 2]))), 3),
                          "TrunkTriangles": len(trunk), "PartNames": sorted(parts)}
            print("%-14s #%-4s %5d tris %2d parts  h %.2f m  r %.2f m  trunk %d" % (
                name, src, len(T), len(parts), info[name]["HeightM"], info[name]["CrownRadiusM"], len(trunk)))
    w.write(OUT_GLB, roots, "SOLARA trees_convert.py")
    json.dump(info, open(OUT_JSON, "w"), indent=1)
    back = C.read_glb(OUT_GLB)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
    tw, th = 220, 240
    cols_n = 9
    sheet = Image.new("RGB", (tw * cols_n, th * math.ceil(len(back) / cols_n)), (232, 235, 240))
    for i, (name, parts) in enumerate(back.items()):
        # every tree must stand on its origin: lowest point at 0, trunk foot centred
        lo = min(T.reshape(-1, 3)[:, 1].min() for _, T, _, _ in parts)
        assert abs(lo) < 1e-3, name
        assert any("_Trunk_" in p[0] for p in parts) and any("_Leaf_" in p[0] for p in parts), name + ": roles"
        img = C.render(parts, size=(tw, th - 16), yaw=30, pitch=10, lit=False)
        sheet.paste(img, ((i % cols_n) * tw, (i // cols_n) * th + 16))
        ImageDraw.Draw(sheet).text(((i % cols_n) * tw + 4, (i // cols_n) * th + 1), name, font=font, fill=(20, 20, 20))
    sheet.save(OUT_PREVIEW)
    print("->", OUT_GLB, "(%d KB)" % (os.path.getsize(OUT_GLB) // 1024), "%d trees" % len(back))


if __name__ == "__main__":
    main()
