-- TreeModels: haritadaki ağaçlar için kullanıcının verdiği low-poly ağaç modelleri ("LowPoly_Tree_Collection_01";
-- tools/trees_convert.py → assets/trees/SOLARA_Trees.glb: 12 çam + 14 yapraklı ağaç).
--
-- Akış (Studio gerekmez): .glb Open Cloud ile Model olarak yüklenir (numarası AssetIds.Trees; solara_models.sh) →
-- sunucu dünyayı kurarken InsertService:LoadAsset ile bir kez indirir → ServerStorage.TreeModels. (Studio'da elle
-- içe aktarılıp ServerStorage/ReplicatedStorage.TreeModels'a konursa o kullanılır.) Model yoksa Place false döner ve
-- PropBuilder eski prosedürel ağacı kurar: oyun her durumda çalışır.
--
-- Parça adları: Tree_<Pine|Leafy>_<NN>_<Trunk|Leaf>_<rrggbb>. Renk adın içindedir (içe aktarıcının malzemesine
-- bakılmaz). Kalibrasyon modelin kendisinden: taban = gövde parçalarının ortası (yatayda), en alt nokta (dikeyde);
-- boy = en üst − en alt. İçe aktarıcının ölçeği ve konumu önemli değil; ağaç haritanın istediği boya ölçeklenir.
-- Gövde çarpışır (eski ağaç gibi), yapraklar çarpışmaz.

local ServerStorage = game:GetService("ServerStorage")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local InsertService = game:GetService("InsertService")

local AssetIds = require(script.Parent.AssetIds)

local TreeModels = {}

local FOLDER_NAME = "TreeModels"
local TRUNK_MATERIAL = Enum.Material.Wood
local LEAF_MATERIAL = Enum.Material.SmoothPlastic
-- Haritanın ağaç türü (MapData "X|tree|...|<tür>") → model türü
local KIND_OF = { pine = "Pine" }
local DEFAULT_KIND = "Leafy"
-- Hedef boy (stud): eski prosedürel ağaçlarla aynı aralık (çam 14–22, yapraklı gövde + taç ≈ 16–23)
local HEIGHT = { Pine = { 14, 22 }, Leafy = { 16, 23 } }
-- En geniş taç yarıçapı (stud): eski ağaçlar kadar (çam ~6, yapraklı top ~8.5); geniş taçlı model gerekirse küçülür,
-- yola / binaya taşmasın (harita ağaç noktalarını eski ağaç boyutuna göre yerleştirdi)
local MAX_RADIUS = { Pine = 6.5, Leafy = 9 }

local templates: { [string]: { any } }? = nil
local searched = false

local function corners(part: BasePart, f)
	local h = part.Size / 2
	for _, sx in { -1, 1 } do
		for _, sy in { -1, 1 } do
			for _, sz in { -1, 1 } do
				f(part.CFrame * Vector3.new(sx * h.X, sy * h.Y, sz * h.Z))
			end
		end
	end
end

-- İçe aktarılan ağaçları bul ve ölç (bir kez)
local function loadTemplates()
	if searched then
		return templates
	end
	searched = true
	local folder = ServerStorage:FindFirstChild(FOLDER_NAME) or ReplicatedStorage:FindFirstChild(FOLDER_NAME)
	if not folder and (AssetIds.Trees or 0) > 0 then
		local ok, result = pcall(function()
			return InsertService:LoadAsset(AssetIds.Trees)
		end)
		if ok and result then
			result.Name = FOLDER_NAME
			result.Parent = ServerStorage
			folder = result
		else
			warn("[TreeModels] ağaç modelleri yüklenemedi (asset " .. tostring(AssetIds.Trees) .. "): " .. tostring(result))
		end
	end
	if not folder then
		return nil
	end
	local byTree = {}
	for _, d in folder:GetDescendants() do
		if d:IsA("BasePart") then
			local kind, num, role, hex = string.match(d.Name, "Tree_(%a+)_(%d+)_(%a+)_(%x%x%x%x%x%x)")
			if kind and (role == "Trunk" or role == "Leaf") then
				local key = kind .. "_" .. num
				byTree[key] = byTree[key] or { Kind = kind, Parts = {} }
				table.insert(byTree[key].Parts, { Part = d, Role = role, Color = Color3.fromHex(hex) })
			end
		end
	end
	local result = {}
	for key, t in byTree do
		local lo, hi = Vector3.one * math.huge, -Vector3.one * math.huge
		local tlo, thi = Vector3.one * math.huge, -Vector3.one * math.huge
		local hasTrunk = false
		for _, e in t.Parts do
			corners(e.Part, function(c)
				lo, hi = lo:Min(c), hi:Max(c)
				if e.Role == "Trunk" then
					tlo, thi = tlo:Min(c), thi:Max(c)
				end
			end)
			hasTrunk = hasTrunk or e.Role == "Trunk"
		end
		if not hasTrunk then
			tlo, thi = lo, hi
		end
		local height = hi.Y - lo.Y
		if height > 1e-3 then
			local base = CFrame.new((tlo.X + thi.X) / 2, lo.Y, (tlo.Z + thi.Z) / 2)
			local radius = 0
			for _, e in t.Parts do
				e.Offset = base:ToObjectSpace(e.Part.CFrame)
				corners(e.Part, function(c)
					local l = base:PointToObjectSpace(c)
					radius = math.max(radius, math.sqrt(l.X * l.X + l.Z * l.Z))
				end)
			end
			result[t.Kind] = result[t.Kind] or {}
			table.insert(result[t.Kind], { Key = key, Height = height, Radius = radius, Parts = t.Parts })
		end
	end
	if next(result) == nil then
		warn("[TreeModels] " .. FOLDER_NAME .. " bulundu ama kullanılabilir ağaç yok; eski ağaçlar kullanılacak")
		return nil
	end
	for _, list in result do
		table.sort(list, function(a, b)
			return a.Key < b.Key
		end)
	end
	templates = result
	return templates
end

function TreeModels.Available(): boolean
	return loadTemplates() ~= nil
end

-- Bir ağaç kurar. Şablon yoksa false döner (PropBuilder eski ağacı kurar).
-- cf: ağacın tabanı (zemin), p: harita kaydı (p.Extra = tür: "pine", "oak", ...), rng: konuma bağlı Random
function TreeModels.Place(kit, folder: Instance, cf: CFrame, p, rng: Random): boolean
	local all = loadTemplates()
	if not all then
		return false
	end
	local kind = KIND_OF[p.Extra or ""] or DEFAULT_KIND
	local list = all[kind] or all[DEFAULT_KIND] or all.Pine
	if not list or #list == 0 then
		return false
	end
	local t = list[rng:NextInteger(1, #list)]
	local range = HEIGHT[kind] or HEIGHT.Leafy
	local scale = rng:NextNumber(range[1], range[2]) / t.Height
	scale = math.min(scale, (MAX_RADIUS[kind] or MAX_RADIUS.Leafy) / math.max(t.Radius, 1e-3))
	local base = cf * CFrame.Angles(0, rng:NextNumber(0, 2 * math.pi), 0) -- aynı model yan yana farklı dursun
	local model = kit:Model(folder, "Tree")
	for _, e in t.Parts do
		local part = e.Part:Clone()
		for _, child in part:GetChildren() do
			child:Destroy()
		end
		part.Name = if e.Role == "Trunk" then "TreeTrunk" else "TreeLeaves"
		part.Size = e.Part.Size * scale
		part.CFrame = base * CFrame.new(e.Offset.Position * scale) * e.Offset.Rotation
		part.Color = e.Color
		part.Material = if e.Role == "Trunk" then TRUNK_MATERIAL else LEAF_MATERIAL
		part.Transparency = 0
		part.Anchored = true
		part.CanCollide = e.Role == "Trunk"
		part.CanTouch = false
		part.CanQuery = e.Role == "Trunk"
		part.CastShadow = e.Role == "Leaf"
		part.Parent = model
		kit:_tick()
	end
	return true
end

return TreeModels
