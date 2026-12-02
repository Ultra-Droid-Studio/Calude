#!/usr/bin/env python3
"""
lowpoly_cars_convert.py — the user's "LowPoly_Cars_01" pack (one FBX, palette texture color_*.jpg) -> the game's
car model file assets/cars/SOLARA_Cars.glb, in the same part format as tools/cosmo_cars_convert.py (CarModelKit
reads both):

  <Car>_<Role>_<rrggbb>, wheels <Car>_Wheel_<FL|FR|RL|RR>_<Tire|Rim>_<rrggbb>
  Roles used here: Paint (repainted by the game), Paint2 (second body tone: same hue as the paint), Detail,
  Headlight, TailLight (the game's light system lights them). No Glass: the pack's windows are opaque dark faces.
  Conventions: +Y up, car front = -Z, right = +X, metres, origin = centre of the four wheel centres.

The pack's passenger cars are single meshes with the wheels inside. Wheels are found as separate connected pieces
(triangles welded by position): a tyre = dark, round piece (height ~ length) touching the ground at a corner; every
other small piece inside that tyre's circle is its rim. Front = the end opposite the red tail lights.

The look is unchanged: same triangles, flat shading, each face keeps the palette colour its UV points at.
The police car (Patrulla, cosmo-art) is kept from the previous car set assets/cars/SOLARA_Cars_cosmo.glb (the pack has
no police car). Then tools/motorcycles_convert.py adds the motorcycles to the same file.

Usage: python3 -I tools/lowpoly_cars_convert.py <LowPoly_Cars_01_fbx.FBX> <color_512x512.jpg> [--keep-from <old .glb>]
       [--keep-json <old cars.json>]
Writes assets/cars/SOLARA_Cars.glb, assets/cars/cars.json, docs/cars_preview.png. Only reads data.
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
import cosmo_cars_convert as C  # noqa: E402  (GlbWriter, read_glb, render)
import convert_packs as CP  # noqa: E402  (FBX loading with world transforms + palette UVs)

ROOT = os.path.dirname(HERE)
OUT_GLB = os.path.join(ROOT, "assets", "cars", "SOLARA_Cars.glb")
OUT_JSON = os.path.join(ROOT, "assets", "cars", "cars.json")
OUT_PREVIEW = os.path.join(ROOT, "docs", "cars_preview.png")

# FBX object name(s) -> game model name (invented names, no real makes). Paint: palette hex of the body colour where
# the automatic pick (largest saturated area) is not the body.
CARS = {
    "Coloso": {"Objects": ["Object545"], "Kind": "4x4", "Paint": "cbcbcb"},
    "Cumbre": {"Objects": ["Object546"], "Kind": "4x4 with roll bar", "Paint": "4f4f4f"},
    "Roca": {"Objects": ["Object548"], "Kind": "4x4 short"},
    "Lumen": {"Objects": ["Object564"], "Kind": "sedan"},
    "Centella": {"Objects": ["Object554"], "Kind": "muscle sedan (stripes, spoiler)"},
    "Rafaga": {"Objects": ["Object563"], "Kind": "muscle coupe", "Paint": "2c2c2c"},
    "Bruma": {"Group": 9, "Kind": "station wagon / SUV"},
    "Carga": {"Group": 8, "Kind": "pickup with cargo"},
}
KEEP = ["Patrulla"]   # from the previous SOLARA_Cars.glb


def hexof(rgb):
    return "%02x%02x%02x" % tuple(int(c) for c in rgb)


def hsv(rgb):
    return colorsys.rgb_to_hsv(*(c / 255 for c in rgb))


def lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def face_colours(o, pal):
    H, W = pal.shape[:2]
    out = []
    for uv in o["UV"]:
        u, v = uv[:, 0].mean(), uv[:, 1].mean()
        out.append(tuple(int(x) for x in pal[min(int((1 - v % 1) * H), H - 1), min(int(u % 1 * W), W - 1)]))
    return out


def quantise(cols, thr=20.0):
    """JPEG palette sampling gives near-identical shades; merge colours closer than thr (RGB distance) into the
    most frequent one, so a part = one real palette colour."""
    count = {}
    for c in cols:
        count[c] = count.get(c, 0) + 1
    reps = []
    mapping = {}
    for c in sorted(count, key=lambda k: -count[k]):
        for r in reps:
            if sum((a - b) ** 2 for a, b in zip(c, r)) < thr * thr:
                mapping[c] = r
                break
        else:
            reps.append(c)
            mapping[c] = c
    # stray colours (a few faces whose UVs land on a random palette cell): nearest common colour
    total = {}
    for c in cols:
        total[mapping[c]] = total.get(mapping[c], 0) + 1
    common = [r for r in reps if total.get(r, 0) >= 6]
    for c, r in list(mapping.items()):
        if total.get(r, 0) < 6 and common:
            mapping[c] = min(common, key=lambda k: sum((a - b) ** 2 for a, b in zip(c, k)))
    return [mapping[c] for c in cols]


def components(T):
    """Connected pieces: triangles sharing a (rounded) vertex position."""
    key = {}
    par = list(range(len(T)))

    def f(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for ti in range(len(T)):
        for k in range(3):
            p = tuple(np.round(T[ti, k], 4))
            if p in key:
                par[f(ti)] = f(key[p])
            else:
                key[p] = ti
    comps = {}
    for ti in range(len(T)):
        comps.setdefault(f(ti), []).append(ti)
    return list(comps.values())


def convert_car(name, T, cols):
    """T: (n,3,3) metres in pack space; cols: per-face rgb. Returns parts {name: (tris, rgb)}, info."""
    cols = quantise(cols)
    lo, hi = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    length_axis = 2 if hi[2] - lo[2] > hi[0] - lo[0] else 0
    if length_axis == 0:   # lying across: turn 90 deg so the length runs along Z
        T = T[:, :, [2, 1, 0]] * np.array([-1, 1, 1])
        lo, hi = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    comps = components(T)
    ground = lo[1]
    # tyres
    tyres = []
    for c in comps:
        P = T[c].reshape(-1, 3)
        clo, chi = P.min(0), P.max(0)
        sz = chi - clo
        dark = np.mean([lum(cols[t]) < 80 for t in c]) > 0.4
        if dark and clo[1] - ground < 0.05 and 0.4 < sz[1] < 1.6 and abs(sz[1] - sz[2]) < 0.25 * sz[1] and sz[0] < 0.6 and len(c) > 40:
            tyres.append(dict(tris=c, centre=(clo + chi) / 2, r=sz[1] / 2, w=sz[0]))
    tyres.sort(key=lambda t: -len(t["tris"]))
    # four corners: one tyre per (side, end)
    mid = (lo + hi) / 2
    corners = {}
    for t in tyres:
        k = (t["centre"][0] < mid[0], t["centre"][2] < mid[2])
        if k not in corners:
            corners[k] = t
    assert len(corners) == 4, "%s: found %d wheel corners (%d tyre pieces)" % (name, len(corners), len(tyres))
    # front: away from the red tail lights
    reds = [ti for ti in range(len(T)) if (lambda h, s, v: (h < 0.03 or h > 0.95) and s > 0.45 and v > 0.45)(*hsv(cols[ti]))]
    rz = T[reds].reshape(-1, 3)[:, 2].mean() if reds else lo[2]
    front_is_plus_z = rz < mid[2]
    if front_is_plus_z:   # game: front = -Z, right = +X -> turn 180 deg about Y
        T = T * np.array([-1, 1, -1])
        for t in corners.values():
            t["centre"] = t["centre"] * np.array([-1, 1, -1])
    centres = {}
    for t in corners.values():
        c = t["centre"]
        w = ("F" if c[2] < 0 or True else "R")   # decided below after origin
        centres[id(t)] = c
    origin = sum(t["centre"] for t in corners.values()) / 4
    origin[1] = np.mean([t["centre"][1] for t in corners.values()])
    T = T - origin
    wheel_of = {}
    wheel_centre = {}
    for t in corners.values():
        c = t["centre"] - origin
        w = ("F" if c[2] < 0 else "R") + ("L" if c[0] < 0 else "R")
        wheel_centre[w] = (c, t["r"], t["w"])
        for ti in t["tris"]:
            wheel_of[ti] = (w, "Tire" if lum(cols[ti]) < 80 else "Rim")
    assert sorted(wheel_centre) == ["FL", "FR", "RL", "RR"], name
    # rims and hub pieces: small pieces inside a tyre's circle
    for c in comps:
        if c[0] in wheel_of:
            continue
        P = T[c].reshape(-1, 3)
        cc = (P.min(0) + P.max(0)) / 2
        for w, (wc, r, ww) in wheel_centre.items():
            d = math.hypot(cc[1] - wc[1], cc[2] - wc[2])
            if d < r * 0.9 and abs(cc[0] - wc[0]) < ww * 0.75 and np.max(P.max(0) - P.min(0)) < 2.05 * r:
                for ti in c:
                    wheel_of[ti] = (w, "Rim")
                break
    # body roles
    body = [ti for ti in range(len(T)) if ti not in wheel_of]
    areas = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    by_col = {}
    for ti in body:
        by_col[cols[ti]] = by_col.get(cols[ti], 0) + areas[ti]
    sat = {c: a for c, a in by_col.items() if hsv(c)[1] > 0.25 and hsv(c)[2] > 0.25 and not ((hsv(c)[0] < 0.03 or hsv(c)[0] > 0.95) and a < 0.2)}
    opts = CARS.get(name, {})
    if opts.get("Paint"):
        paint = tuple(int(opts["Paint"][i:i + 2], 16) for i in (0, 2, 4))
    elif sat:
        paint = max(sat, key=sat.get)
    else:
        paint = max((c for c in by_col if lum(c) > 45), key=lambda c: by_col[c])
    ph = hsv(paint)
    if "--debug" in sys.argv:
        for c in sorted(by_col, key=lambda k: -by_col[k])[:8]:
            yy = np.mean([T[ti][:, 1].mean() for ti in body if cols[ti] == c])
            print("    %s area %.2f  y %.2f  hsv %s" % (hexof(c), by_col[c], yy, tuple(round(x, 2) for x in hsv(c))))
    zmin = T[body].reshape(-1, 3)[:, 2].min()
    zmax = T[body].reshape(-1, 3)[:, 2].max()
    length = zmax - zmin
    roles = {}
    for ti in body:
        c = cols[ti]
        h, s, v = hsv(c)
        zc = T[ti][:, 2].mean()
        if c == paint:
            role = "Paint"
        elif ph[1] > 0.25 and s > 0.25 and min(abs(h - ph[0]), 1 - abs(h - ph[0])) < 0.04:
            role = "Paint2"
        elif (h < 0.03 or h > 0.95) and s > 0.45 and v > 0.45 and zc > zmax - 0.12 * length:
            role = "TailLight"
        elif lum(c) > 175 and s < 0.15 and zc < zmin + 0.08 * length:
            role = "Headlight"
        else:
            role = "Detail"
        roles[ti] = role
    parts = {}
    for ti in range(len(T)):
        if ti in wheel_of:
            w, kind = wheel_of[ti]
            pname = "%s_Wheel_%s_%s_%s" % (name, w, kind, hexof(cols[ti]))
        else:
            role = roles[ti]
            pname = "%s_%s_%s" % (name, role, hexof(paint if role == "Paint" else cols[ti]))
        parts.setdefault(pname, ([], cols[ti] if roles.get(ti) != "Paint" else paint))[0].append(T[ti])
    parts = {k: (np.array(v[0]), v[1]) for k, v in parts.items()}
    fl, fr, rl, rr = (wheel_centre[w][0] for w in ("FL", "FR", "RL", "RR"))
    allp = T.reshape(-1, 3)
    info = {
        "Source": "LowPoly_Cars_01 (%s)" % opts.get("Kind", ""),
        "Triangles": int(len(T)), "Parts": len(parts), "PaintHex": hexof(paint),
        "LengthM": round(float(allp[:, 2].max() - allp[:, 2].min()), 3),
        "WidthM": round(float(allp[:, 0].max() - allp[:, 0].min()), 3),
        "HeightM": round(float(allp[:, 1].max() - allp[:, 1].min()), 3),
        "WheelbaseM": round(float((rl[2] + rr[2]) / 2 - (fl[2] + fr[2]) / 2), 3),
        "TrackM": round(float((fr[0] + rr[0]) / 2 - (fl[0] + rl[0]) / 2), 3),
        "WheelRadiusM": round(float(wheel_centre["FL"][1]), 3),
        "RoleTriangles": {}, "PartNames": sorted(parts),
    }
    for k, (tris, _) in parts.items():
        bits = k.split("_")
        r = "_".join(bits[1:4]) if bits[1] == "Wheel" else bits[1]
        info["RoleTriangles"][r] = info["RoleTriangles"].get(r, 0) + len(tris)
    info["RoleTriangles"] = dict(sorted(info["RoleTriangles"].items()))
    return parts, info


def main():
    fbx, palette_path = sys.argv[1], sys.argv[2]
    keep_from = sys.argv[sys.argv.index("--keep-from") + 1] if "--keep-from" in sys.argv else \
        os.path.join(ROOT, "assets", "cars", "SOLARA_Cars_cosmo.glb")
    pal = np.asarray(Image.open(palette_path).convert("RGB"))
    objs = CP.load(fbx, True)
    for o in objs:
        o["cols"] = face_colours(o, pal)
    by_name = {o["name"]: o for o in objs}
    groups = [g for g in CP.cluster(objs, 0.004) if sum(len(o["T"]) for o in g) > 150]
    groups.sort(key=lambda g: -np.max(np.max([o["hi"] for o in g], 0) - np.min([o["lo"] for o in g], 0)))
    kept = C.read_glb(keep_from) if os.path.exists(keep_from) else {}
    keep_json = sys.argv[sys.argv.index("--keep-json") + 1] if "--keep-json" in sys.argv else \
        os.path.join(ROOT, "assets", "cars", "cars_cosmo.json")
    old_info = json.load(open(keep_json)) if os.path.exists(keep_json) else {}
    w = C.GlbWriter()
    roots, summary = [], {}
    for name, opts in CARS.items():
        src = [by_name[n] for n in opts["Objects"]] if "Objects" in opts else groups[opts["Group"] - 1]
        T = np.vstack([o["T"] for o in src])
        cols = [c for o in src for c in o["cols"]]
        parts, info = convert_car(name, T, cols)
        children = []
        for pname in sorted(parts):
            tris, rgb = parts[pname]
            children.append(w.mesh_node(pname, [{"tri": t, "nor": None} for t in tris], rgb, np.zeros(3)))
        roots.append(w.group(name, children))
        summary[name] = info
        print("%-9s %5d tris %3d parts  paint %s  L %.2f W %.2f H %.2f  wb %.2f  r %.3f  %s" % (
            name, info["Triangles"], info["Parts"], info["PaintHex"], info["LengthM"], info["WidthM"], info["HeightM"],
            info["WheelbaseM"], info["WheelRadiusM"], {k: v for k, v in info["RoleTriangles"].items() if not k.startswith("Wheel")}))
    for name in KEEP:
        if name not in kept:
            print("(kept model %s not found in %s)" % (name, keep_from))
            continue
        children = []
        for pname, T, N, rgb in sorted(kept[name], key=lambda p: p[0]):
            children.append(w.mesh_node(pname, [{"tri": T[i], "nor": N[i]} for i in range(len(T))], rgb, np.zeros(3)))
        roots.append(w.group(name, children))
        summary[name] = dict(old_info.get(name, {}))
        summary[name].update({"Source": "cosmo-art Low Poly Cars (kept)", "Triangles": int(sum(len(T) for _, T, _, _ in kept[name])),
                              "Parts": len(kept[name]), "PartNames": sorted(p[0] for p in kept[name])})
    w.write(OUT_GLB, roots, "SOLARA lowpoly_cars_convert.py")
    json.dump(summary, open(OUT_JSON, "w"), indent=1)

    back = C.read_glb(OUT_GLB)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    tiles = []
    for car, parts in back.items():
        wc = {}
        for pname, T, _, _ in parts:
            bits = pname.split("_")
            if bits[1] == "Wheel":
                wc.setdefault(bits[2], []).append(T.reshape(-1, 3))
        c = {k: (np.vstack(v).min(0) + np.vstack(v).max(0)) / 2 for k, v in wc.items()}
        assert c["FL"][2] < c["RL"][2] and c["FL"][0] < c["FR"][0], car + ": wheel layout"
        assert abs(sum(c.values())[0] / 4) < 0.05 and abs(sum(c.values())[2] / 4) < 0.05, car + ": origin"
        tile = Image.new("RGB", (880, 300), (232, 235, 240))
        tile.paste(C.render(parts, yaw=35), (0, 20))
        tile.paste(C.render(parts, yaw=215), (440, 20))
        ImageDraw.Draw(tile).text((8, 4), "%s  %d üçgen, %d parça" % (car, sum(len(T) for _, T, _, _ in parts), len(parts)),
                                  font=font, fill=(20, 20, 20))
        tiles.append(tile)
    sheet = Image.new("RGB", (880 * 2, 300 * math.ceil(len(tiles) / 2)), (232, 235, 240))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 2) * 880, (i // 2) * 300))
    sheet.save(OUT_PREVIEW)
    print("->", OUT_GLB, "(%d KB)" % (os.path.getsize(OUT_GLB) // 1024))


if __name__ == "__main__":
    main()
