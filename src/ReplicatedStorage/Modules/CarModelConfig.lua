-- CarModelConfig: oyundaki tüm otomobillerin 3D modelleri (oyuncunun sürdükleri de, NPC trafiği de).
-- Kaynak: kullanıcının verdiği "LowPoly_Cars_01" paketinden 8 araba (tools/lowpoly_cars_convert.py; görünüm AYNEN:
-- aynı üçgenler, aynı palet renkleri) + polis arabası Patrulla (önceki paket cosmo-art "Low Poly Cars"; yeni pakette
-- polis yok). Tek dosya: assets/cars/SOLARA_Cars.glb.
-- Akış (Studio gerekmez): Open Cloud ile Model olarak yüklenir (numarası WorldGen/AssetIds.Cars) → sunucu açılışta
-- ModelAssetService ile indirip ReplicatedStorage.VehicleModels.<Ad> modellerini kurar. (Studio'da elle içe aktarılıp
-- ReplicatedStorage.VehicleModels'a konursa o kullanılır.) Model yoksa araçlar eski kutu görünümle çalışır.
--
-- Parça adları: <Ad>_<Rol>_<rrggbb> (renk adın içinde; oyun parçayı kendisi boyar), tekerlekler
-- <Ad>_Wheel_<FL|FR|RL|RR>_<Tire|Rim>_<rrggbb> (döner). Sadece GÖRÜNÜM değişir: fizik (şasi, yaylar, fizik
-- tekerleri, çarpışma kabuğu) VehicleDefinitions'tan aynen gelir; model fizikteki dingil mesafesine ölçeklenir.

return {
	Folder = "VehicleModels", -- ReplicatedStorage altında
	Credit = "Araba modelleri: LowPoly Cars 01 paketi; polis arabası: cosmo-art (Low Poly Cars, itch.io); motosikletler: kullanıcının motosiklet paketi",

	-- Dosyadaki tüm modeller (yükleyici bu adlarla parçaları toplar)
	Models = {
		"Coloso", "Cumbre", "Roca", "Lumen", "Centella", "Rafaga", "Bruma", "Carga", "Patrulla",
		-- motosikletler (tools/motorcycles_convert.py; tekerler Wheel_F / Wheel_R, ayar parçası _Ref_)
		"Saeta", "Halcon", "Clasica", "Barro", "Reparto", "Sombra",
	},

	-- VehicleDefinitions kimliği → model(ler). Birden fazlaysa araç doğarken rastgele seçilir. Oyuncunun sürdüğü
	-- araçlar da trafik de buradan.
	ByDefinition = {
		compact_pico = { "Lumen", "Centella" },
		sedan_vela = { "Centella", "Lumen" },
		sports_rayo = { "Rafaga", "Lumen" },
		suv_terra = { "Coloso", "Cumbre", "Bruma" },
		pickup_mesa = { "Roca", "Carga" },
		van_porter = { "Bruma" },
		utility_brisa = { "Carga" },
		bike_sport_veloz = { "Saeta", "Halcon" },
		bike_street_tango = { "Barro", "Clasica" },
		bike_cruiser_dune = { "Sombra" },
		scooter_zip = { "Reparto" },
		bike_standard_ruta = { "Clasica" },
	},

	-- Sadece trafikte (NPC) görülen özel varyantlar: hangi tanımın sürüş ölçüleriyle, hangi olasılıkla
	TrafficVariants = {
		sedan_vela = { { Model = "Patrulla", Chance = 0.12 } },
	},

	-- Boyası değişmeyen modeller (polis siyah-beyazı); diğerlerinde Paint = aracın renk listesinden
	FixedPaint = { Patrulla = true },

	-- Rengi verilmeyen araçlarda (trafik, rastgele doğan araçlar) modelin KENDİ renginin seçilme olasılığı;
	-- kalanında aracın renk listesinden (VehicleDefinitions.Colors) bir renk
	OriginalPaintChance = 0.35,

	-- Paint2 (ikinci gövde tonu: ayna, kenar şeridi): "Darker" = boyanın koyusu, yoksa modelin kendi rengi
	Paint2Rule = { Lumen = "Darker", Carga = "Darker" },

	-- Parça rolü → malzeme ve saydamlık. Renk parçanın adından gelir (Paint/Paint2 hariç).
	-- Işık rolleri araç ışık sistemiyle yanar: Headlight (gece), TailLight (gece + fren), ReverseLight (geri vites),
	-- IndicatorL/IndicatorR (sinyal / dörtlü).
	Roles = {
		Paint = { Material = Enum.Material.SmoothPlastic, Reflectance = 0.06, Shadow = true },
		Paint2 = { Material = Enum.Material.SmoothPlastic, Reflectance = 0.04, Shadow = true },
		Detail = { Material = Enum.Material.SmoothPlastic, Shadow = true },
		Glass = { Material = Enum.Material.Glass, Transparency = 0.25, Reflectance = 0.1 },
		Headlight = { Material = Enum.Material.SmoothPlastic, Light = "Headlight" },
		TailLight = { Material = Enum.Material.SmoothPlastic, Light = "TailLight" },
		ReverseLight = { Material = Enum.Material.SmoothPlastic, Light = "ReverseLight" },
		IndicatorL = { Material = Enum.Material.SmoothPlastic, Light = "IndicatorL" },
		IndicatorR = { Material = Enum.Material.SmoothPlastic, Light = "IndicatorR" },
		SirenRed = { Material = Enum.Material.SmoothPlastic },
		SirenBlue = { Material = Enum.Material.SmoothPlastic },
		Tire = { Material = Enum.Material.SmoothPlastic, Shadow = true },
		Rim = { Material = Enum.Material.Metal },
	},
}
