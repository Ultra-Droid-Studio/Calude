#!/usr/bin/env python3
"""convert_motors.py — kullanıcının motosiklet modellerini tek, sade bir GLB vitrinine (Motorlar.glb) toplar.

Kaynak .glb'lerin bazıları EXT_meshopt_compression + KHR_mesh_quantization + KHR_texture_basisu (KTX2) kullanıyor;
Godot bunları açamayabilir. Burada ağlar çözülür (tools/gltf_decode.py), düğüm dönüşümleri köşelere işlenir ve
KTX2 dokular önceden RGBA'ya çevrilmiş hâlleriyle (<ktx-klasörü>/<model>/<resim>.rgba + .json; three.js'in Basis
çözücüsüyle) PNG olarak gömülür. FBX (Kawasaki) malzeme renkleriyle eklenir. Her motor kendi düğümünde, kökeni
tabanının ortası, birim metre; hepsi yan yana. Yalnızca görsel model: oyun işlevi yok.

Kullanım: python3 -I tools/godot_export/convert_motors.py <motor-klasörü> <ktx-klasörü> <fbx-dosyası> <çıktı.glb>
"""
import glob
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import gltf_decode  # noqa: E402
import convert_packs as CP  # noqa: E402
from glb_writer import GLB  # noqa: E402


class M:
    def __init__(self):
        self.pos, self.nrm, self.uv, self.col, self.idx = [], [], [], [], []


def png_bytes(img):
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return b.getvalue()


def main():
    src, ktx, fbx, out = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    glb = GLB()
    glb.samplers.append({"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497})
    models = []   # (name, [(M, material)])
    for path in sorted(glob.glob(os.path.join(src, "*.glb"))):
        stem = os.path.splitext(os.path.basename(path))[0]
        g = gltf_decode.load(path)
        J = g.json
        tex_cache, mat_cache = {}, {}

        def texture(ti):
            if ti in tex_cache:
                return tex_cache[ti]
            t = J["textures"][ti]
            ext = t.get("extensions", {})
            src_i = ext["KHR_texture_basisu"]["source"] if "KHR_texture_basisu" in ext else \
                ext.get("EXT_texture_webp", {}).get("source", t.get("source"))
            img = None
            if "KHR_texture_basisu" in ext:
                meta = os.path.join(ktx, stem, "%d.json" % src_i)
                if os.path.exists(meta):
                    m = json.load(open(meta))
                    raw = open(os.path.join(ktx, stem, "%d.rgba" % src_i), "rb").read()
                    img = Image.frombytes("RGBA", (m["w"], m["h"]), raw[:m["w"] * m["h"] * 4])
            else:
                img = g.image(src_i)
            if img is None:
                tex_cache[ti] = None
                return None
            glb.images.append({"bufferView": glb.view(png_bytes(img.convert("RGBA"))), "mimeType": "image/png",
                               "name": "%s_%d" % (stem, src_i)})
            glb.textures.append({"sampler": 0, "source": len(glb.images) - 1})
            tex_cache[ti] = len(glb.textures) - 1
            return tex_cache[ti]

        def material(mi):
            if mi in mat_cache:
                return mat_cache[mi]
            src_m = J["materials"][mi] if mi is not None else {}
            pbr = src_m.get("pbrMetallicRoughness", {})
            m = {"name": "%s_%s" % (stem, src_m.get("name", "mat%s" % mi)),
                 "pbrMetallicRoughness": {"baseColorFactor": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                                          "metallicFactor": pbr.get("metallicFactor", 1.0),
                                          "roughnessFactor": pbr.get("roughnessFactor", 1.0)}}
            if "baseColorTexture" in pbr:
                ti = texture(pbr["baseColorTexture"]["index"])
                if ti is not None:
                    m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": ti}
            for k in ("emissiveFactor", "alphaMode", "alphaCutoff", "doubleSided"):
                if k in src_m:
                    m[k] = src_m[k]
            glb.materials.append(m)
            mat_cache[mi] = len(glb.materials) - 1
            return mat_cache[mi]

        # birden çok iskelet (Armature) içeren paket dosyası: her iskelet ayrı bir motor; zemin düzlemleri (Plane) atlanır
        par = g.parents()

        def group_of(ni):
            k = ni
            while k is not None:
                nm = J["nodes"][k].get("name", "")
                if nm.startswith("Armature") or nm.startswith("Plane"):
                    return nm
                k = par.get(k)
            return ""
        arm = sorted({group_of(ni) for ni, _, _ in g.mesh_nodes() if group_of(ni).startswith("Armature")})
        split = len(arm) >= 2
        groups = {}
        for ni, mi, Mw in g.mesh_nodes():
            gk = group_of(ni)
            if split and gk.startswith("Plane"):
                continue
            prims = groups.setdefault(gk if split else "", [])
            NM = np.linalg.inv(Mw[:3, :3]).T
            for prim in J["meshes"][mi]["primitives"]:
                if prim.get("mode", 4) != 4:
                    continue
                p = g.primitive(prim)
                P = (np.c_[p["POSITION"].astype(float), np.ones(len(p["POSITION"]))] @ Mw.T)[:, :3]
                if "NORMAL" in p:
                    N = p["NORMAL"].astype(float) @ NM.T
                    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
                else:
                    N = None
                UV = p.get("TEXCOORD_0")
                if UV is not None:
                    UV = UV.astype(float)
                    # KHR_texture_transform (nicelenmiş UV'lerde ölçek/kaydırma burada olur)
                    mj = J["materials"][prim["material"]] if prim.get("material") is not None else {}
                    tt = mj.get("pbrMetallicRoughness", {}).get("baseColorTexture", {}).get("extensions", {}).get("KHR_texture_transform")
                    if tt:
                        UV = UV * np.array(tt.get("scale", [1, 1])) + np.array(tt.get("offset", [0, 0]))
                det = np.linalg.det(Mw[:3, :3])
                m = M()
                m.pos = [tuple(v) for v in P]
                if N is None:
                    N = np.zeros_like(P)
                    for a, b, c in p["indices"]:
                        n = np.cross(P[b] - P[a], P[c] - P[a])
                        N[[a, b, c]] += n
                    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
                m.nrm = [tuple(v) for v in N]
                m.uv = [tuple(v) for v in UV] if UV is not None else [(0.0, 0.0)] * len(P)
                m.col = [(1.0, 1.0, 1.0)] * len(P)
                tri = p["indices"] if det > 0 else p["indices"][:, [0, 2, 1]]   # aynalı dönüşümde sarımı çevir
                m.idx = [int(x) for x in tri.reshape(-1)]
                prims.append((m, material(prim.get("material"))))
        for k, gk in enumerate(sorted(groups)):
            models.append((stem if not split else "%s_%d" % (stem, k + 1), groups[gk]))
    # FBX motor (malzeme renkleri)
    objs = CP.load(fbx, False)
    prims, color_mat = [], {}
    by = {}
    for o in objs:
        T = o["T"]
        nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
        for ti in range(len(T)):
            key = tuple(round(x, 3) for x in (o["COL"][ti] or (0.7, 0.7, 0.7)))
            m = by.setdefault(key, M())
            base = len(m.pos)
            for k in range(3):
                m.pos.append(tuple(T[ti, k]))
                m.nrm.append(tuple(nrm[ti]))
                m.uv.append((0.0, 0.0))
                m.col.append((1.0, 1.0, 1.0))
            m.idx.extend((base, base + 1, base + 2))
    for key, m in by.items():
        glb.materials.append({"name": "Kawasaki_%02x%02x%02x" % tuple(int(min(1, max(0, x)) * 255) for x in key),
                              "pbrMetallicRoughness": {"baseColorFactor": CP.lin(key) + [1.0], "metallicFactor": 0.2, "roughnessFactor": 0.5}})
        prims.append((m, len(glb.materials) - 1))
    models.append(("Kawasaki_Ninja_ZX-6R", prims))

    # her model: tabanın ortası köken; FBX'in birimi bilinmiyorsa boyu 2.1 m'ye göre ölçekle (spor motor ~2.1 m)
    children, x = [], 0.0
    for name, prims in models:
        allp = np.array([v for m, _ in prims for v in m.pos])
        lo, hi = allp.min(0), allp.max(0)
        length = max(hi[0] - lo[0], hi[2] - lo[2])
        s = 1.0
        if length > 3.2 or length < 0.8:   # birim hatası (cm / dm): tek motor 1.8–2.4 m olmalı
            s = 2.1 / length
        origin = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
        for m, _ in prims:
            m.pos = [tuple((np.array(v) - origin) * s) for v in m.pos]
        size = (hi - lo) * s
        mesh = glb.add_mesh(name, prims)
        glb.nodes.append({"name": "Motor_" + name.replace(" ", "_").replace("(", "").replace(")", ""), "mesh": mesh,
                          "translation": [x + size[0] / 2, 0.0, 0.0]})
        children.append(len(glb.nodes) - 1)
        print("  %-28s %5d üçgen  boyut %.2f x %.2f x %.2f m%s" % (name, sum(len(m.idx) // 3 for m, _ in prims), *size,
                                                                   "" if s == 1.0 else "  (ölçek %.4f)" % s))
        x += size[0] + 1.0
    glb.nodes.append({"name": "Motorlar", "children": children})
    glb.save(out, [len(glb.nodes) - 1], {"units": "meters"})
    print("%s: %d model, %.1f MB" % (os.path.basename(out), len(models), os.path.getsize(out) / 1e6))


if __name__ == "__main__":
    main()
