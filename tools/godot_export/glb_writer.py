"""glb_writer.py — küçük, bağımlılıksız PNG ve GLB (glTF 2.0 ikili) yazıcı; export_map.py ve convert_packs.py kullanır."""
import json
import struct
import zlib


def png(w, h, rgba):
    raw = b"".join(b"\x00" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accs, self.meshes, self.nodes = [], [], [], []
        self.materials, self.textures, self.images, self.samplers = [], [], [], []

    def view(self, data, target=None):
        while len(self.bin) % 4:
            self.bin.append(0)
        off = len(self.bin)
        self.bin.extend(data)
        v = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            v["target"] = target
        self.views.append(v)
        return len(self.views) - 1

    def acc(self, data, ctype, count, typ, mn=None, mx=None, target=None, normalized=False):
        a = {"bufferView": self.view(data, target), "componentType": ctype, "count": count, "type": typ}
        if mn is not None:
            a["min"], a["max"] = mn, mx
        if normalized:
            a["normalized"] = True
        self.accs.append(a)
        return len(self.accs) - 1

    def add_mesh(self, name, prims, colors=False):
        """prims: [(Mesh, material index)]. colors=True: köşe renkleri (COLOR_0) da yazılır. Varsayılan kapalı:
        bazı içe aktarıcılar (Godot dahil) COLOR_0 varsa dokuyu köşe rengiyle ÇARPAR; renk dokuda/malzemede olunca
        bu, rengi iki kez uygular."""
        gp = []
        for m, mat in prims:
            if not m.idx:
                continue
            n = len(m.pos)
            pos = b"".join(struct.pack("<3f", *p) for p in m.pos)
            mn = [min(p[i] for p in m.pos) for i in range(3)]
            mx = [max(p[i] for p in m.pos) for i in range(3)]
            attrs = {
                "POSITION": self.acc(pos, 5126, n, "VEC3", mn, mx, 34962),
                "NORMAL": self.acc(b"".join(struct.pack("<3f", *v) for v in m.nrm), 5126, n, "VEC3", target=34962),
                "TEXCOORD_0": self.acc(b"".join(struct.pack("<2f", *v) for v in m.uv), 5126, n, "VEC2", target=34962),
            }
            if colors:
                attrs["COLOR_0"] = self.acc(b"".join(struct.pack("<4B", *(max(0, min(255, round(c * 255))) for c in col), 255)
                                                     for col in m.col), 5121, n, "VEC4", target=34962, normalized=True)
            if n < 65536:
                ind = self.acc(struct.pack("<%dH" % len(m.idx), *m.idx), 5123, len(m.idx), "SCALAR", target=34963)
            else:
                ind = self.acc(struct.pack("<%dI" % len(m.idx), *m.idx), 5125, len(m.idx), "SCALAR", target=34963)
            gp.append({"attributes": attrs, "indices": ind, "material": mat})
        if not gp:
            return None
        self.meshes.append({"name": name, "primitives": gp})
        return len(self.meshes) - 1

    def save(self, path, scene_nodes, extras=None):
        doc = {"asset": {"version": "2.0", "generator": "SOLARA export_map.py"},
               "scene": 0, "scenes": [{"name": "SOLARA", "nodes": scene_nodes}], "nodes": self.nodes,
               "meshes": self.meshes, "materials": self.materials, "accessors": self.accs, "bufferViews": self.views,
               "buffers": [{"byteLength": len(self.bin)}]}
        if self.textures:
            doc["textures"], doc["images"], doc["samplers"] = self.textures, self.images, self.samplers
        if extras:
            doc["scenes"][0]["extras"] = extras
        js = json.dumps(doc, separators=(",", ":")).encode()
        js += b" " * ((4 - len(js) % 4) % 4)
        while len(self.bin) % 4:
            self.bin.append(0)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total))
            f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
            f.write(struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin))


