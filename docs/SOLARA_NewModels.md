# Yeni modeller: arabalar, motosikletler, ağaçlar

Durum: **kod ve modeller hazır; çevrimdışı testler PASS; oyunda test EDİLMEDİ.** Modellerin Roblox'a yüklenmesi
gerekiyor (Termux: `bash solara_models.sh`; yeni dosyalar `SOLARA_Cars.glb` ve `SOLARA_Trees.glb`).

## Arabalar (eski 12 araba yerine)
`tools/lowpoly_cars_convert.py`: kullanıcının "LowPoly_Cars_01" paketinden 8 araba. Paketteki binek arabalarda
tekerler gövdeyle tek parça; tekerler bağlı parçalara ayrılarak bulunur (lastik = yere değen yuvarlak koyu parça,
jant = lastiğin dairesi içindeki parçalar). Görünüm aynı: aynı üçgenler, palet renkleri.

| Model | Kaynak | Oyundaki tanım |
|---|---|---|
| Coloso, Cumbre (çerçeveli), Roca (kısa) | 4x4 arazi aracı | suv_terra, pickup_mesa |
| Lumen (spoylerli), Centella | sedan | compact_pico, sedan_vela, sports_rayo |
| Rafaga | kas arabası | sports_rayo |
| Bruma | kombi / SUV | suv_terra, van_porter |
| Carga | yüklü kamyonet | pickup_mesa, utility_brisa |
| Patrulla | polis (önceki paketten; yeni pakette polis yok) | trafikte sedanların ~%12'si |

Tırlar, kamyonlar, traktör ve otobüs şimdilik eklenmedi (oyunda karşılığı olan araç tanımı yok).
Bilinen: Cumbre ve Roca'nın arka lambaları palette kırmızı değil → fren lambası yanmaz; pencereler opak.

## Motosikletler (kutu gövdeler yerine)
`tools/motorcycles_convert.py` (girdi: `tools/godot_export/convert_motors.py`'nin çözdüğü motor vitrini).
Aynı dosyaya (`SOLARA_Cars.glb`) eklenir. Tekerler `Wheel_F` / `Wheel_R`; iki teker yukarı yönü söylemediği için her
modelde orijinin 1 m üstünde küçük bir ayar parçası (`_Ref_`) var.

| Model | Tanım |
|---|---|
| Saeta (Kawasaki tarzı), Halcon | bike_sport_veloz |
| Barro (arazi), Clasica | bike_street_tango |
| Sombra (chopper) | bike_cruiser_dune |
| Reparto (kuryeli scooter) | scooter_zip |
| Clasica | bike_standard_ruta |

Fizik, sürüş, gidon tutamakları aynı; sadece görünüm değişir, tekerler döner. Polis motoru (paketteki "model.glb")
tekerleri ayrılamadığı için eklenmedi. Gidon ve ön çatal direksiyonla dönmez (sadece ön teker döner).

## Ağaçlar (eski silindir/top ağaçlar yerine)
`tools/trees_convert.py`: "LowPoly_Tree_Collection_01" paketinden 12 çam + 14 yapraklı ağaç (`SOLARA_Trees.glb`).
`WorldGen/TreeModels.lua`: haritadaki 3037 ağaç noktasının her birine (çam noktasına çam, diğerlerine yapraklı)
konuma bağlı rastgele bir model; boy eski ağaçlarla aynı aralıkta, taç yola / binaya taşmasın diye sınırlı, rastgele
yön. Gövde çarpışır, yapraklar çarpışmaz. Model yüklenmemişse eski ağaçlar kurulur.

## Oyun kodu değişiklikleri
* `CarModelKit`: iki tekerli modeller (F/R + `_Ref_` ayar parçası). Ayrıca eski bir hata düzeltildi: "Paint2" parça
  adı "Paint" diye okunuyordu (ikinci gövde rengi ana boya sanılıyordu).
* `VehicleFactory`: motosiklete model giydirme; modelli motosiklette kutu sele görünmez.
* `CarModelConfig`: yeni model listesi ve tanım eşleşmeleri. `AssetIds`: `Cars = 0` (yeni), `Trees = 0` (yeni).
* `PropBuilder.tree`: önce `TreeModels.Place`, yoksa eski ağaç.
* Önceki araba seti `assets/cars/SOLARA_Cars_cosmo.glb` olarak duruyor (polis arabası buradan alınır).

## Testler
`test_cars.py` (15 model; motosiklet kalibrasyonu dahil), `test_trees.py` (yeni), `test_hijack.py`,
`test_car_refine.py` (önceki set), `test_crash.py`, `test_driving_layout.py`, `test_vehicle_exit.py`,
`test_streetlights.py`, `test_npcchat.py`: hepsi PASS.
