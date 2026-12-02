#!/usr/bin/env python3
"""
motorcycles_convert.py — the user's motorcycle pack -> motorcycle models added to the game's vehicle model file
assets/cars/SOLARA_Cars.glb (same file, same part format as the cars; CarModelKit reads both):

  <Bike>_<Role>_<rrggbb>, wheels <Bike>_Wheel_<F|R>_<Tire|Rim>_<rrggbb>, plus one tiny calibration part
  <Bike>_Ref_ffffff one metre straight above the origin (two wheels alone do not say which way is up).
  Conventions: +Y up, front = -Z, right = +X, metres, origin = midpoint of the two wheel centres.

Input: the cleaned, decoded motorcycle showcase made by tools/godot_export/convert_motors.py (Motorlar.glb: meshopt
and KTX2 already decoded, one node per motorcycle, metres). Textured bikes are turned into solid-colour parts: each
face takes its texture colour (at the face's UV centre) times the material colour; close colours are merged.
Wheels are found as connected pieces like the cars: a tyre = dark, round piece touching the ground; every other
piece inside its circle is the rim.

Usage: python3 -I tools/motorcycles_convert.py <Motorlar.glb>   (run AFTER tools/lowpoly_cars_convert.py: this adds
the motorcycles to the SOLARA_Cars.glb it wrote and updates cars.json and docs/motorcycles_preview.png)
"""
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
import gltf_decode  # noqa: E402
import lowpoly_cars_convert as LC  # noqa: E402

ROOT = os.path.dirname(HERE)
CARS_GLB = os.path.join(ROOT, "assets", "cars", "SOLARA_Cars.glb")
CARS_JSON = os.path.join(ROOT, "assets", "cars", "cars.json")
OUT_PREVIEW = os.path.join(ROOT, "docs", "motorcycles_preview.png")

# showcase node -> game model; Front: which end of the source is the front ("+Z" / "-Z")
BIKES = {
    "Saeta": {"Node": "Motor_Kawasaki_Ninja_ZX-6R", "Kind": "sport"},
    "Halcon": {"Node": "Motor_sport-motorcycle-v1-lod2", "Kind": "sport"},
    "Clasica": {"Node": "Motor_motorcycle-original", "Kind": "standard"},
    "Barro": {"Node": "Motor_dirt-bike-v1-lod2", "Kind": "street / dirt"},
    "Reparto": {"Node": "Motor_model_1", "Kind": "scooter"},
    "Sombra": {"Node": "Motor_lowpoly_motorbikes_1", "Kind": "cruiser"},
}
FRONT = {}   # filled from the command line overrides "--front Name=+Z"


def lin2srgb(c):
    return 255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)


def load_bikes(path):
    g = gltf_decode.load(path)
    J = g.json
    root = J["scenes"][0]["nodes"][0]
    images = {}
    out = {}
    for ci in J["nodes"][root]["children"]:
        node = J["nodes"][ci]
        t = np.array(node.get("translation", [0, 0, 0]), float)
        tris, cols = [], []
        for prim in J["meshes"][node["mesh"]]["primitives"]:
            p = g.primitive(prim)
            P = p["POSITION"].astype(float) + t
            mat = J["materials"][prim["material"]] if prim.get("material") is not None else {}
            pbr = mat.get("pbrMetallicRoughness", {})
            f = [lin2srgb(c) / 255 for c in pbr.get("baseColorFactor", [1, 1, 1, 1])[:3]]
            tex = None
            if "baseColorTexture" in pbr and "TEXCOORD_0" in p:
                ti = pbr["baseColorTexture"]["index"]
                if ti not in images:
                    images[ti] = np.asarray(g.texture_image(ti).convert("RGB"))
                tex = images[ti]
            UV = p.get("TEXCOORD_0")
            for a, b, c in p["indices"]:
                tris.append(P[[a, b, c]])
                if tex is not None:
                    u, v = UV[[a, b, c]].mean(0)
                    H, W = tex.shape[:2]
                    px = tex[min(int(v % 1 * H), H - 1), min(int(u % 1 * W), W - 1)]   # glTF: v from the top
                    rgb = tuple(int(min(255, px[k] * f[k])) for k in range(3))
                else:
                    rgb = tuple(int(min(255, 255 * f[k])) for k in range(3))
                cols.append(rgb)
        out[node["name"]] = (np.array(tris), cols)
    return out


def convert_bike(name, T, cols, front_plus_z):
    cols = LC.quantise(cols, thr=30.0)
    # drop display ground planes (flat, wide pieces at the bottom; the Kawasaki file has one)
    lo = T.reshape(-1, 3).min(0)
    keep = np.ones(len(T), bool)
    for c in LC.components(T):
        P = T[c].reshape(-1, 3)
        sz = P.max(0) - P.min(0)
        if sz[1] < 0.02 and sz[0] > 0.5 and sz[2] > 0.5 and P[:, 1].min() - lo[1] < 0.02:
            keep[c] = False
    T = T[keep]
    cols = [c for c, k in zip(cols, keep) if k]
    lo, hi = T.reshape(-1, 3).min(0), T.reshape(-1, 3).max(0)
    comps = LC.components(T)
    ground = lo[1]
    tyres = []
    for c in comps:
        P = T[c].reshape(-1, 3)
        clo, chi = P.min(0), P.max(0)
        sz = chi - clo
        dark = np.mean([LC.lum(cols[t]) < 90 for t in c]) > 0.4
        # tyre: round piece touching the ground (the skinned cruiser's rear wheel sits 0.11 m up in its bind pose)
        if clo[1] - ground < 0.15 and 0.3 < sz[1] < 1.2 and abs(sz[1] - sz[2]) < 0.3 * sz[1] and sz[0] < 0.5 and len(c) > 20:
            tyres.append(dict(tris=c, centre=(clo + chi) / 2, r=sz[1] / 2, w=sz[0], dark=dark))
    tyres.sort(key=lambda t: -len(t["tris"]))
    mid = (lo + hi) / 2
    ends = {}
    for t in tyres:
        k = t["centre"][2] < mid[2]
        if k not in ends:
            ends[k] = t
    assert len(ends) == 2, "%s: found %d wheel ends (%d tyre pieces)" % (name, len(ends), len(tyres))
    if front_plus_z:
        T = T * np.array([-1, 1, -1])
        for t in ends.values():
            t["centre"] = t["centre"] * np.array([-1, 1, -1])
    origin = sum(t["centre"] for t in ends.values()) / 2
    T = T - origin
    wheel_of, centre, tlo_hi = {}, {}, {}
    for t in ends.values():
        c = t["centre"] - origin
        w = "F" if c[2] < 0 else "R"
        centre[w] = (c, t["r"], t["w"])
        tlo_hi[w] = (T[t["tris"]].reshape(-1, 3).min(0), T[t["tris"]].reshape(-1, 3).max(0))
        tyre_faces = [ti for ti in t["tris"] if LC.lum(cols[ti]) < 90 or not t["dark"]]
        # one Tire part per wheel (the game measures the wheel radius from it): its dominant colour
        cnt = {}
        for ti in tyre_faces:
            cnt[cols[ti]] = cnt.get(cols[ti], 0) + 1
        tyre_col = max(cnt, key=cnt.get)
        for ti in t["tris"]:
            if ti in set(tyre_faces):
                wheel_of[ti] = (w, "Tire")
                cols[ti] = tyre_col
            else:
                wheel_of[ti] = (w, "Rim")
    assert sorted(centre) == ["F", "R"], name
    for c in comps:
        if c[0] in wheel_of:
            continue
        P = T[c].reshape(-1, 3)
        cc = (P.min(0) + P.max(0)) / 2
        for w, (wc, r, ww) in centre.items():
            tl, th = tlo_hi[w]
            # inside the tyre's own box (y, z): the game finds the wheel centre from the wheel parts' box
            if math.hypot(cc[1] - wc[1], cc[2] - wc[2]) < r * 0.85 and abs(cc[0] - wc[0]) < max(ww, 0.15) \
                    and np.all(P.min(0)[1:] >= tl[1:] - 0.005) and np.all(P.max(0)[1:] <= th[1:] + 0.005):
                for ti in c:
                    wheel_of[ti] = (w, "Rim")
                break
    body = [ti for ti in range(len(T)) if ti not in wheel_of]
    areas = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    by_col = {}
    for ti in body:
        by_col[cols[ti]] = by_col.get(cols[ti], 0) + areas[ti]
    sat = {c: a for c, a in by_col.items() if LC.hsv(c)[1] > 0.3 and LC.hsv(c)[2] > 0.25}
    paint = max(sat, key=sat.get) if sat else max(by_col, key=by_col.get)
    zmin, zmax = T[body].reshape(-1, 3)[:, 2].min(), T[body].reshape(-1, 3)[:, 2].max()
    length = zmax - zmin
    parts = {}
    for ti in range(len(T)):
        c = cols[ti]
        if ti in wheel_of:
            w, kind = wheel_of[ti]
            pname = "%s_Wheel_%s_%s_%s" % (name, w, kind, LC.hexof(c))
        else:
            h, s, v = LC.hsv(c)
            zc = T[ti][:, 2].mean()
            if c == paint:
                role = "Paint"
            elif (h < 0.03 or h > 0.95) and s > 0.5 and v > 0.5 and zc > zmax - 0.15 * length:
                role = "TailLight"
            else:
                role = "Detail"
            pname = "%s_%s_%s" % (name, role, LC.hexof(c))
        parts.setdefault(pname, ([], c))[0].append(T[ti])
    # calibration marker: a tiny tetrahedron 1 m above the origin
    e = 0.02
    ref = np.array([[[0, 1, 0], [e, 1, 0], [0, 1 + e, 0]], [[0, 1, 0], [0, 1, e], [e, 1, 0]],
                    [[0, 1, 0], [0, 1 + e, 0], [0, 1, e]], [[e, 1, 0], [0, 1, e], [0, 1 + e, 0]]], float)
    parts["%s_Ref_ffffff" % name] = (list(ref), (255, 255, 255))
    parts = {k: (np.array(v[0]), v[1]) for k, v in parts.items()}
    # measure like the game does (CarModelKit.Get): frame from the wheel centres (part boxes) and the Ref marker,
    # sizes from the parts' bounding-box corners in that frame (the wheels need not be the same size)
    def box(tris):
        P = np.asarray(tris).reshape(-1, 3)
        return P.min(0), P.max(0)
    wc = {}
    for w in ("F", "R"):
        los, his = zip(*[box(tris) for k, (tris, _) in parts.items() if "_Wheel_%s_" % w in k])
        wc[w] = (np.min(los, 0) + np.max(his, 0)) / 2
    f = (wc["F"] - wc["R"]) / np.linalg.norm(wc["F"] - wc["R"])
    o = (wc["F"] + wc["R"]) / 2
    up = np.array([0, 1.0, 0]) - o
    up = up - f * up.dot(f)
    up /= np.linalg.norm(up)
    zs, tire_y = [], []
    for k, (tris, _) in parts.items():
        if "_Ref_" in k:
            continue
        lo_, hi_ = box(tris)
        for cx in (lo_[0], hi_[0]):
            for cy in (lo_[1], hi_[1]):
                for cz in (lo_[2], hi_[2]):
                    v = np.array([cx, cy, cz]) - o
                    zs.append(v.dot(-f))
                    if "_Wheel_F_Tire_" in k:
                        tire_y.append(v.dot(up))
    kit_length = max(zs) - min(zs)
    kit_radius = (max(tire_y) - min(tire_y)) / 2
    allp = T.reshape(-1, 3)
    roles = {}
    for k, (tris, _) in parts.items():
        bits = k.split("_")
        r = "_".join(bits[1:4]) if bits[1] == "Wheel" else bits[1]
        roles[r] = roles.get(r, 0) + len(tris)
    info = {"Source": "motorcycle pack (%s)" % BIKES[name]["Kind"], "Type": "Motorcycle", "Triangles": int(len(T)),
            "Parts": len(parts), "PaintHex": LC.hexof(paint),
            "LengthM": round(float(kit_length), 3),
            "WidthM": round(float(allp[:, 0].max() - allp[:, 0].min()), 3),
            "HeightM": round(float(allp[:, 1].max() - allp[:, 1].min()), 3),
            "WheelbaseM": round(float(np.linalg.norm(wc["F"] - wc["R"])), 3),
            "WheelRadiusM": round(float(kit_radius), 3),
            "RoleTriangles": dict(sorted(roles.items())), "PartNames": sorted(parts)}
    return parts, info


def main():
    src = sys.argv[1]
    for a in sys.argv[2:]:
        if "=" in a:
            k, v = a.split("=", 1)
            FRONT[k] = v
    bikes = load_bikes(src)
    cars = C.read_glb(CARS_GLB)
    info = json.load(open(CARS_JSON))
    w = C.GlbWriter()
    roots = []
    for car, parts in cars.items():
        if info.get(car, {}).get("Type") == "Motorcycle":
            continue   # re-run: motorcycles are written again below
        children = [w.mesh_node(n, [{"tri": T[i], "nor": N[i]} for i in range(len(T))], rgb, np.zeros(3))
                    for n, T, N, rgb in sorted(parts, key=lambda p: p[0])]
        roots.append(w.group(car, children))
    for name, opts in BIKES.items():
        T, cols = bikes[opts["Node"]]
        parts, bi = convert_bike(name, T, cols, FRONT.get(name, "+Z") == "+Z")
        children = [w.mesh_node(n, [{"tri": t, "nor": None} for t in tris], rgb, np.zeros(3)) for n, (tris, rgb) in sorted(parts.items())]
        roots.append(w.group(name, children))
        info[name] = bi
        print("%-8s %5d tris %3d parts paint %s  L %.2f H %.2f  wb %.2f r %.3f  %s" % (
            name, bi["Triangles"], bi["Parts"], bi["PaintHex"], bi["LengthM"], bi["HeightM"], bi["WheelbaseM"],
            bi["WheelRadiusM"], {k: v for k, v in bi["RoleTriangles"].items() if not k.startswith("Wheel")}))
    w.write(CARS_GLB, roots, "SOLARA lowpoly_cars_convert.py + motorcycles_convert.py")
    json.dump(info, open(CARS_JSON, "w"), indent=1)
    back = C.read_glb(CARS_GLB)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    tiles = []
    for name in BIKES:
        parts = [p for p in back[name] if "_Ref_" not in p[0]]
        tile = Image.new("RGB", (880, 300), (232, 235, 240))
        tile.paste(C.render(parts, yaw=60), (0, 20))    # front three-quarter (front = -Z)
        tile.paste(C.render(parts, yaw=240), (440, 20))
        ImageDraw.Draw(tile).text((8, 4), "%s (%s)  %d üçgen, %d parça — sol: ön" % (
            name, BIKES[name]["Kind"], sum(len(T) for _, T, _, _ in parts), len(parts)), font=font, fill=(20, 20, 20))
        tiles.append(tile)
    sheet = Image.new("RGB", (880 * 2, 300 * math.ceil(len(tiles) / 2)), (232, 235, 240))
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % 2) * 880, (i // 2) * 300))
    sheet.save(OUT_PREVIEW)
    print("->", CARS_GLB, "(%d KB)" % (os.path.getsize(CARS_GLB) // 1024))


if __name__ == "__main__":
    main()
