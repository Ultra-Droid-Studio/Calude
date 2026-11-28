# SOLARA → Godot dışa aktarma

Durum: **araç hazır, harita ve NPC verisi çıkarıldı; Godot'ta DENENMEDİ** (Godot bu ortamda yok). Harita three.js
ile bilgisayarda çizdirilip görsel olarak kontrol edildi.

## Komut
`python3 -I tools/godot_export/export_map.py <lupa-site-packages> <çıktı-klasörü>`

## Ne yapar
* Oyunun GERÇEK harita kodunu (`WorldBuilder.Build`: LandBuilder, RoadBuilder, BuildingBuilder, CityDressing,
  PropBuilder) Luau → Lua çevirisiyle (`tools/luau2lua.py`) Roblox taklitleri (`tools/roblox_mock.py`) içinde çalıştırır.
  `src/` klasör yapısı Roblox nesne ağacına çevrilir, `require(script.Parent.X)` gerçek dosyayı yükler.
* Oluşan 36 407 parça (kutu, kama, silindir, top) ve Terrain doldurmaları (su yüzeyi, deniz yatağı, tepeler)
  üçgen ağına çevrilir. Görünmez parçalar ve yere değen alt yüzler atlanır.
* `SOLARA_Map.glb`: metre (3.15 stud = 1 m), 256 stud'luk karolar (her karo kendi merkezinde), 5 malzeme
  (Opak, Parlak, Neon, Cam, Su), renkler palet dokusu + köşe rengi. ~830 bin üçgen, 65 MB.
* `SOLARA_Map.json`: yol ağı, POI'ler, doğma noktaları, bölgeler, parseller, ışıklar, tabelalar.
* `SOLARA_Lights.glb` + `.json`: oyundaki 3D sokak lambaları (StreetLights.Place çağrısı kaydedilir: konum, yön,
  bölgeye göre tip; yedek lamba kurulmaz) ve trafik ışıkları (SignalRenderer.Init ile aynı yerleşim: ışıklı kavşakta
  her giriş kolunun kaldırım köşesi, durma çizgisi hizası; tip C/B/A kuralı aynı). Her model tipi bir kez saklanır,
  her direk onu kullanan bir düğümdür. Trafik ışığı camları (Red/Yellow/Green) ayrı düğüm.
  Not: direk yüksekliği BlockTop (oyunda ışınla zemine oturtuluyor).
* `SOLARA_NPC_Graphs.json`: AmbientController ile aynı kurulum: TrafficGraph (şerit + kavşak bağlantıları),
  PedGraph (kaldırım grafiği) ve Entrances (bina kapıları).

## luau2lua.py eklemeleri (yalnızca çevrimdışı araç; oyun kodu değişmedi)
* `continue` → `goto __continue_N` + döngü sonunda etiket (gerçek belirteçlerle blok takibi).
* `:: { T }` tür dönüşümleri.
* Genel yineleme: `for _, x in f(a, b) do` → çalışma anında karar veren `__iter` (tablo ise pairs, değilse yineleyici).
  `f().Alan` ve `f()` için pairs.
Bu değişiklikten sonra tekrar PASS: test_npcchat, test_vehicle_exit, test_hijack, test_trafficlights,
test_streetlights, test_cars, test_navigation, test_map_view, test_crash, test_peds, test_city_facades.
