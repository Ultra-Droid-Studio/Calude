#!/usr/bin/env python3
"""convert_packs.py — kullanıcının model paketlerini (FBX) Godot için GLB'ye çevirir. Modeller yalnızca "vitrin":
her model kendi düğümünde (kökeni tabanının ortası, birim metre), hepsi bir ızgarada yan yana. Oyun işlevi yok.

  arabalar : LowPoly_Cars_01_fbx.FBX  (araç başına birden çok nesne: gövde + tekerler → yakınlıkla gruplanır)
  agaclar  : LowPoly_Tree_Collection_01_fbx.FBX (her nesne bir ağaç/bitki)
  silahlar : Weapons_Pack.fbx (renkler malzemeden; zemin düzlemi atlanır)
Arabalar ve ağaçlar aynı renk paleti dokusunu kullanır (color_512x512.jpg, GLB'nin içine gömülür).

Kullanım: python3 -I tools/godot_export/convert_packs.py <paketlerin-açıldığı-klasör> <doku-klasörü> <çıktı-klasörü>
  paket klasöründe: "New cars/LowPoly_Cars_01_fbx.FBX", "New trees and plands/LowPoly_Tree_Collection_01_fbx.FBX",
  "New weapons/Weapons_Pack.fbx"; doku klasöründe color_512x512.jpg
"""
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import fbx_reader  # noqa: E402
import cosmo_cars_convert as C  # noqa: E402
from glb_writer import GLB  # noqa: E402

SRC = TEX = OUT = None   # main() doldurur (convert_motors.py bu dosyayı modül olarak da kullanır)


def uv_layers(path):
    _, root = fbx_reader.read(path)
    out = {}
    for n in root.find("Objects").children:
        if n.name != "Geometry":
            continue
        idx = n.find("PolygonVertexIndex").props[0]
        cp = [i if i >= 0 else -i - 1 for i in idx]
        layer = n.find("LayerElementUV")
        if layer is None:
            continue
        data = np.array(layer.find("UV").props[0], float).reshape(-1, 2)
        mapping = layer.find("MappingInformationType").props[0]
        ref = layer.find("ReferenceInformationType").props[0]
        ix = layer.find("UVIndex")
        if mapping == "ByPolygonVertex":
            ids = np.array(ix.props[0]) if (ref != "Direct" and ix) else np.arange(len(cp))
        else:
            base = np.array(ix.props[0]) if (ref != "Direct" and ix) else np.arange(len(data))
            ids = base[np.array(cp)]
        out[n.props[0]] = data[ids]
    conns = {}
    for c in root.find("Connections").find_all("C"):
        if c.props[0] == "OO" and c.props[1] in out:
            conns[c.props[2]] = c.props[1]
    return out, conns


def geometric(path):
    _, root = fbx_reader.read(path)
    out = {}
    for n in root.find("Objects").children:
        if n.name == "Model":
            p = fbx_reader._props70(n)
            G = np.eye(4)
            G[:3, :3] = C.rot(tuple(p.get("GeometricRotation", (0, 0, 0)))) @ np.diag(p.get("GeometricScaling", (1, 1, 1)))
            G[:3, 3] = p.get("GeometricTranslation", (0, 0, 0))
            out[n.props[0]] = G
    return out


def load(path, use_uv):
    """Nesneler: üçgenler (dünya, metre), köşe başına UV (palet) ya da üçgen başına renk (malzeme)."""
    sc = fbx_reader.scene(path)
    GEO = geometric(path)
    uvs, geo_of = uv_layers(path) if use_uv else ({}, {})
    zup = sc["up_axis"] == 2
    unit = (sc["unit_scale"] or 1.0) / 100.0   # FBX birimi santimetre katı → metre
    objs = []
    for mid, m in sc["models"].items():
        g = m["geometry"]
        if not g or not g["polys"]:
            continue
        M = C.world_matrix(sc, mid) @ GEO.get(mid, np.eye(4))
        V = (np.c_[np.array(g["verts"], float), np.ones(len(g["verts"]))] @ M.T)[:, :3]
        if zup:
            V = V[:, [0, 2, 1]] * np.array([1, 1, -1])
        V = V * unit
        UV = uvs.get(geo_of.get(mid))
        tris, tuv, tcol = [], [], []
        corner = 0
        for pi, poly in enumerate(g["polys"]):
            ids = list(range(corner, corner + len(poly)))
            corner += len(poly)
            col = None
            if UV is None or len(UV) < corner:
                mi = 0
                if g["mats"] is not None:
                    mi = g["mats"][pi] if g["mapping"] == "ByPolygon" else g["mats"][0]
                mats = m["materials"]
                col = tuple(mats[mi]["color"]) if mi < len(mats) else (0.7, 0.7, 0.7)
            for k in range(1, len(poly) - 1):
                tris.append(V[[poly[0], poly[k], poly[k + 1]]])
                if UV is not None and len(UV) >= corner:
                    tuv.append(UV[[ids[0], ids[k], ids[k + 1]]])
                tcol.append(col)
        if not tris:
            continue
        T = np.array(tris)
        objs.append(dict(name=m["name"], T=T, UV=np.array(tuv) if tuv else None, COL=tcol,
                         lo=T.reshape(-1, 3).min(0), hi=T.reshape(-1, 3).max(0)))
    return objs


def cluster(objs, rel):
    size = np.median([np.max(o["hi"] - o["lo"]) for o in objs])
    pad = size * rel
    par = list(range(len(objs)))

    def f(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for i in range(len(objs)):
        for j in range(i + 1, len(objs)):
            a, b = objs[i], objs[j]
            if np.all(a["lo"] - pad <= b["hi"]) and np.all(b["lo"] - pad <= a["hi"]):
                par[f(i)] = f(j)
    groups = {}
    for i in range(len(objs)):
        groups.setdefault(f(i), []).append(objs[i])
    return list(groups.values())


class M:
    def __init__(self):
        self.pos, self.nrm, self.uv, self.col, self.idx = [], [], [], [], []


def lin(c):
    return [((x / 12.92) if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c]


def write_pack(groups, names, path, textured, spacing_pad=1.0):
    glb = GLB()
    if textured:
        jpg = open(os.path.join(TEX, "color_512x512.jpg"), "rb").read()
        glb.samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
        glb.images.append({"bufferView": glb.view(jpg), "mimeType": "image/jpeg", "name": "palette"})
        glb.textures.append({"sampler": 0, "source": 0})
        glb.materials.append({"name": "Palette", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                                         "metallicFactor": 0.0, "roughnessFactor": 0.8}})
    color_mat = {}
    # ızgara: satır başına ~sqrt(n), hücre = en büyük modelin boyu
    sizes = [np.max(np.vstack([o["T"].reshape(-1, 3) for o in g]), 0) - np.min(np.vstack([o["T"].reshape(-1, 3) for o in g]), 0) for g in groups]
    cell = max(max(s[0], s[2]) for s in sizes) + spacing_pad
    cols = max(1, int(math.ceil(math.sqrt(len(groups)))))
    children, tri_total = [], 0
    for gi, g in enumerate(groups):
        allv = np.vstack([o["T"].reshape(-1, 3) for o in g])
        lo, hi = allv.min(0), allv.max(0)
        origin = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])   # tabanın ortası
        prims = {}
        for o in g:
            T = o["T"] - origin
            nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
            for ti in range(len(T)):
                if textured and o["UV"] is not None:
                    key = "tex"
                else:
                    c = o["COL"][ti] or (0.7, 0.7, 0.7)
                    key = tuple(round(x, 3) for x in c)
                m = prims.setdefault(key, M())
                base = len(m.pos)
                for k in range(3):
                    m.pos.append(tuple(T[ti, k]))
                    m.nrm.append(tuple(nrm[ti]))
                    if key == "tex":
                        u, v = o["UV"][ti, k]
                        m.uv.append((float(u), float(1 - v)))
                    else:
                        m.uv.append((0.0, 0.0))
                    m.col.append((1.0, 1.0, 1.0))
                m.idx.extend((base, base + 1, base + 2))
        plist = []
        for key, m in prims.items():
            if key == "tex":
                mi = 0
            else:
                if key not in color_mat:
                    glb.materials.append({"name": "Color_%02x%02x%02x" % tuple(int(min(1, max(0, x)) * 255) for x in key),
                                          "pbrMetallicRoughness": {"baseColorFactor": lin(key) + [1.0],
                                                                   "metallicFactor": 0.0, "roughnessFactor": 0.7}})
                    color_mat[key] = len(glb.materials) - 1
                mi = color_mat[key]
            plist.append((m, mi))
            tri_total += len(m.idx) // 3
        mesh = glb.add_mesh(names[gi], plist)
        r, c = divmod(gi, cols)
        glb.nodes.append({"name": names[gi], "mesh": mesh, "translation": [c * cell, 0.0, r * cell]})
        children.append(len(glb.nodes) - 1)
    glb.nodes.append({"name": os.path.splitext(os.path.basename(path))[0], "children": children})
    glb.save(path, [len(glb.nodes) - 1], {"units": "meters"})
    dims = [tuple(round(float(x), 2) for x in s) for s in sizes]
    print("%s: %d model, %d üçgen, %.1f MB, en büyük %.1f m" % (os.path.basename(path), len(groups), tri_total,
                                                                  os.path.getsize(path) / 1e6, max(max(d) for d in dims)))
    return dims


def main():
    global SRC, TEX, OUT
    SRC, TEX, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(OUT, exist_ok=True)
    # arabalar: gövde + tekerler yakınlıkla bir araç; küçük parçalar (150 üçgenden az grup) atlanır
    objs = load(os.path.join(SRC, "New cars", "LowPoly_Cars_01_fbx.FBX"), True)
    gs = [g for g in cluster(objs, 0.004) if sum(len(o["T"]) for o in g) > 150]
    gs.sort(key=lambda g: -np.max(np.max([o["hi"] for o in g], 0) - np.min([o["lo"] for o in g], 0)))
    dims = write_pack(gs, ["Araba_%02d" % (i + 1) for i in range(len(gs))], os.path.join(OUT, "Arabalar.glb"), True)
    print("  araba boyları (en x boy x uzunluk, m):", dims[:5], "...")
    # ağaçlar ve bitkiler: her nesne ayrı
    objs = load(os.path.join(SRC, "New trees and plands", "LowPoly_Tree_Collection_01_fbx.FBX"), True)
    objs.sort(key=lambda o: int(o["name"]) if o["name"].isdigit() else 999)
    dims = write_pack([[o] for o in objs], ["Agac_%s" % o["name"] for o in objs], os.path.join(OUT, "Agaclar.glb"), True)
    print("  ağaç boyları:", dims[:5], "...")
    # silahlar: zemin düzlemi atlanır, parçalar yakınlıkla gruplanır
    objs = load(os.path.join(SRC, "New weapons", "Weapons_Pack.fbx"), False)
    med = np.median([np.max(o["hi"] - o["lo"]) for o in objs])
    objs = [o for o in objs if np.max(o["hi"] - o["lo"]) < 12 * med]
    # bu paketin birim ayarı yanlış (tüfek ~32 m çıkıyor): 0.03 ile tüfek ~1 m, tabanca ~0.3 m, RPG ~1 m olur
    for o in objs:
        o["T"] = o["T"] * 0.03
        o["lo"], o["hi"] = o["lo"] * 0.03, o["hi"] * 0.03
    gs = [g for g in cluster(objs, 0.002) if sum(len(o["T"]) for o in g) > 30]
    gs.sort(key=lambda g: (round(min(o["lo"][2] for o in g), 1), min(o["lo"][0] for o in g)))
    dims = write_pack(gs, ["Silah_%02d" % (i + 1) for i in range(len(gs))], os.path.join(OUT, "Silahlar.glb"), False, 0.15)
    print("  silah boyları:", dims[:5], "...")


if __name__ == "__main__":
    main()
