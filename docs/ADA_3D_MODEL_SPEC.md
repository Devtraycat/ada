# Ada — Studio 3D Model, Rig & Blendshape Specification (`.usdz` / `.glb`)

Bu doküman, Ada'nın (**Chibi Spirit Fox-Kitten**) 3D modelini doğrudan `assets/ada_fox_kitten.usdz` yoluna bırakarak 60 FPS macOS SceneKit cel-shaded render motorunda çalıştırmak için kesin teknik şartnamedir.

- **Referans Görünüm:** Chibi Spirit Fox-Kitten (buz beyazı kürk `#FEFFFF`, buzul camgöbeği kulak/pati uçları `#9EEBFF`, pastel pembe iç kulak `#F7D4E0`, safir-camgöbeği anime gözler, alın/omuz/kuyrukta hafif parlayan ruh girdapları, dolgun 14 segmentli tilki kuyruğu, `:3` ağız, ince 2D anime konturu).
- **Ölçek & Eksen:** `1 unit = 1 meter`, `Y = Up`, `Rest Pose` (`D01` nötr ayakta, patiler `Y = 0`, burun `+X`, toplam yükseklik `0.36 m`, gövde uzunluğu `0.22 m`, kuyruk `0.30 m`).
- **Poligon / Doku:** `18k–32k tris`, tek `2048×2048` el boyaması tüy atlası (`BaseColor`, `Emissive`, `Roughness=0.85`).
- **Zorunlu Kemikler:** `root`, `pelvis`, `spine_1..4`, `chest`, `neck_1..2`, `head`, `jaw`, `tongue_1..2`, `eye_l/r`, `ear_l/r_base`, `ear_l/r_tip`, `whisker_l/r`, `scapula_l/r`, `fl/fr_upper`, `fl/fr_lower`, `fl/fr_wrist`, `fl/fr_paw`, `bl/br_upper`, `bl/br_lower`, `bl/br_hock`, `bl/br_paw`, `tail_01..14`.
- **Zorunlu 24 Blendshape:** `eye_blink_l/r`, `eye_happy_l/r`, `eye_squint`, `eye_wide`, `eye_third_lid`, `pupil_dilate`, `mouth_smile`, `mouth_yawn`, `mouth_blep`, `mouth_lick`, `nose_twitch`, `whiskers_forward`, `whiskers_back`, `breath_expand`, `belly_sag`, `fur_puff_body`, `fur_puff_tail`, `skin_ripple`, `paws_spread_front`, `paws_spread_back`, `claws_out_front`, `claws_out_back`.

Detaylı görsel betimleme ve rig kılavuzu için artifact belgesine bakın (`ada_3d_model_spec.md`).
