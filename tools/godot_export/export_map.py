#!/usr/bin/env python3
"""export_map.py — SOLARA haritasını Godot (ve Blender) için GLB + JSON olarak dışa aktarır.

Oyunun GERÇEK harita kodunu (src/ServerScriptService/WorldGen/*.lua: LandBuilder, RoadBuilder, BuildingBuilder,
CityDressing, PropBuilder) Luau -> Lua çevirisiyle (tools/luau2lua.py) lupa içinde, Roblox taklitleriyle
(tools/roblox_mock.py) çalıştırır; oluşan her parçayı (Part / WedgePart, silindir, top) ve Terrain doldurmalarını
(su, deniz yatağı, tepeler) kaydeder ve üçgen ağına çevirir.

Çıktı (<out>/):
  SOLARA_Map.glb   harita: 256 stud'luk karolara bölünmüş düğümler (Godot görünmeyeni çizmez), her karoda en fazla
                   5 malzeme: Opak, Parlak (cam/metal), Neon (ışıyan), Cam (yarı saydam), Su. Renkler palet dokusunda
                   (her renk 4x4 piksel, NEAREST) + köşe rengi (COLOR_0) olarak da yazılır.
  SOLARA_Map.json  oyun verisi: yol ağı (düğüm/kenar, şerit, hız, ışıklı kavşak), POI'ler, doğma noktaları,
                   bölgeler, parseller, ışıklar (PointLight/SpotLight), tabela yazıları.
Birim: METRE. 3.15 stud = 1 m (oyundaki yaya modelleriyle aynı ölçek: PedMeshRig.STUDS_PER_M).
Eksenler: Roblox ve glTF ikisi de sağ el, Y yukarı: konumlar aynen (yalnızca ölçeklenir).

Kullanım: python3 -I tools/godot_export/export_map.py <lupa-site-packages> <out-dir>
"""
import json
import math
import os
import struct
import sys
import zlib

sys.path.insert(0, sys.argv[1])
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))
OUT = os.path.abspath(sys.argv[2])
os.chdir(ROOT)
from lupa import LuaRuntime  # noqa: E402
from luau2lua import convert  # noqa: E402
import roblox_mock  # noqa: E402

STUDS_PER_M = 3.15
STATS = {}
TILE = 256.0  # stud

ENV = r"""
local V2 = {}
Vector2 = {}
function Vector2.new(x, y) return setmetatable({ X = x or 0, Y = y or 0 }, V2) end
V2.__index = function(v, k)
  if k == "Magnitude" then return math.sqrt(v.X * v.X + v.Y * v.Y) end
  if k == "Unit" then local m = math.sqrt(v.X * v.X + v.Y * v.Y); return Vector2.new(v.X / m, v.Y / m) end
  if k == "Dot" then return function(a, b) return a.X * b.X + a.Y * b.Y end end
  if k == "Cross" then return function(a, b) return a.X * b.Y - a.Y * b.X end end
end
V2.__add = function(a, b) return Vector2.new(a.X + b.X, a.Y + b.Y) end
V2.__sub = function(a, b) return Vector2.new(a.X - b.X, a.Y - b.Y) end
V2.__unm = function(a) return Vector2.new(-a.X, -a.Y) end
V2.__div = function(a, b) return Vector2.new(a.X / b, a.Y / b) end
V2.__mul = function(a, b) if type(a) == "number" then a, b = b, a end
  if type(b) == "number" then return Vector2.new(a.X * b, a.Y * b) end
  return Vector2.new(a.X * b.X, a.Y * b.Y) end
Vector2.zero = Vector2.new(0, 0)
do
  local V3mt = getmetatable(Vector3.new(0, 0, 0))
  local oldV3 = V3mt.__index
  V3mt.__index = function(v, k)
    if k == "Lerp" then return function(a, b, t) return Vector3.new(a.X + (b.X - a.X) * t, a.Y + (b.Y - a.Y) * t, a.Z + (b.Z - a.Z) * t) end end
    if k == "FuzzyEq" then return function(a, b, e) e = e or 1e-5; return math.abs(a.X - b.X) <= e and math.abs(a.Y - b.Y) <= e and math.abs(a.Z - b.Z) <= e end end
    if k == "Abs" then return function(a) return Vector3.new(math.abs(a.X), math.abs(a.Y), math.abs(a.Z)) end end
    if k == "Floor" then return function(a) return Vector3.new(math.floor(a.X), math.floor(a.Y), math.floor(a.Z)) end end
    return oldV3(v, k)
  end
  Vector3.xAxis = Vector3.new(1, 0, 0); Vector3.yAxis = Vector3.new(0, 1, 0); Vector3.zAxis = Vector3.new(0, 0, 1)
end
function Color3.fromHSV(h, s, v)
  local i = math.floor(h * 6); local f = h * 6 - i
  local p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
  i = i % 6
  if i == 0 then return Color3.new(v, t, p) elseif i == 1 then return Color3.new(q, v, p)
  elseif i == 2 then return Color3.new(p, v, t) elseif i == 3 then return Color3.new(p, q, v)
  elseif i == 4 then return Color3.new(t, p, v) end
  return Color3.new(v, p, q)
end
do
  local C3mt = getmetatable(Color3.new(0, 0, 0))
  local oldC3 = C3mt.__index
  C3mt.__index = function(c, k)
    if k == "ToHSV" then return function(self)
      local r, g, b = self.R, self.G, self.B
      local mx, mn = math.max(r, g, b), math.min(r, g, b)
      local d, h = mx - mn, 0
      if d > 0 then
        if mx == r then h = ((g - b) / d) % 6 elseif mx == g then h = (b - r) / d + 2 else h = (r - g) / d + 4 end
        h = h / 6
      end
      return h, (mx > 0) and d / mx or 0, mx
    end end
    if k == "ToHex" then return function(self) return string.format("%02X%02X%02X", math.floor(self.R * 255 + 0.5), math.floor(self.G * 255 + 0.5), math.floor(self.B * 255 + 0.5)) end end
    return oldC3(c, k)
  end
end
table.freeze = table.freeze or function(t) return t end
table.find = table.find or function(t, v) for i, x in ipairs(t) do if x == v then return i end end return nil end
string.split = string.split or function(s, sep)
  local out, i = {}, 1
  while true do
    local a, b = string.find(s, sep, i, true)
    if not a then out[#out + 1] = string.sub(s, i); break end
    out[#out + 1] = string.sub(s, i, a - 1); i = b + 1
  end
  return out
end
UDim2 = { new = function(...) return { ... } end, fromScale = function(...) return { ... } end, fromOffset = function(...) return { ... } end }
UDim = { new = function(...) return { ... } end }
Font = { new = function(...) return { ... } end, fromEnum = function(e) return { e } end }
NumberSequence = { new = function(...) return { ... } end }
NumberSequenceKeypoint = { new = function(...) return { ... } end }
ColorSequence = { new = function(...) return { ... } end }
ColorSequenceKeypoint = { new = function(...) return { ... } end }
NumberRange = { new = function(...) return { ... } end }
task = { wait = function() return 0 end, spawn = function(f, ...) f(...) end, defer = function(f, ...) f(...) end, delay = function() end }

TERRAIN = {}
TERRAIN_COLORS = {}
local Tm = {}
function Tm.FillBlock(t, cf, size, mat) TERRAIN[#TERRAIN + 1] = { Kind = "Block", CF = cf, Size = size, Mat = mat } end
function Tm.FillBall(t, c, r, mat) TERRAIN[#TERRAIN + 1] = { Kind = "Ball", C = c, R = r, Mat = mat } end
function Tm.FillCylinder(t, cf, h, r, mat) TERRAIN[#TERRAIN + 1] = { Kind = "Cyl", CF = cf, H = h, R = r, Mat = mat } end
function Tm.FillWedge(t, cf, size, mat) TERRAIN[#TERRAIN + 1] = { Kind = "Wedge", CF = cf, Size = size, Mat = mat } end
function Tm.SetMaterialColor(t, mat, c) TERRAIN_COLORS[mat] = c end
function Tm.Clear(t) end

game = new("DataModel")
local services = {}
function GETSERVICE(name)
  if name == "CollectionService" then return CollectionService end
  if not services[name] then
    local s = new(name); s.Name = name; s.Parent = game; services[name] = s
    if name == "RunService" then
      s._p.IsRunning = function() return false end; s._p.IsServer = function() return true end
      s._p.IsClient = function() return false end; s._p.IsStudio = function() return false end
    elseif name == "InsertService" then
      s._p.LoadAsset = function() error("InsertService çevrimdışı") end
    end
  end
  return services[name]
end
rawset(getmetatable(game), "__index", getmetatable(game).__index)
game._p.GetService = function(_, name) return GETSERVICE(name) end
workspace = GETSERVICE("Workspace")
local terrain = new("Terrain"); terrain.Name = "Terrain"; terrain.Parent = workspace
for k, f in pairs(Tm) do terrain._p[k] = f end

-- ModuleScript nesneleri: require(nesne) dosyayı çevirip yükler, script = o nesne
MODSRC = {}
LOADED = {}
local realRequire = require
require = function(x)
  if type(x) == "table" and rawget(x, "_cls") == "ModuleScript" then
    if LOADED[x] == nil then
      local src = MODSRC[x]
      if not src then error("modül kaynağı yok: " .. tostring(x.Name)) end
      local fn, err = load('local script = ...\n' .. src[1], '=' .. src[2])
      if not fn then error(src[2] .. ': ' .. err) end
      LOADED[x] = fn(x) or true
    end
    return LOADED[x]
  end
  return realRequire(x)
end
"""


def build_tree(lua):
    """src/<Service>/... dizinlerini Folder/ModuleScript nesnelerine çevirir."""
    g = lua.globals()
    mk_folder = lua.eval("function(parent, name) local f = new('Folder'); f.Name = name; f.Parent = parent; return f end")
    mk_mod = lua.eval("function(parent, name) local m = new('ModuleScript'); m.Name = name; m.Parent = parent; return m end")
    set_src = lua.eval("function(m, src, name) MODSRC[m] = { src, name } end")
    pending = []
    for svc in sorted(os.listdir("src")):
        sdir = os.path.join("src", svc)
        if not os.path.isdir(sdir):
            continue
        s = g.GETSERVICE(svc)

        def walk(d, parent):
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if os.path.isdir(p):
                    walk(p, mk_folder(parent, name))
                elif name.endswith(".lua") and not name.endswith(".server.lua") and not name.endswith(".client.lua"):
                    pending.append((mk_mod(parent, name[:-4]), p))
        walk(sdir, s)
    return pending, set_src


def lua_modules(lua, pending, set_src, needed_prefixes):
    for m, path in pending:
        if not any(path.startswith(pfx) for pfx in needed_prefixes):
            continue
        set_src(m, convert(open(path, encoding="utf-8").read()), path)


def run_world(lua):
    pending, set_src = build_tree(lua)
    lua_modules(lua, pending, set_src, ["src/ReplicatedStorage/Shared/", "src/ReplicatedStorage/Modules/",
                                         "src/ServerScriptService/WorldGen/"])
    res = lua.eval("""function()
      local WG = GETSERVICE('ServerScriptService').WorldGen
      local WB = require(WG.WorldBuilder)
      -- sokak lambaları: oyundaki 3D lamba modeli (StreetLights.glb) Godot'ta ayrı dosyada örneklenir; burada
      -- oyunun kendi yerleştirme çağrısı (konum, yön, bölgeye göre tip) kaydedilir, eski yedek lamba kurulmaz
      local SL = require(WG.StreetLights)
      LAMPS = {}
      SL.Place = function(kit, folder, cf, p, index)
        LAMPS[#LAMPS + 1] = { Style = SL.StyleAt(p.X, p.Z), CF = cf, Index = index }
        return true
      end
      local r = WB.Build({ Yield = false })
      return r
    end""")()
    return res


def c3(c):
    return (c.R, c.G, c.B) if c is not None else (0.6, 0.6, 0.6)


def collect(lua):
    g = lua.globals()
    world = g.workspace.World
    parts, lights, signs = [], [], []
    walk = lua.eval("function(o) return o:GetDescendants() end")
    path_of = lua.eval("""function(o)
      local names = {}
      local p = o.Parent
      while p and p ~= workspace do table.insert(names, 1, p.Name); p = p.Parent end
      return table.concat(names, '/')
    end""")
    for d in walk(world).values():
        cls = d._cls
        p = d._p
        if cls in ("Part", "WedgePart", "CornerWedgePart", "TrussPart", "SpawnLocation", "MeshPart"):
            tr = p.Transparency or 0
            cf, size = p.CFrame, p.Size
            if cf is None or size is None:
                continue
            R = [cf.R[i] for i in range(1, 10)]
            shape = str(p.Shape) if p.Shape is not None else "Enum.PartType.Block"
            kind = {"WedgePart": "Wedge", "CornerWedgePart": "CornerWedge"}.get(cls, "Box")
            if kind == "Box" and shape.endswith("Cylinder"):
                kind = "Cyl"
            elif kind == "Box" and shape.endswith("Ball"):
                kind = "Ball"
            parts.append(dict(kind=kind, cls=cls, name=p.Name, path=path_of(d), P=(cf.P.X, cf.P.Y, cf.P.Z), R=R,
                              S=(size.X, size.Y, size.Z), C=c3(p.Color), M=str(p.Material or "Enum.Material.SmoothPlastic"),
                              T=float(tr), collide=(p.CanCollide is not False)))
        elif cls in ("PointLight", "SpotLight", "SurfaceLight"):
            par = p.Parent
            if par is not None and par._p.CFrame is not None:
                pc = par._p.CFrame.P
                lights.append(dict(type=cls, pos=[pc.X / STUDS_PER_M, pc.Y / STUDS_PER_M, pc.Z / STUDS_PER_M],
                                   color=list(c3(p.Color)), brightness=p.Brightness or 1,
                                   range=(p.Range or 8) / STUDS_PER_M, path=path_of(par)))
        elif cls == "TextLabel":
            gui = p.Parent
            part = gui._p.Parent if gui is not None else None
            if part is not None and part._p.CFrame is not None:
                pc = part._p.CFrame.P
                signs.append(dict(text=p.Text, face=str(gui._p.Face), pos=[pc.X / STUDS_PER_M, pc.Y / STUDS_PER_M, pc.Z / STUDS_PER_M],
                                  color=list(c3(p.TextColor3)), size=[part._p.Size.X / STUDS_PER_M, part._p.Size.Y / STUDS_PER_M,
                                                                       part._p.Size.Z / STUDS_PER_M]))
    terrain = []
    for t in g.TERRAIN.values():
        if t.Kind == "Block":
            terrain.append(dict(kind="Block", P=(t.CF.P.X, t.CF.P.Y, t.CF.P.Z), S=(t.Size.X, t.Size.Y, t.Size.Z), M=str(t.Mat)))
        elif t.Kind == "Ball":
            terrain.append(dict(kind="Ball", P=(t.C.X, t.C.Y, t.C.Z), r=t.R, M=str(t.Mat)))
        else:
            terrain.append(dict(kind=t.Kind, M=str(t.Mat)))
    tcol = {str(k): c3(v) for k, v in g.TERRAIN_COLORS.items()}
    return parts, lights, signs, terrain, tcol


# ---------------------------------------------------------------- geometri
def box_faces(sx, sy, sz):
    x, y, z = sx / 2, sy / 2, sz / 2
    F = []
    for n, quad in (((1, 0, 0), [(x, -y, -z), (x, y, -z), (x, y, z), (x, -y, z)]),
                    ((-1, 0, 0), [(-x, -y, z), (-x, y, z), (-x, y, -z), (-x, -y, -z)]),
                    ((0, 1, 0), [(-x, y, -z), (-x, y, z), (x, y, z), (x, y, -z)]),
                    ((0, -1, 0), [(-x, -y, z), (-x, -y, -z), (x, -y, -z), (x, -y, z)]),
                    ((0, 0, 1), [(x, -y, z), (x, y, z), (-x, y, z), (-x, -y, z)]),
                    ((0, 0, -1), [(-x, -y, -z), (-x, y, -z), (x, y, -z), (x, -y, -z)])):
        F.append(quad)
    return F


def wedge_faces(sx, sy, sz):
    """Roblox WedgePart: eğimli yüz -Z ve yukarı bakar, dik yüz +Z."""
    x, y, z = sx / 2, sy / 2, sz / 2
    return [
        [(-x, -y, -z), (-x, -y, z), (x, -y, z), (x, -y, -z)],                 # alt
        [(x, -y, z), (x, y, z), (-x, y, z), (-x, -y, z)],                     # arka (+Z)
        [(-x, -y, -z), (-x, y, z), (x, y, z), (x, -y, -z)],                   # eğim
        [(x, -y, -z), (x, y, z), (x, -y, z)],                                 # +X yan
        [(-x, -y, z), (-x, y, z), (-x, -y, -z)],                              # -X yan
    ]


def corner_wedge_faces(sx, sy, sz):
    """Roblox CornerWedgePart: tepe (+X, +Y, -Z) köşesinde."""
    x, y, z = sx / 2, sy / 2, sz / 2
    top = (x, y, -z)
    b = [(-x, -y, -z), (x, -y, -z), (x, -y, z), (-x, -y, z)]
    return [[b[3], b[2], b[1], b[0]], [b[0], b[1], top], [b[1], b[2], top], [b[2], b[3], top], [b[3], b[0], top]]


def cyl_faces(h, d, seg=12, axis="X"):
    """Roblox silindiri: ekseni parçanın X ekseni (Size.X = boy)."""
    r = d / 2
    F = []
    pts = [(math.cos(i / seg * 2 * math.pi) * r, math.sin(i / seg * 2 * math.pi) * r) for i in range(seg)]
    for i in range(seg):
        a, b = pts[i], pts[(i + 1) % seg]
        F.append([(-h / 2, a[0], a[1]), (-h / 2, b[0], b[1]), (h / 2, b[0], b[1]), (h / 2, a[0], a[1])])
    F.append([(h / 2, p[0], p[1]) for p in pts])
    F.append([(-h / 2, p[0], p[1]) for p in reversed(pts)])
    return F


def ball_faces(rx, ry, rz, ws=12, hs=8):
    F = []

    def P(i, j):
        th, ph = j / hs * math.pi, i / ws * 2 * math.pi
        return (rx * math.sin(th) * math.cos(ph), ry * math.cos(th), rz * math.sin(th) * math.sin(ph))
    for j in range(hs):
        for i in range(ws):
            a, b, c, d = P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)
            if j == 0:
                F.append([a, c, d])
            elif j == hs - 1:
                F.append([a, b, d])
            else:
                F.append([a, b, c, d])
    return F


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def crs(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(v):
    m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / m, v[1] / m, v[2] / m)


class Mesh:
    def __init__(self):
        self.pos, self.nrm, self.uv, self.col, self.idx = [], [], [], [], []

    def add_poly(self, pts, color, uv, smooth_center=None):
        """pts: dünya koordinatı (m). Düz gölgeleme; küre için smooth_center verilirse yumuşak normal."""
        if len(pts) < 3:
            return
        n = unit(crs(sub(pts[1], pts[0]), sub(pts[2], pts[0])))
        if n == (0.0, 0.0, 0.0):
            return
        base = len(self.pos)
        for p in pts:
            self.pos.append(p)
            self.nrm.append(unit(sub(p, smooth_center)) if smooth_center else n)
            self.uv.append(uv)
            self.col.append(color)
        for k in range(1, len(pts) - 1):
            # glTF: saat yönünün tersi ön yüz; yüzler dışa bakacak şekilde verildi
            self.idx.extend((base, base + k, base + k + 1))


def xf(P, R, v, s):
    return ((P[0] + R[0] * v[0] + R[1] * v[1] + R[2] * v[2]) / s,
            (P[1] + R[3] * v[0] + R[4] * v[1] + R[5] * v[2]) / s,
            (P[2] + R[6] * v[0] + R[7] * v[1] + R[8] * v[2]) / s)


def outward(faces, center_local=(0, 0, 0)):
    """Her yüzün sarımını, normali yüz merkezinden dışa bakacak şekilde düzelt (dışbükey şekiller)."""
    out = []
    for f in faces:
        n = crs(sub(f[1], f[0]), sub(f[2], f[0]))
        cx = sum(p[0] for p in f) / len(f) - center_local[0]
        cy = sum(p[1] for p in f) / len(f) - center_local[1]
        cz = sum(p[2] for p in f) / len(f) - center_local[2]
        out.append(f if n[0] * cx + n[1] * cy + n[2] * cz >= 0 else list(reversed(f)))
    return out


def material_group(m, transparency):
    if m.endswith("Neon"):
        return "Neon"
    if transparency > 0.02 or m.endswith("ForceField"):
        return "Glass"
    if m.endswith("Glass") or m.endswith("Metal") or m.endswith("DiamondPlate") or m.endswith("Foil"):
        return "Glossy"   # Roblox'ta saydam olmayan cam/metal: opak ama parlak
    return "Opaque"


# ---------------------------------------------------------------- PNG / GLB yazıcı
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

    def add_mesh(self, name, prims):
        """prims: [(Mesh, material index)]"""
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
                "COLOR_0": self.acc(b"".join(struct.pack("<4B", *(max(0, min(255, round(c * 255))) for c in col), 255)
                                             for col in m.col), 5121, n, "VEC4", target=34962, normalized=True),
            }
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


def read_glb(path):
    b = open(path, "rb").read()
    n = struct.unpack_from("<I", b, 12)[0]
    d = json.loads(b[20:20 + n])
    binoff = 20 + n + 8
    return d, b[binoff:binoff + struct.unpack_from("<I", b, 20 + n)[0]]


def glb_prim(d, binb, prim):
    def acc(i):
        a = d["accessors"][i]
        v = d["bufferViews"][a["bufferView"]]
        off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
        fmt = {5126: "f", 5123: "H", 5125: "I", 5121: "B"}[a["componentType"]]
        size = struct.calcsize(fmt)
        stride = v.get("byteStride", size * ncomp)
        return [struct.unpack_from("<%d%s" % (ncomp, fmt), binb, off + i * stride) for i in range(a["count"])]
    pos = acc(prim["attributes"]["POSITION"])
    nrm = acc(prim["attributes"]["NORMAL"]) if "NORMAL" in prim["attributes"] else None
    idx = [i[0] for i in acc(prim["indices"])] if "indices" in prim else list(range(len(pos)))
    return pos, nrm, idx


def quat_from_R(R):
    """R: Roblox satır düzeni 3x3 (sütunlar = sağ, yukarı, arka) -> glTF dörtlü (x, y, z, w)"""
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = R
    tr = m00 + m11 + m22
    if tr > 0:
        s = math.sqrt(tr + 1) * 2
        w, x, y, z = s / 4, (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1 + m00 - m11 - m22) * 2
        w, x, y, z = (m21 - m12) / s, s / 4, (m01 + m10) / s, (m02 + m20) / s
    elif m11 > m22:
        s = math.sqrt(1 + m11 - m00 - m22) * 2
        w, x, y, z = (m02 - m20) / s, (m01 + m10) / s, s / 4, (m12 + m21) / s
    else:
        s = math.sqrt(1 + m22 - m00 - m11) * 2
        w, x, y, z = (m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s, s / 4
    n = math.sqrt(w * w + x * x + y * y + z * z)
    return [x / n, y / n, z / n, w / n]


def look_R(lx, lz):
    """CFrame.lookAt(p, p + look) dönüşü (look yatay): -Z = look, Y yukarı."""
    m = math.hypot(lx, lz) or 1.0
    fx, fz = lx / m, lz / m
    # right = forward x up = (fx,0,fz) x (0,1,0) = (-fz, 0, fx); back = -forward
    rx, rz = -fz, fx
    return [rx, 0, -fx, 0, 1, 0, rz, 0, -fz]


def export_lights(lua, approaches, S):
    """SOLARA_Lights.glb: oyundaki 3D sokak lambaları (StreetLights.glb, KMB3D, CC-BY-4.0) ve trafik ışıkları
    (SOLARA_TrafficLights.glb, Kenney, CC0), oyunun koyduğu yerlerde. Her model tipi bir kez saklanır, her lamba /
    ışık direği o modeli kullanan bir düğümdür (Godot'ta aynı ağı paylaşırlar)."""
    g = lua.globals()
    sld = lua.eval("function() return require(GETSERVICE('ServerScriptService').WorldGen.StreetLightData) end")()
    tld = lua.eval("function() return require(GETSERVICE('ReplicatedStorage').Shared.TrafficLightData) end")()
    every = lua.eval("function() return require(GETSERVICE('ReplicatedStorage').Shared.Config).World.LampLightEvery end")()
    LAMP_SPM = 3.5   # StreetLights.STUDS_PER_METRE
    glb = GLB()

    def mat(name, rgb, metal=0.0, rough=0.8, emissive=None):
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [rgb[0], rgb[1], rgb[2], 1.0],
                                                     "metallicFactor": metal, "roughnessFactor": rough}}
        if emissive:
            m["emissiveFactor"] = emissive
        glb.materials.append(m)
        return len(glb.materials) - 1

    def srgb_lin(c):
        return ((c / 255) / 12.92) if c / 255 <= 0.04045 else (((c / 255) + 0.055) / 1.055) ** 2.4

    def lin3(r, gg, b):
        return [srgb_lin(r), srgb_lin(gg), srgb_lin(b)]

    def add_raw_mesh(name, prims):
        """prims: [(pos list, nrm list, idx list, material)] — kaynak modelin kendi birimi"""
        gp = []
        for pos, nrm, idx, m in prims:
            n = len(pos)
            mn = [min(p[i] for p in pos) for i in range(3)]
            mx = [max(p[i] for p in pos) for i in range(3)]
            attrs = {"POSITION": glb.acc(b"".join(struct.pack("<3f", *p) for p in pos), 5126, n, "VEC3", mn, mx, 34962)}
            if nrm:
                attrs["NORMAL"] = glb.acc(b"".join(struct.pack("<3f", *v) for v in nrm), 5126, n, "VEC3", target=34962)
            fmt, ct = ("H", 5123) if n < 65536 else ("I", 5125)
            ind = glb.acc(struct.pack("<%d%s" % (len(idx), fmt), *idx), ct, len(idx), "SCALAR", target=34963)
            gp.append({"attributes": attrs, "indices": ind, "material": m})
        glb.meshes.append({"name": name, "primitives": gp})
        return len(glb.meshes) - 1

    # --- sokak lambası modelleri: direk + baş tek ağda (2 yüzey); köken direğin tabanı (Offset geri alınır)
    sd, sb = read_glb("assets/streetlights/StreetLights.glb")
    pole_m = mat("StreetLight_Pole", lin3(52, 54, 58), 0.6, 0.45)         # StreetLights.POLE_COLOR, Metal
    head_m = mat("StreetLight_Lamp", lin3(170, 170, 160), 0.0, 0.5)       # LAMP_OFF (Godot'ta gece yakılır)
    lamp_mesh = {}
    for node in sd["nodes"]:
        key, role = node["name"].split("_")[1], node["name"].split("_")[2]
        off = sld[key].Offset if sld[key] is not None else 0.0
        pos, nrm, idx = glb_prim(sd, sb, sd["meshes"][node["mesh"]]["primitives"][0])
        pos = [(p[0] - off, p[1], p[2]) for p in pos]
        lamp_mesh.setdefault(key, {})[role] = (pos, nrm, idx, pole_m if role == "Pole" else head_m)
    lamp_mi = {k: add_raw_mesh("StreetLight_" + k, [v["Pole"], v["Lamp"]]) for k, v in lamp_mesh.items()}
    lamps_nodes, lamp_json = [], []
    for i, l in enumerate(g.LAMPS.values()):
        cf = l.CF
        R = [cf.R[k] for k in range(1, 10)]
        key = l.Style if l.Style in lamp_mi else "Arm"
        glb.nodes.append({"name": "Lamp_%d_%s" % (i + 1, key), "mesh": lamp_mi[key],
                          "translation": [cf.P.X / S, cf.P.Y / S, cf.P.Z / S], "rotation": quat_from_R(R),
                          "scale": [LAMP_SPM / S] * 3})
        lamps_nodes.append(len(glb.nodes) - 1)
        d = sld[key]
        c = [(d.LampMin[k] + d.LampMax[k]) / 2 * LAMP_SPM for k in (1, 2, 3)]
        wp = xf((cf.P.X, cf.P.Y, cf.P.Z), R, c, S)
        lamp_json.append(dict(style=key, base=[cf.P.X / S, cf.P.Y / S, cf.P.Z / S], yaw_deg=round(math.degrees(math.atan2(-R[2], R[8])), 2),
                              light=[round(v, 3) for v in wp], has_light=(l.Index % every == 0)))
    # --- trafik ışıkları: tip başına gövde ağı (direk, kutu, ayrıntılar) + ayrı camlar (Red/Yellow/Green) + B'de lamba
    td, tb = read_glb("assets/trafficlights/SOLARA_TrafficLights.glb")
    spu = tld.StudsPerUnit
    kinds = {}
    for root in td["scenes"][0]["nodes"]:
        kn = td["nodes"][root]
        kind = kn["name"][-1]
        body, parts = [], {}
        for ci in kn["children"]:
            nd = td["nodes"][ci]
            _, _, role, hexc = nd["name"].split("_")
            t = nd.get("translation", [0, 0, 0])
            pos, nrm, idx = glb_prim(td, tb, td["meshes"][nd["mesh"]]["primitives"][0])
            pos = [(p[0] + t[0], p[1] + t[1], p[2] + t[2]) for p in pos]
            rgb = lin3(int(hexc[0:2], 16), int(hexc[2:4], 16), int(hexc[4:6], 16))
            if role in ("Red", "Yellow", "Green", "Lamp"):
                m = mat("TL_%s_%s_off" % (kind, role), rgb, 0.0, 0.3)
                parts[role] = add_raw_mesh("TL_%s_%s" % (kind, role), [(pos, nrm, idx, m)])
            else:
                body.append((pos, nrm, idx, mat("TL_%s_%s_%s" % (kind, role, hexc), rgb, 0.6 if role == "Pole" else 0.0,
                                                    0.45 if role == "Pole" else 0.7)))
        kinds[kind] = (add_raw_mesh("TL_%s_Body" % kind, body), parts)
    tl_nodes, tl_json = [], []
    base_y = None
    for i, a in enumerate(approaches):
        kind = "C" if a.Wide else ("B" if a.Hash % 3 == 0 else "A")
        if kind not in kinds:
            kind = "A"
        body, parts = kinds[kind]
        R = look_R(a.LX, a.LZ)
        kids = []
        glb.nodes.append({"name": "Body", "mesh": body})
        kids.append(len(glb.nodes) - 1)
        for role, mi in parts.items():
            glb.nodes.append({"name": role, "mesh": mi})
            kids.append(len(glb.nodes) - 1)
        name = "TrafficLight_%d_%d_%d_%s" % (a.Node, a.Edge, a.From, kind)
        glb.nodes.append({"name": name, "children": kids, "translation": [a.X / S, a.Y / S, a.Z / S],
                          "rotation": quat_from_R(R), "scale": [spu / S] * 3})
        tl_nodes.append(len(glb.nodes) - 1)
        tl_json.append(dict(name=name, kind=kind, node=a.Node, edge=a.Edge, phase=a.Phase,
                            pos=[a.X / S, a.Y / S, a.Z / S], look=[a.LX, a.LZ]))
    glb.nodes.append({"name": "StreetLights", "children": lamps_nodes})
    sl_root = len(glb.nodes) - 1
    glb.nodes.append({"name": "TrafficLights", "children": tl_nodes})
    tl_root = len(glb.nodes) - 1
    glb.nodes.append({"name": "SOLARA_Lights", "children": [sl_root, tl_root]})
    glb.save(os.path.join(OUT, "SOLARA_Lights.glb"), [len(glb.nodes) - 1], {"units": "meters"})
    with open(os.path.join(OUT, "SOLARA_Lights.json"), "w", encoding="utf-8") as f:
        json.dump(dict(units="meters", note="Trafik ışığı durumu: oyundaki TrafficGraph.SignalState (node, phase, saat). "
                       "Lambalardan has_light=true olanlar oyunda gece ışık verir.", street_lights=lamp_json,
                       traffic_lights=tl_json), f, ensure_ascii=False, separators=(",", ":"))
    print("Işıklar: %d sokak lambası (%s), %d trafik ışığı direği (%s), %.1f MB" % (
        len(lamp_json), ", ".join("%s %d" % (k, sum(1 for x in lamp_json if x["style"] == k)) for k in sorted(lamp_mi)),
        len(tl_json), ", ".join("%s %d" % (k, sum(1 for x in tl_json if x["kind"] == k)) for k in sorted(kinds)),
        os.path.getsize(os.path.join(OUT, "SOLARA_Lights.glb")) / 1e6))


def export_graphs(lua, S):
    """NPC'ler için: yaya kaldırım grafiği + bina kapıları (PedGraph, Entrances) ve trafik şerit grafiği
    (TrafficGraph) — oyundaki AmbientController ile aynı kurulum."""
    g = lua.eval("""function()
      local RS = GETSERVICE('ReplicatedStorage')
      local MD = require(RS.Shared.MapDefinitions)
      local TG = require(RS.Shared.Ambient.TrafficGraph)
      local PG = require(RS.Shared.Ambient.PedGraph)
      local EN = require(RS.Shared.Ambient.Entrances)
      local CFG = require(RS.Modules.AmbientConfig)
      local data = MD.GetData()
      local tg = TG.Build(data, CFG.Traffic, {})
      local pg = PG.Build(data, tg)
      pg.Entrances = EN.Build(data, pg, PG, tg, {})
      return tg, pg
    end""")
    tg, pg = g()
    approaches = lua.eval("""function(graph)
      -- SignalRenderer.Init ile aynı: her ışıklı kavşakta, giren şerit grubunun kaldırım tarafı, durma çizgisi hizası
      local out = {}
      local top = require(GETSERVICE('ReplicatedStorage').Shared.MapDefinitions).GetData().Meta.BlockTop or 0.8
      for _, node in pairs(graph.Nodes) do
        if node.Control == "Signal" then
          local seen = {}
          for _, lane in ipairs(node.InLanes) do
            local group = lane.Group
            if not seen[group] then
              seen[group] = true
              local curb = group[#group]
              local t = curb.StopS / math.max(curb.Length, 0.1)
              local x = curb.X0 + (curb.X1 - curb.X0) * t + curb.RX * (curb.LaneWidth / 2 + 2.5)
              local z = curb.Z0 + (curb.Z1 - curb.Z0) * t + curb.RZ * (curb.LaneWidth / 2 + 2.5)
              local y = top
              if curb.Y1 > 2 then y = curb.Y1 end
              out[#out + 1] = { Node = node.Id, Edge = lane.Edge, From = lane.From, Phase = node.ArmPhase[lane.Edge] or 1,
                X = x, Y = y, Z = z, LX = -curb.UX, LZ = -curb.UZ, Wide = #group >= 2,
                Hash = math.floor(math.abs(x) * 7 + math.abs(z) * 13) }
            end
          end
        end
      end
      return out
    end""")(tg)
    export_lights(lua, list(approaches.values()), S)

    def r(x):
        return round(x / S, 3)
    ped_nodes = [dict(id=n.Id, pos=[r(n.X), r(n.Y), r(n.Z)], door=(n.Door is not None), comp=n.Comp) for n in pg.Nodes.values()]
    ped_links = [dict(id=l.Id, a=l.A.Id, b=l.B.Id, length=r(l.Length), crossing=bool(l.Crossing),
                      node=(l.Node if isinstance(l.Node, (int, float)) else (l.Node.Id if l.Node is not None else None)),
                      arm_phase=l.ArmPhase, door=bool(l.Door)) for l in pg.Links.values()]
    doors = [dict(id=e.Id, lot=e.LotId, use=e.Use, poi=e.Poi, pos=[r(e.X), r(e.Y), r(e.Z)], normal=[e.NX, e.NZ],
                  width=r(e.Width), height=r(e.Height), node=e.Node.Id, walk=e.Walk.Id) for e in pg.Entrances.List.values()]
    lanes = [dict(id=l.Id, edge=l.Edge, kind=l.Kind, from_node=l.From, to_node=l.To, index=l.Index, count=l.Count,
                  p0=[r(l.X0), r(l.Y0), r(l.Z0)], p1=[r(l.X1), r(l.Y1), r(l.Z1)], width=r(l.LaneWidth), speed=l.Speed,
                  stop_at=r(l.StopS) if l.StopS is not None else None) for l in tg.Lanes.values()]
    conns = []
    for c in tg.Connectors.values():
        pts = [[r(c.PX[i]), r(c.PY[i]), r(c.PZ[i])] for i in range(1, len(c.PX) + 1)]
        conns.append(dict(id=c.Id, from_lane=c.From.Id, to_lane=c.To.Id, node=c.Node, turn=c.Turn, points=pts,
                          max_speed=c.MaxSpeed, phase=c.Phase))
    tnodes = [dict(id=n.Id, pos=[r(n.X), r(n.Y), r(n.Z)], control=n.Control) for n in tg.Nodes.values()]
    out = dict(units="meters", note="Hızlar oyundaki gibi stud/sn; konumlar metre.", ped_nodes=ped_nodes, ped_links=ped_links,
               doors=doors, traffic_nodes=tnodes, lanes=lanes, connectors=conns)
    with open(os.path.join(OUT, "SOLARA_NPC_Graphs.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("NPC grafikleri: %d kaldırım düğümü, %d bağlantı, %d kapı, %d şerit, %d kavşak bağlantısı" % (
        len(ped_nodes), len(ped_links), len(doors), len(lanes), len(conns)))


def main():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(roblox_mock.MOCK + ENV)
    res = run_world(lua)
    errs = list(res.Errors.values()) if res.Errors else []
    print("WorldBuilder: %d parça, %d hata" % (res.PartCount, len(errs)))
    for e in errs:
        print("  HATA", e)
    parts, lights, signs, terrain, tcol = collect(lua)
    print("kaydedilen: %d parça, %d ışık, %d tabela, %d arazi doldurma" % (len(parts), len(lights), len(signs), len(terrain)))
    os.makedirs(OUT, exist_ok=True)
    S = STUDS_PER_M
    meta = lua.eval("function() return require(GETSERVICE('ReplicatedStorage').Shared.MapDefinitions).GetData().Meta end")()
    ground_m = (meta.RoadTop + 0.35) / S

    # palet
    colors = {}

    def cidx(c):
        k = tuple(round(x * 255) for x in c)
        if k not in colors:
            colors[k] = len(colors)
        return colors[k]
    items = []   # (tile key, group, faces in world m, color, smooth center)
    skipped = 0
    for p in parts:
        if p["T"] >= 0.98:
            skipped += 1
            continue
        sx, sy, sz = p["S"]
        if p["kind"] == "Box":
            faces = box_faces(sx, sy, sz)
        elif p["kind"] == "Wedge":
            faces = outward(wedge_faces(sx, sy, sz), (0, -sy / 6, sz / 6))
        elif p["kind"] == "CornerWedge":
            faces = outward(corner_wedge_faces(sx, sy, sz), (sx / 4, -sy / 4, -sz / 4))
        elif p["kind"] == "Cyl":
            dd = min(sy, sz)
            seg = 6 if dd < 1.2 else (8 if dd < 5 or p["M"].endswith("Grass") else (12 if dd < 16 else 16))   # ağaç taçları: 8
            faces = outward(cyl_faces(sx, min(sy, sz), seg))
        else:
            d = min(sx, sy, sz)
            faces = ball_faces(d / 2, d / 2, d / 2, 8 if d < 20 else 12, 5 if d < 20 else 7)
        wf = [[xf(p["P"], p["R"], v, S) for v in f] for f in faces]
        # yere değen/altında kalan aşağı bakan yüzler hiç görünmez: atla
        wf = [f for f in wf if not (sum(v[1] for v in f) / len(f) <= ground_m and
                                    unit(crs(sub(f[1], f[0]), sub(f[2], f[0])))[1] < -0.95)]
        top = p["path"].split("/")[1] if "/" in p["path"] else p["path"]
        STATS[(top, p["kind"])] = STATS.get((top, p["kind"]), 0) + sum(len(f) - 2 for f in wf)
        grp = material_group(p["M"], p["T"])
        items.append((p["P"], grp, wf, p["C"], (p["P"][0] / S, p["P"][1] / S, p["P"][2] / S) if p["kind"] == "Ball" else None, p["T"]))
        cidx(p["C"])
    # arazi: su yüzeyi (üst yüz), yatak/kum/çamur kutuları, tepeler (yarım küre üstü)
    water_col = (36 / 255, 120 / 255, 150 / 255)
    cidx(water_col)
    for t in terrain:
        m = t["M"]
        if t["kind"] == "Block":
            (cx, cy, cz), (sx, sy, sz) = t["P"], t["S"]
            if m.endswith("Water"):
                top = cy + sy / 2
                q = [(cx - sx / 2, top, cz - sz / 2), (cx - sx / 2, top, cz + sz / 2), (cx + sx / 2, top, cz + sz / 2), (cx + sx / 2, top, cz - sz / 2)]
                items.append(((cx, top, cz), "Water", [[(v[0] / S, v[1] / S, v[2] / S) for v in q]], water_col, None, 0.45))
            else:
                col = tcol.get(m, (0.5, 0.45, 0.35))
                cidx(col)
                faces = box_faces(sx, sy, sz)
                items.append(((cx, cy, cz), "Opaque", [[xf((cx, cy, cz), [1, 0, 0, 0, 1, 0, 0, 0, 1], v, S) for v in f] for f in faces], col, None, 0))
        elif t["kind"] == "Ball":
            col = tcol.get(m, (0.41, 0.57, 0.32))
            cidx(col)
            (cx, cy, cz), r = t["P"], t["r"]
            faces = ball_faces(r, r, r, 20, 12)
            items.append(((cx, cy, cz), "Opaque", [[((cx + v[0]) / S, (cy + v[1]) / S, (cz + v[2]) / S) for v in f] for f in faces],
                          col, (cx / S, cy / S, cz / S), 0))

    for k, v in sorted(STATS.items(), key=lambda kv: -kv[1])[:14]:
        print("  üçgen", k, v)
    # palet dokusu: her renk 4x4 piksel
    ncol = len(colors)
    per_row = 32
    rows = (ncol + per_row - 1) // per_row
    W, H = per_row * 4, max(4, 1 << max(2, math.ceil(math.log2(max(1, rows) * 4))))
    rgba = bytearray(W * H * 4)
    uvs = {}
    for k, i in colors.items():
        cx0, cy0 = (i % per_row) * 4, (i // per_row) * 4
        for yy in range(cy0, cy0 + 4):
            for xx in range(cx0, cx0 + 4):
                o = (yy * W + xx) * 4
                rgba[o:o + 4] = bytes((k[0], k[1], k[2], 255))
        uvs[k] = ((cx0 + 2) / W, (cy0 + 2) / H)

    glb = GLB()
    glb.samplers.append({"magFilter": 9728, "minFilter": 9728, "wrapS": 33071, "wrapT": 33071})
    glb.images.append({"bufferView": glb.view(png(W, H, rgba)), "mimeType": "image/png", "name": "SOLARA_palette"})
    glb.textures.append({"sampler": 0, "source": 0})
    MAT = {
        "Opaque": {"name": "SOLARA_Opaque", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.85}},
        "Neon": {"name": "SOLARA_Neon", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.0, "roughnessFactor": 0.6},
                 "emissiveTexture": {"index": 0}, "emissiveFactor": [1, 1, 1]},
        "Glossy": {"name": "SOLARA_Glossy", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0.35, "roughnessFactor": 0.22}},
        "Glass": {"name": "SOLARA_Glass", "alphaMode": "BLEND", "doubleSided": True,
                  "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "baseColorFactor": [1, 1, 1, 0.45], "metallicFactor": 0.1, "roughnessFactor": 0.1}},
        "Water": {"name": "SOLARA_Water", "alphaMode": "BLEND", "doubleSided": True,
                  "pbrMetallicRoughness": {"baseColorFactor": [0.14, 0.47, 0.59, 0.72], "metallicFactor": 0.0, "roughnessFactor": 0.08}},
    }
    order = ["Opaque", "Glossy", "Neon", "Glass", "Water"]
    for k in order:
        glb.materials.append(MAT[k])
    tiles = {}
    for P, grp, wf, col, sc, tr in items:
        key = (math.floor(P[0] / TILE), math.floor(P[2] / TILE))
        tile = tiles.setdefault(key, {g: Mesh() for g in order})
        k = tuple(round(x * 255) for x in col)
        uv = uvs.get(k, (0, 0))
        for f in wf:
            tile[grp].add_poly(f, col, uv, sc)
    child_nodes = []
    tri_total = 0
    for key in sorted(tiles):
        prims = [(tiles[key][g], order.index(g)) for g in order]
        tri_total += sum(len(m.idx) // 3 for m, _ in prims)
        # karo düğümü karonun ortasında, köşeler ona göre: Godot'un görünürlük mesafesi ve float hassasiyeti için
        c = ((key[0] + 0.5) * TILE / S, 0.0, (key[1] + 0.5) * TILE / S)
        for m, _ in prims:
            m.pos = [(v[0] - c[0], v[1], v[2] - c[2]) for v in m.pos]
        mi = glb.add_mesh("Tile_%d_%d" % key, prims)
        if mi is None:
            continue
        glb.nodes.append({"name": "Tile_%d_%d" % key, "mesh": mi, "translation": [c[0], c[1], c[2]]})
        child_nodes.append(len(glb.nodes) - 1)
    glb.nodes.append({"name": "SOLARA_Map", "children": child_nodes})
    root = len(glb.nodes) - 1
    glb.save(os.path.join(OUT, "SOLARA_Map.glb"), [root], {"units": "meters", "studsPerMeter": S})
    print("GLB: %d karo, %d üçgen, %d renk, %.1f MB (görünmez %d parça atlandı)" % (
        len(child_nodes), tri_total, ncol, os.path.getsize(os.path.join(OUT, "SOLARA_Map.glb")) / 1e6, skipped))

    # oyun verisi
    data = lua.eval("function() return require(GETSERVICE('ReplicatedStorage').Shared.MapDefinitions) end")()
    D = data.GetData()

    def v3(v):
        return [v.X / S, v.Y / S, v.Z / S]
    nodes = [dict(id=n.Id, pos=v3(n.Position), signal=bool(n.Signal), stop=bool(n.Stop), crosswalk=bool(n.Crosswalk),
                  edges=[int(e) for e in n.Edges.values()]) for n in D.NodeList.values()]
    edges = [dict(id=e.Id, a=e.A, b=e.B, kind=e.Kind, width=e.Width / S, lanes_forward=e.LanesForward,
                  lanes_backward=e.LanesBackward, speed=e.Speed, name=e.Name, sidewalk=bool(e.Sidewalk), bridge=bool(e.Bridge))
             for e in D.EdgeList.values()]
    pois = []
    for p in D.POIs.values():
        pos = p.Position if p.Position is not None else p.Entrance
        pois.append(dict(id=p.Id, type=p.Type, name=p.Name, district=p.District,
                         pos=v3(pos) if pos is not None else None, entrance=v3(p.Entrance) if p.Entrance is not None else None))
    spawns = [dict(pos=v3(s.Position), yaw=s.Yaw, group=s.Group) for s in data.GetSpawns().values()]
    districts = []
    for d in D.Districts.values():
        districts.append(dict(id=d.Id, name=d.Name, type=d.Type,
                              min=[d.Min.X / S, d.Min.Y / S] if d.Min is not None else None,
                              max=[d.Max.X / S, d.Max.Y / S] if d.Max is not None else None))
    lots = [dict(id=l.Id, district=l.District, style=l.Style, use=l.Use, center=v3(l.Center), width=l.Width / S, depth=l.Depth / S,
                 rotation=l.Rotation, height=l.Height / S, poi=l.PoiId) for l in D.Lots.values()]
    out = dict(units="meters", studsPerMeter=S, nodes=nodes, edges=edges, pois=pois, spawns=spawns, districts=districts,
               lots=lots, lights=lights, signs=signs)
    with open(os.path.join(OUT, "SOLARA_Map.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("JSON: %d düğüm, %d yol, %d POI, %d doğma, %d bölge, %d parsel, %d ışık, %d tabela" % (
        len(nodes), len(edges), len(pois), len(spawns), len(districts), len(lots), len(lights), len(signs)))
    export_graphs(lua, S)
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
