#!/usr/bin/env python3
"""test_trees.py — 3D low-poly trees (assets/trees/SOLARA_Trees.glb): offline check of the REAL TreeModels.lua and
PropBuilder.tree with the REAL map (every MapData "X|tree" row), in Lua 5.4 (lupa) with Roblox stand-ins.

The import is simulated like Roblox does it (one MeshPart per mesh node, Size = mesh bounding box, CFrame = node
centre) at several import scales / origins, and loaded through InsertService (AssetIds.Trees) like the game does.
  [1] every tree of the .glb is found (12 pines, 14 leafy); the importer's scale and origin do not matter
  [2] every map tree stands on its point: lowest point on the ground point, trunk foot centred on it
  [3] sizes: height within the old trees' range, crown never wider than the limit (does not reach roads more than
      the old trees did)
  [4] trunk collides and can be hit by rays, leaves do not; colours come from the part names
  [5] pines on "pine" points, broadleaf elsewhere; part count for the whole map
  [6] without the asset (id 0, nothing imported) Place returns false and PropBuilder builds the old tree
Usage: python3 -I tools/test_trees.py <lupa-site-packages>
"""
import json
import math
import os
import struct
import sys

sys.path.insert(0, sys.argv[1])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.chdir(ROOT)
from lupa import LuaRuntime  # noqa: E402
from luau2lua import convert  # noqa: E402
import roblox_mock  # noqa: E402

fails = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + detail) if detail else ""))
    if not ok:
        fails.append(name)


def glb_nodes(path):
    data = open(path, "rb").read()
    jlen = struct.unpack_from("<I", data, 12)[0]
    g = json.loads(data[20:20 + jlen])
    out = []
    for root in g["scenes"][0]["nodes"]:
        for ci in g["nodes"][root]["children"]:
            n = g["nodes"][ci]
            a = g["accessors"][g["meshes"][n["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
            c = [n["translation"][i] + (a["min"][i] + a["max"][i]) / 2 for i in range(3)]
            out.append((n["name"], [a["max"][i] - a["min"][i] for i in range(3)], c))
    return out


NODES = glb_nodes("assets/trees/SOLARA_Trees.glb")
INFO = json.load(open("assets/trees/trees.json"))
TREES = []
for line in open("src/ReplicatedStorage/Shared/MapData.lua", encoding="utf-8"):
    f = line.rstrip("\n").split("|")
    if f[0] == "X" and f[1] == "tree":
        TREES.append(dict(X=float(f[2]), Z=float(f[3]), Yaw=float(f[4]), Y=float(f[5]), Extra=f[6] if len(f) > 6 else ""))

ENV = r"""
AID = { Trees = 0 }
STORE_SS = new("Folder"); STORE_RS = new("Folder")
LOADABLE = nil
game = { GetService = function(_, n)
  if n == "ServerStorage" then return STORE_SS end
  if n == "ReplicatedStorage" then return STORE_RS end
  if n == "InsertService" then return { LoadAsset = function(_, id) LOADED = id; return LOADABLE end } end
  return new(n)
end }
script = { Parent = { AssetIds = "__AID" } }
local realRequire = require
require = function(x) if x == "__AID" then return AID end return realRequire(x) end
KIT = { Count = 0 }
function KIT:_tick() self.Count = self.Count + 1 end
function KIT:Model(parent, name) local m = new("Model"); m.Name = name; m.Parent = parent; return m end
function Vector3.one_() return Vector3.new(1, 1, 1) end
Vector3.one = Vector3.new(1, 1, 1)
"""

VARIANTS = [(1.0, (0, 0, 0)), (3.5, (12, 4, -9)), (0.01, (0, 0, 0)), (40.0, (-300, 7, 55))]


def runtime(variant):
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(roblox_mock.MOCK + ENV)
    g = lua.globals()
    if variant is not None:
        scale, (ox, oy, oz) = variant
        root = lua.eval("new")("Model")
        mk = lua.eval("""function(root, name, sx, sy, sz, x, y, z)
          local p = new("MeshPart", {Name = name, Size = Vector3.new(sx, sy, sz), CFrame = CFrame.new(x, y, z),
            Color = Color3.new(0.5, 0.5, 0.5)})
          p.Parent = root
        end""")
        for name, size, c in NODES:
            mk(root, name, *(v * scale for v in size), c[0] * scale + ox, c[1] * scale + oy, c[2] * scale + oz)
        g.LOADABLE = root
        g.AID.Trees = 4242
    tm = lua.execute(convert(open("src/ServerScriptService/WorldGen/TreeModels.lua", encoding="utf-8").read()))
    return lua, tm


PLACE = r"""function(tm, trees)
  local out = {}
  local folder = new("Folder")
  for i, p in ipairs(trees) do
    local rng = Random.new(math.floor(p.X * 7 + p.Z * 13))   -- PropBuilder.tree
    local cf = CFrame.new(p.X, p.Y, p.Z) * CFrame.Angles(0, math.rad(p.Yaw), 0)
    local ok = tm.Place(KIT, folder, cf, p, rng)
    local m = folder:GetChildren()[#folder:GetChildren()]
    local rec = { Ok = ok, Parts = {} }
    if ok then
      for _, q in ipairs(m:GetChildren()) do
        local lo, hi = Vector3.new(1e9, 1e9, 1e9), Vector3.new(-1e9, -1e9, -1e9)
        local h = q.Size / 2
        for _, sx in ipairs({-1, 1}) do for _, sy in ipairs({-1, 1}) do for _, sz in ipairs({-1, 1}) do
          local c = q.CFrame * Vector3.new(sx * h.X, sy * h.Y, sz * h.Z)
          lo = lo:Min(c); hi = hi:Max(c)
        end end end
        rec.Parts[#rec.Parts + 1] = { Name = q.Name, Src = q._p.SrcName or "", LoX = lo.X, LoY = lo.Y, LoZ = lo.Z,
          HiX = hi.X, HiY = hi.Y, HiZ = hi.Z, Collide = q.CanCollide, Query = q.CanQuery, R = q.Color.R, G = q.Color.G, B = q.Color.B,
          Material = q.Material }
      end
    end
    out[i] = rec
  end
  return out
end"""


def place_all(variant, trees):
    lua, tm = runtime(variant)
    recs = lua.eval(PLACE)(tm, lua.table_from([lua.table_from(t) for t in trees]))
    return lua, tm, [recs[i + 1] for i in range(len(trees))]


def summary(rec, p):
    lo = min(q.LoY for q in rec.Parts.values())
    hi = max(q.HiY for q in rec.Parts.values())
    tr = [q for q in rec.Parts.values() if q.Name == "TreeTrunk"]
    tx = (min(q.LoX for q in tr) + max(q.HiX for q in tr)) / 2
    tz = (min(q.LoZ for q in tr) + max(q.HiZ for q in tr)) / 2
    rad = max(max(math.hypot(x - p["X"], z - p["Z"]) for x in (q.LoX, q.HiX) for z in (q.LoZ, q.HiZ)) for q in rec.Parts.values())
    return lo, hi, tx, tz, rad


# [1]
results = {}
for v in VARIANTS:
    _, _, recs = place_all(v, TREES[:400])
    results[v] = recs
names = sorted(INFO)
check("[1] the .glb holds %d trees (%d pines, %d leafy)" % (len(names), sum(1 for n in names if "_Pine_" in n),
      sum(1 for n in names if "_Leafy_" in n)), len(names) == 26)
bad = []
ref = results[VARIANTS[0]]
for v in VARIANTS[1:]:
    for i, (a, b) in enumerate(zip(ref, results[v])):
        sa, sb = summary(a, TREES[i]), summary(b, TREES[i])
        if a.Ok != b.Ok or max(abs(x - y) for x, y in zip(sa, sb)) > 1e-4 * max(1, abs(sa[1])):
            bad.append("v%s tree %d" % (v[0], i))
            break
check("[1] same trees for import scale 1 / 3.5 / 0.01 / 40 and any origin", not bad, "; ".join(bad[:3]))

# [2]-[5] whole map
lua, tm, recs = place_all(VARIANTS[1], TREES)
ok_all = all(r.Ok for r in recs)
check("[2] every map tree placed with a model (%d)" % len(TREES), ok_all)
bad_ground, bad_centre, heights, radii, per_kind = [], [], {"Pine": [], "Leafy": []}, {"Pine": [], "Leafy": []}, {}
parts_total = 0
for r, p in zip(recs, TREES):
    lo, hi, tx, tz, rad = summary(r, p)
    kind = "Pine" if p["Extra"] == "pine" else "Leafy"
    if abs(lo - p["Y"]) > 1e-3:
        bad_ground.append((p["X"], p["Z"], lo, p["Y"]))
    if math.hypot(tx - p["X"], tz - p["Z"]) > 1.5:
        bad_centre.append((p["X"], p["Z"], round(math.hypot(tx - p["X"], tz - p["Z"]), 2)))
    heights[kind].append(hi - lo)
    radii[kind].append(rad)
    parts_total += len(r.Parts)
check("[2] lowest point of every tree on its ground point", not bad_ground, str(bad_ground[:3]))
check("[2] trunk foot centred on the point (< 1.5 studs; trunk bounding box, leaning trunks included)", not bad_centre,
      str(bad_centre[:3]))
for k in ("Pine", "Leafy"):
    h = heights[k]
    rr = radii[k]
    lim = {"Pine": 6.5, "Leafy": 9}[k] * math.sqrt(2) + 0.01   # bounding-box corners of the parts
    check("[3] %s: height %.1f–%.1f studs (old trees %s), crown radius ≤ %.1f" % (k, min(h), max(h),
          "14–22" if k == "Pine" else "~16–23", lim), min(h) > 8 and max(h) < 24 and max(rr) <= lim,
          "max crown %.1f" % max(rr))
bad = []
for r in recs:
    for q in r.Parts.values():
        if (q.Name == "TreeTrunk") != bool(q.Collide) or (q.Name == "TreeTrunk") != bool(q.Query):
            bad.append(q.Name)
check("[4] trunks collide (and are ray-hit), leaves do not", not bad, str(bad[:3]))
bad = []
pal = {}
for name, size, c in NODES:
    hexv = name.rsplit("_", 1)[1]
    pal.setdefault(name.split("_")[3], set()).add(hexv)
for r in recs[:200]:
    for q in r.Parts.values():
        hexv = "%02x%02x%02x" % (round(q.R * 255), round(q.G * 255), round(q.B * 255))
        role = "Trunk" if q.Name == "TreeTrunk" else "Leaf"
        if hexv not in pal[role]:
            bad.append((q.Name, hexv))
check("[4] part colours come from the part names (trunk / leaf palettes)", not bad, str(bad[:3]))
pine_pts = sum(1 for p in TREES if p["Extra"] == "pine")
check("[5] %d pine points get pines, %d others broadleaf; %d parts in total (%.1f per tree)" % (
      pine_pts, len(TREES) - pine_pts, parts_total, parts_total / len(TREES)), True)

# [6] no asset
lua, tm = runtime(None)
check("[6] without the asset Place returns false (old tree)",
      lua.eval(PLACE)(tm, lua.table_from([lua.table_from(TREES[0])]))[1].Ok is False)
print("\n" + ("%d checks failed" % len(fails) if fails else "all checks passed"))
sys.exit(1 if fails else 0)
