<div align="center">

# 🦊 Ada — Masaüstünde Yaşayan 3D Cel-Shaded Ruh Tilki-Kedi Yoldaşı

**Canlı işletim sistemi pencerelerinizi, arayüz kartlarınızı ve kenar çubuklarınızı gerçek zamanlı bir parkur oyun alanına dönüştüren; 45 kemikli kusursuz rig, 160 kimlikli Kedi×Tilki biyomekanik katalog, 6 katmanlı animasyon yığını ve otonom kedi etolojisi zihniyle çalışan 60 FPS yerel macOS (Metal) & Windows (Direct3D 11) masaüstü yoldaşı.**

[![Sürüm](https://img.shields.io/badge/sürüm-v1.0.3--hardened-00C2FF?style=for-the-badge)](VERSION)
[![macOS](https://img.shields.io/badge/macOS-Swift%20%2B%20Metal%20SceneKit-111111?style=for-the-badge&logo=apple)](macos/AdaOverlay)
[![Windows](https://img.shields.io/badge/Windows-Rust%20%2B%20Direct3D%2011-0078D6?style=for-the-badge&logo=windows)](windows/AdaOverlay)
[![Motor](https://img.shields.io/badge/Motor-60%20Hz%2045--Kemik%20IK%20%2B%20160--ID%20Katalog-6C5CE7?style=for-the-badge)](src/ada/catalog)

**Diller:** [English (README.md)](README.md) | **Türkçe**

<br/>

![Ada Canlı Masaüstü Demosu](docs/media/ada_demo.gif)

*Ada, canlı masaüstü pencerelerini gerçek zamanlı Görsel UI Levelizer ile tarayıp çok adımlı Dijkstra parkur rotaları planlıyor ve 60 FPS'te imleç etkileşimlerine organik tepkiler veriyor.*

> 🔊 **Sesli tam sürüm:** [`docs/media/ada_demo_github.mp4`](docs/media/ada_demo_github.mp4) (720p) · [`docs/media/ada_demo_linkedin.mp4`](docs/media/ada_demo_linkedin.mp4) (1080p 60 FPS)

</div>

---

## İçindekiler

1. [Genel Bakış ve Öne Çıkanlar](#genel-bakış-ve-öne-çıkanlar)
2. [Sistem Mimarisi](#sistem-mimarisi)
3. [45 Kemikli Anatomi ve Akışkan Kedi×Tilki Biyomekaniği](#45-kemikli-anatomi-ve-akışkan-keditilki-biyomekaniği)
4. [6 Katmanlı Animasyon Yığını, 160-ID Katalog ve AN01–AN35 Yaşam Spesifikasyonu](#6-katmanlı-animasyon-yığını-160-id-katalog-ve-an01an35-yaşam-spesifikasyonu)
5. [Gerçek Zamanlı Masaüstü Görsel Levelizer ve Dijkstra Parkur Motoru](#gerçek-zamanlı-masaüstü-görsel-levelizer-ve-dijkstra-parkur-motoru)
6. [3 Katmanlı Kedi Etojisi Zihni ve Doğal Etkileşimler](#3-katmanlı-kedi-etojisi-zihni-ve-doğal-etkileşimler)
7. [Prosedürel 44.1 kHz Tilki-Kedi Ses Motoru](#prosedürel-441-khz-tilki-kedi-ses-motoru)
8. [Kurulum ve Çalıştırma (macOS & Windows)](#kurulum-ve-çalıştırma-macos--windows)
9. [Menü Çubuğu ve Sistem Tepsisi Kontrolleri](#menü-çubuğu-ve-sistem-tepsisi-kontrolleri)
10. [Proje Yapısı ve Sürüm Evrimi](#proje-yapısı-ve-sürüm-evrimi)

---

## Genel Bakış ve Öne Çıkanlar

Çoğu masaüstü evcil hayvanı görev çubuğunda körlemesine yürüyen 2D sprite döngülerinden ibarettir. **Ada** ise **ekranınızdaki gerçek UI geometrisini gören**, pencereler arası çok adımlı parkur planlayan ve gerçek kedi/tilki biyomekaniğiyle hareket eden, 3D'den 2D anime cel-shaded olarak işlenen yaşayan bir dijital canlıdır:

- **Sıfır Boşluklu 45 Kemikli Kusursuz 3D Rig:** 24 parçalı Tripo3D Spirit Fox-Kitten modeli, otomatik rig hattı ve parçalar arası kaynak (seam welding) algoritmasıyla ekstrem pozlarda bile en fazla **`0.0044 mm`** boşluk verecek şekilde donanım hızlandırmalı GPU skinning (**Metal `SCNSkinner`** ve **Direct3D 11 `shaders.hlsl`**) ile çalıştırılır.
- **3D'den 2D Anime Cel-Shading & Uzuv Bazlı Mürekkep Konturu:** 3 tonlu anime ışık rampası, çene/karın altı ortam gölgelemesi (AO), piksel bazlı Fresnel iç kıvrım çizgileri, her uzuv için derinlik testli `1.7 mm` soğuk çivit (`#2E4563`) inverted-hull konturu, kameraya göre yakın/uzak uzuv derinlik tonlaması ve nefes alan buz-camgöbeği ruh parıltısı (`AN34`).
- **Tam 160 Kimlikli Kedi×Tilki Kataloğu (`D01–F17`) + Yaşam Katmanı (`AN01–AN35`):** 28 duruş, 23 mikro-hareket, 16 çok aşamalı geçiş, 9 faz/temas oranlı yürüyüş, 29 hız/yüzey/yön değiştirici, 23 sıçrama/parkur fazı, 15 tırmanma/dar alan davranışı ve 17 denge/düşüş/doğrulma refleksi.
- **Hibrit Masaüstü Görsel Levelizer (macOS & Windows Tam Eşitlik):** Canlı ekran piksel analizi (macOS `ScreenCaptureKit` / Windows `GDI`), semantik arayüz ağacı (`AXUIElement` / `UI Automation`) ve pencere hız takibini (`CGWindowList` / `Win32 + DWM`) kesin 1D Z-sırası örtüşme çıkarma (occlusion) ile birleştirerek UI kartlarını, giriş kutularını, Dock/Görev Çubuğu'nu ve dikey bölmeleri yürünebilir raflara ve duvar-sekmesi (`wall_kick`) yüzeylerine dönüştürür.
- **Sıfır Harici Bağımlılık ve Taşınabilir Paketler:** 60 Hz simülasyon motoru saf Python standart kütüphanesiyle çalışır; macOS için bağımsız `/Applications/Ada.app`, Windows için **Python kurulumu gerektirmeyen** taşınabilir `Ada-Windows.zip` olarak paketlenmiştir.
- **Prosedürel 44.1 kHz Ses Motoru:** Harici ses dosyası olmadan ±%6 organik perde titreşimiyle 11 farklı tilki-kedi vokalizasyonu ve foley sesi üretir.

---

## Sistem Mimarisi

```mermaid
flowchart LR
    subgraph OS["Yerel İşletim Sistemi Katmanı (60 FPS Şeffaf Tıklama-Geçirgen Overlay)"]
        LVL["Hibrit Levelizer<br/>SCK / GDI Görsel + AX / UIA + Pencere Hızı"]
        INP["Fare & Masaüstü Takibi<br/>5 Bölge Okşama · Tık · Sürükle · Spaces"]
        REN["GPU 45-Kemik Cel İşleyici<br/>macOS: Swift + Metal SCNSkinner<br/>Windows: Rust + D3D11 + DirectComposition"]
        SFX["Prosedürel 44.1 kHz Ses<br/>AVAudioEngine (macOS) / waveOut (Win)"]
    end

    subgraph PY["60 Hz Sıfır Bağımlılıklı Python Motoru (localhost TCP JSON :47291)"]
        MIND["3 Katmanlı Kedi Etojisi Zihni<br/>6 Ruh Hali · Çevre Tarayıcı · 29 Bölüm"]
        NAV["Dijkstra Parkur Planlayıcı<br/>Raflar + Duvarlar · Yürü/Atla/Duvar-Sek/Tırman"]
        RIG["45 Kemikli 6 Katmanlı Biyomekanik Rig<br/>Spring1D · Çift Mod IK · 14-Kemik Kuyruk · 24 Blendshape"]
    end

    LVL -->|"30 Hz Raflar, Duvarlar, Hızlar"| MIND
    INP -->|"İmleç, Okşama, Tık, Masaüstü Geçişi"| MIND
    MIND --> NAV
    NAV --> RIG
    RIG -->|"60 Hz 45-Kemik Poz + Blendshape + Ses Olayları"| REN
    RIG -->|"Ses Tetikleyicileri"| SFX
```

---

## 45 Kemikli Anatomi ve Akışkan Kedi×Tilki Biyomekaniği

Ada'nın iskelet motoru (`src/ada/catalog/skeleton_3d.py`) ve otomatik rig hattı (`scripts/rig_tripo_model.py`), modelin gerçek chibi oranlarına birebir kalibre edilmiştir; böylece uzuvlar **asla aşırı gerilmez, gövde içine girmez veya yerde kaymaz**:

| Anatomik Ölçüm | Değer | Mühendislik Etkisi |
| :--- | :--- | :--- |
| **Toplam Boy / Omurga Uzunluğu** | `0.365 m` / `0.133 m` | Kanonik koordinat (`+X` burun, `+Y` yukarı, zemin `Y = 0`) |
| **Pelvis / Göğüs Dinlenme Yüksekliği** | `0.110 m` / `0.155 m` | 28 duruşun tamamı için anatomik olarak erişilebilir sınırlar |
| **Ön / Arka Bacak Uzunluğu** | `0.100–0.110 m` / `0.103–0.106 m` | Adım boyları ve frekanslar gerçek 10 cm bacak erişimine kilitli |
| **Toplam Kemik Sayısı** | **45 Kemik** (24 mesh parçası) | 6 omurga, 2 boyun, baş, 2 göz, 2 kulak, 2 bıyık, 16 bacak eklemi, 14 kuyruk |
| **Parçalar Arası Birleşim Hatası** | **En kötü `0.0044 mm`** | Küresel kaynak + 2 adımlı Laplacian ağırlık yumuşatma |
| **Basılı Pati Kayma Hatası** | **`0.0000 mm`** | Dünya koordinatına kilitli adım yerleşimi (`1.17 mm` ortalama yer teması) |
| **14 Kemikli Kuyruk Akıcılığı** | **`0.16 mm/kare`** | Açısal yay-sönümleyici FK ile Verlet'e göre **45× daha pürüzsüz** |

### Temel Biyomekanik Alt Sistemler

1. **Otomatik Sıfır Boşluklu 45 Kemikli Rigger (`scripts/rig_tripo_model.py`):**
   - Ham Tripo3D modelindeki `-34.7°`'lik heykel kafa dönüklüğünü göğüs yakası (`chest_ruff`) boyunca yumuşakça nötralize ederek `0.1 mm` hassasiyetle bilateral simetri sağlar.
   - 24 parçanın tamamına 4 kemikli ağırlıklar dağıtır ve parçalar arası çakışan tepe noktalarını bit düzeyinde kilitleyerek aşırı bükülmelerde bile yırtılma oluşmasını engeller.
2. **İkinci Derece Organik Kas Yayları (`Spring1D`):**
   - Robotik doğrusal interpolasyon (`lerp`) yerine omurga, duruş, yaw/pitch/roll, boyun, kafa ve kulaklarda sönümlü kütle-yay-sönümleyici dinamiği kullanılır; bu sayede yumuşak ivmelenme, doğal ağırlık hissi ve hiyerarşik faz gecikmesi elde edilir.
3. **Yüzen Kedi Kürek Kemiği, İlerleyen Omurga Dalgası ve Kontraposto:**
   - **Yüzen Skapula (Kürek Kemiği):** Adım sırasında omuzlar göğüs kafesi altında `17 mm` ileri/geri kayar ve basma fazında yükselir.
   - **İlerleyen Omurga Dalgası:** `pelvis → bel → göğüs` hattında faz gecikmeli dalga, ters fazlı kalça/omuz yuvarlanması (kontraposto) ve dönüşlerde pik `16.3 mm` C-eğrisi + kafa-öncül dönüş + yatık viraj eğimi (pikap gibi dönmeye son).
4. **Digitigrade Z-Bacak IK + Çift Modlu Kaldırılmış Pati IK & 3D Gövde Çarpışma Kalkanı:**
   - Gerçek kedi parmak-ucu (digitigrade) Z-formlu arka bacaklar (diz öne, topuk geriye) ve dirseği geriye bakan ön bacaklar; yürüyüşte arka patinin ön patinin izine bastığı **direct-register** adımlama.
   - **Çift Modlu Pati Kinematiği (`raise_t` geçişi):** Yerde düz basma modu ile havaya kaldırılmış kol modu arasında pürüzsüz geçiş yapar ve **3D gövde / göğüs kürkü / kafa koruma küre çözücüsü (`_enforce_limb_body_clearance`)** sayesinde yüz yıkama (`AN21`), kulak kaşıma (`AN23`), imlece pati atma veya yüz kapatma (`D25`) sırasında patiler göğüs kürkünün içinden asla geçmez.
5. **14 Kemikli Açısal Yay-Sönümleyici Tilki Kuyruğu + 3D Çarpışma (`AN35`):**
   - Sabit segment boylarıyla ilerleyen 2. derece açısal yaylar ve ilerleyici dalga denklemi:
     $$\theta_i(t) = A \cdot \left(\frac{i}{13}\right)^{1.5} \cdot \sin(2\pi f t - 0.35\,i)$$
   - GPU'da bükülmesiz paralel taşıma (parallel transport) ve 3D zemin + gövde/kafa küre çarpışma kontrolü ile çörek uykusunda (`D20`) **`0.000 mm`** kuyruk kesişmesi.
6. **2 Kemikli S-Kıvrımlı Boyun ve 5° Bakış Ölü Bölgesi:**
   - Yürürken kafa dünya ekseninde dengelenir. `5°` altındaki küçük hedef değişimleri yalnızca donanım-skinli gözlerle (`eye_l`/`eye_r`) takip edilir; daha büyük kaymalar `neck_2` (%60) → `neck_1` (%25) → `chest` (%15) zincirine aktarılır.

---

## 6 Katmanlı Animasyon Yığını, 160-ID Katalog ve AN01–AN35 Yaşam Spesifikasyonu

### Bölüm 0: 6 Katmanlı Öncelik Yığını

Her 60 Hz karede 20 sürekli biyolojik/fiziksel parametre (`BodyParams`) üzerinden aşağıdaki öncelik sırası çözülür:

```text
Katman 1 (En Yüksek) │ REFLEKSLER       │ Düşüşte doğrulma (F06–F08), paraşüt (F10), kenar dengesi, irkilme
Katman 2             │ RAGDOLL / ASILMA │ Enseden tutma sarkacı, pençeyle asılma (T05–T08)
Katman 3             │ AKSİYONLAR       │ Sıçramalar (S01–S23), tırmanma (T01–T15), geçişler (G01–G16), temizlenme
Katman 4             │ HAREKET (GAIT)   │ 9 yürüyüş (Y01–Y09) + 29 hız/yön/yüzey değiştirici (H01–H29)
Katman 5             │ TEMEL DURUŞ      │ 28 anatomik kalibreli duruş (D01–D28)
Katman 6 (Eklemeli)  │ SÜREKLİ YAŞAM    │ Nefes, göz kırpma, kulak radarı, kuyruk salınımı, mırlama, ruh parıltısı (AN01–AN35)
```

### Tam 160 Kimlikli Kedi×Tilki Kataloğu

| Kategori | Kimlik Aralığı | Adet | Öne Çıkan Hareketler |
| :--- | :--- | :---: | :--- |
| **Duruşlar** | `D01–D28` | 28 | Nötr/tetikte ayakta, tek pati havada (`D03`), mirket duruşu (`D04`), duvara yaslanma (`D05`), klasik/kuyruk-sarmalı/yan/insan oturuşu (`D06–D09`), av çömelişi (`D11`), ekmek/yarım ekmek (`D12–D13`), sfenks/çapraz pati (`D14–D15`), yan/sırtüstü/yarı-burgu yatış (`D16–D19`), çörek/karides uykusu (`D20–D21`), sploot (`D22–D23`), patilerle yüz kapama (`D25`), kenardan sarkma (`D26`), kutu doldurma (`D27`) |
| **Mikro-Hareketler** | `M01–M23` | 23 | Sakin/hızlı nefes, ağırlık aktarımı, sese bakış zinciri (`M05`), tilki kafa eğme (`M07`), paralaks kafa sallama (`M08`), burun koklama (`M09`), normal ve `1.70 sn` yavaş güven kırpması (`M10–M11`), göz bebeği büyümesi, 3. göz kapağı, bağımsız kulak dönüşü (`M16`), bıyık taraması, kuyruk ucu seğirmesi (`M18`), deri ürpermesi (`M19`), dil çıkarma blep (`M21`), derin iç çekme |
| **Duruş Geçişleri** | `G01–G16` | 16 | Ani poz atlamalarını tamamen yok eden otomatik biyomekanik köprüler: `ayakta↔oturma`, `oturma→yatma`, `ayakta→ekmek`, güven düşüşü (`G06`), göbek yuvarlanması (`G07`), uyku öncesi dönme (`G09`), hamur yoğurma/bisküvi (`G10`), uyurken daha sıkı kıvrılma (`G11`), oyun yayı / kambur gerinme / arka bacak / yan titreme / sırtüstü C-gerinme (`G12–G16`) |
| **Yürüyüş Modları** | `Y01–Y09` | 9 | `Y01` kedi yürüyüşü, `Y02` gizli av sürünüşü, `Y03` elastik tilki tırısı, `Y04` rahvan, `Y05/Y06` dörtnala galop, `Y07/Y08` yarım/tam sıçrayış (bound), `Y09` 4 pati zıplama (pronk) |
| **Yürüyüş Değiştiricileri** | `H01–H29` | 29 | Sprint patlaması (`H03`), pençeli kayma freni (`H04`), geri/yan yürüyüş, yatık dönüş (`H08`), keskin 180° U-dönüş (`H09`), yengeç zıplaması (`H10`), zoomies (`H11`), selamlama yürüyüşü (`H12`), cam kayması (`H19`), yumuşak Dock (`H20`), sürüklenen pencerede sörf (`H21`), ıslak pati silkeleme (`H22`), şüpheli yüzey yoklama (`H26`), dar çubukta ip cambazı (`H29`) |
| **Sıçrama ve Parkur** | `S01–S23` | 23 | Mesafe ölçme (`S01`), tereddüt (`S02`), atlayış öncesi kalça sallama (`S03`), 3 fazlı balistik uçuş (`S04–S08`), çapraz iniş atlayışı (`S09`), irkilme sıçraması (`S10`), tilki kar-dalışı yayı (`S11`), havada dönerek yakalama (`S12`), **duvar sekmesi (`S13`)**, **dikey duvar koşusu (`S14`)**, kısa sıçrama tırmanışı & barfiks çekme (`S18–S19`), başarısız atlayış sonrası "hiçbir şey olmamış gibi" pati yalama (`S23`) |
| **Tırmanma ve Dar Alan** | `T01–T15` | 15 | Dikey duvar tırmanışı (`T01`), geri geri iniş (`T02`), pençe sarkacı (`T05–T06`), pençe kayışı (`T08`), bıyıkla boşluk ölçümü (`T10`), dar aralıktan sıkışma (`T11`), alçak çıkıntı altından eğilme (`T12`), tünel U-dönüşü (`T14`) |
| **Denge ve Düşüş Refleksleri** | `F01–F17` | 17 | Kuyruk karşı-dengesi (`F01`), kenar sendelemesi (`F02`), kayma kurtarma (`F03–F04`), **3 aşamalı gerçek kedi havada doğrulma refleksi (`F06` kafa ufku → `F07` ön gövde burgu → `F08` arka gövde burgu)**, iniş kemeri hazırlığı (`F09`), yüksekten paraşüt açılımı (`F10`), yumuşak geri sekme (`F16`) |

### Sürekli Yaşam Katmanı (`AN01–AN35`) ve 24 Blendshape

- **Asimetrik Fizyolojik Nefes:** %40 nefes alma / %60 nefes verme dalgası (`18 bpm` uyku, `24 bpm` sakin, `30 bpm` okşanma, `50 bpm` korku, sprint sonrası `8 sn` boyunca `70 → 24 bpm` toparlanma).
- **Gerçekçi Göz Kırpma ve Çakışma Kuralları:** `0.07 sn` kapanış / `0.04 sn` bekleme / `0.12 sn` açılış (%10 çift kırpma), `1.70 sn` güven kırpması, asimetrik göz bebeği tepkisi (`0.25 sn` büyüme / `0.60 sn` küçülme) ve ağız öncelik kilidi (`yawn > lick > blep > smile`).
- **İmza Canlı Davranışlar:** `AN06` uyuklayıp baş düşürme & derin uykuda `6.5 Hz` rüya pati seğirmesi, `AN19` `5.5 Hz` tavşan tekmesi, `AN20` kuyruk kovalama dönüşü, `AN21` kulak katlamalı yüz yıkama, `AN23` `6.5 Hz` arka ayakla kulak kaşıma, `AN24` baştan kuyruğa `8 Hz` silkinme dalgası (`0.04 sn` eklem gecikmeli), `AN26` `25 Hz` mırlama göğüs titreşimi, `AN28/AN29` 5 bölgeli okşama ve 3 aşamalı aşırı okşama uyarısı, `AN34` nefes alan buz-camgöbeği ruh parıltısı.

---

## Gerçek Zamanlı Masaüstü Görsel Levelizer ve Dijkstra Parkur Motoru

Ada sabit ekran koordinatlarına bağlı değildir. Hem macOS (`WindowTracker.swift`) hem de Windows (`window_tracker.rs` + `visual_levelizer.rs`) aynı **3 Kaynaklı Hibrit Levelizer** motorunu çalıştırarak canlı masaüstünüzü anlık olarak oynanabilir bir parkur bölümüne dönüştürür:

1. **Görsel Kenar Levelizer (~2.5 Hz, ~2–4 ms CPU, Ada'nın kendisini dışlayarak):**
   - **macOS:** `ScreenCaptureKit` | **Windows:** `GDI` ekran yakalama.
   - 2D dolu bölge parlaklık basamak filtresi ile metin satırlarını `%0` yanlış pozitif ile eler; gerçek **UI kartlarını** (`ui_card`: sohbet balonları, medya kartları, araç çubukları, IDE panelleri) ve **dikey parkur duvarlarını** (`ui_divider`: kenar çubuğu ayırıcıları, bölünmüş paneller) çıkarır.
2. **Semantik Arayüz Ağacı Tarayıcısı:**
   - **macOS:** `AXUIElement` | **Windows:** `UI Automation (UIA)`.
   - Dock / Görev Çubuğu (`dock`) ile metin giriş kutuları ve çubukları (`ax_input`, `ax_bar`) tam koordinatlarıyla okur.
3. **Pencere Takibi ve Teğetsel Sürtünme Hızı:**
   - **macOS:** `CGWindowList` | **Windows:** `Win32 EnumWindows + DWM`.
   - Pencere üst kenarlarını (`win_top`), yan duvarlarını (`win_edge`) ve sürükleme hızını `(vx, vz)` takip eder; pencereyi sürüklediğinizde Ada üzerinde sürtünmeyle sörf yapar (`H21`).
4. **Kesin 1D Aralık Çıkarma ile 2D Z-Sırası Örtüşme (Occlusion):**
   - Öndeki pencereler arkadaki pencerelerin gizlenen kısımlarını matematiksel olarak keser; Ada asla arkada kalmış görünmez bir pencere üzerinde yürümez.
5. **Zamansal Kararlılık Histerezisi ve Dağınıklık Filtresi:**
   - Üstel hareketli ortalama + 1 karelik tolerans (`ttl = 2`) sayesinde yanıp sönen metin imleçlerinde platformlar titreşmez; öncelik sıralı tekilleştirme (`dock > ax_input > win_top > ui_card > ax_bar > widget`) ekranı temiz tutar (en fazla 20 raf, 10 duvar).
6. **Çok Adımlı Dijkstra Parkur Planlayıcı (`fox_cat_director.py`):**
   - Döngü korumalı, kesin pozitif maliyetli Dijkstra grafiğiyle raflar ve dikey duvarlar arasında `walk`, `pounce` (`S11`), `gap_hop` (`S07`), `wall_kick` (`S13`), `wall_run` (`S14`), `drop` (`S09`) ve `clamber/vault` (`S18/S19`) zincirleri kurar.

---

## 3 Katmanlı Kedi Etojisi Zihni ve Doğal Etkileşimler

`behavior_mind.py` içindeki karar motoru **bağlama sadık biyolojik gerçekçilik** uygular — duvar yaslanması, kutu doldurma, dar ip yürüyüşü veya çıkıntı altı eğilme yalnızca o fiziksel yapı gerçekten Ada'nın yanındayken tetiklenir:

- **6 Tutarlı Ruh Hali:** `CURIOUS_EXPLORE`, `HUNTER_PLAY`, `SOCIAL_AFFECTION`, `COZY_REST_SLEEP`, `GROOM_COMPOSURE`, `CAUTIOUS_REFLEX`.
- **29 Çok Adımlı Anlatı Bölümü + Yenilik/Hafıza Sistemi:** Tekrara düşmeden 160 kimlikli kataloğu organik olarak yaşatır.

### Doğal Fare ve Masaüstü Etkileşimleri

| Etkileşim | Nasıl Yapılır | Ada'nın Tepkisi |
| :--- | :--- | :--- |
| **5 Bölgeli Okşama** | İmleci Ada'nın kafası, çenesi, sırtı, kuyruk kökü veya karnı üzerinde yumuşakça gezdirin | Bölgeye özel tepki (kafa itme, çene kaldırma, sırt kabartma, kuyruk kökü kaldırma, karında şakacı tavşan tekmesi) + `25 Hz` mırlama + parıltı; uzun okşamada **bisküvi yoğurma (`G10`)**, aşırı okşamada 3 aşamalı uyarı (`AN29`). |
| **Hafif Tıklama / Boop** | Ada'ya kısa tıklama (`< 220 ms`, `< 8 pt`) | Sevgi dolu cıvıltı + yavaş güven kırpması (`M11`), kafa eğme + blep (`M21`), göbek yuvarlanması (`G07`) veya mini oyun sıçrayışı. |
| **Enseden Tutma ve Fırlatma** | Ada'yı tutup sürükleyin ve bırakın | Şaşkın `scruff_eep`, doğal sarkaç sallanımı, bırakıldığında havada 3 aşamalı doğrulma refleksi (`F06–F08`) ve yumuşak iniş. |
| **%3 Tıklama Merakı** | Masaüstünde herhangi bir yere normal tıklama | Sesi duyar (`M05`/`M16`) ve ~%3 doğal olasılıkla tıkladığınız noktanın ~22 cm yanına parkurla gelip izler. |
| **3× Hızlı Tıklama ("Pisi Pisi!")** | Aynı noktaya hızlıca 3 kez tıklayın | Ada'yı meraklı `alert_trill` sesiyle yanınıza çağırır (~%90 olasılık). |
| **Tekerlek Takibi** | Ada'nın yakınında fare tekerleğini kaydırın | Kaydırma hareketini gözleri ve kafasıyla takip eder. |
| **Masaüstü (Space / Virtual Desktop) Geçişi** | macOS Spaces veya Windows Sanal Masaüstü değiştirin | Işınlanmak yerine yönüne uygun ekran kenarından yürüyerek girer (`Masaüstü 1 → 2` soldan; `2 → 1` sağdan) ve dik selamlama kuyruğuyla (`H12`) yeni pencereye atlar. |

---

## Prosedürel 44.1 kHz Tilki-Kedi Ses Motoru

Hiçbir harici `.wav`/`.mp3` dosyası kullanmadan hem macOS (`AVAudioEngine`, 6 kanallı polifonik mikser) hem Windows (`waveOut`) üzerinde **44.1 kHz** gerçek zamanlı sentezle ±%6 perde çeşitliliğiyle 11 organik ses üretilir:

`hurt_yelp` · `chirp_play` · `alert_trill` · `scruff_eep` · `yawn` · `purr` (26 Hz) · `sniff` · `paw_step` · `land_thump` · `wall_kick` · `shake`

---

## Kurulum ve Çalıştırma (macOS & Windows)

### 🍎 macOS (macOS 13+ Ventura / Sonoma / Sequoia — Apple Silicon & Intel)

#### Yöntem 1: Hazır Bağımsız Uygulama (Önerilen — Harici Python Paketi Gerekmez)
1. [Releases](https://github.com/Devtraycat/ada/releases) sayfasından **`Ada-macOS-v1.0.3.zip`** dosyasını indirip açın.
2. **`Ada.app`** uygulamasını `/Applications` (Uygulamalar) klasörüne sürükleyin.
3. Uygulama ad-hoc imzalı olduğu için ilk açılıştan önce karantina bayrağını kaldırın:
   ```bash
   xattr -cr /Applications/Ada.app
   ```
4. **Ada** uygulamasını başlatın.
5. *(Tam UI parkuru için önerilir)* Üst menü çubuğundaki **Ada** menüsünden şu izinleri açın:
   - **Screen Recording (Ekran Kaydı)** → `ScreenCaptureKit` Görsel UI Levelizer'ı etkinleştirir (kartlar, sohbet balonları, dikey duvar-sekmesi kenarları).
   - **Accessibility (Erişilebilirlik)** → `AXUIElement` ile kesin Dock ve giriş kutusu algılamasını etkinleştirir.

#### Yöntem 2: Kaynak Koddan Çalıştırma veya Paketleme (macOS)
**Gereksinimler:** Xcode Command Line Tools (`xcode-select --install`), Python 3.12+ (veya `uv`).

```bash
git clone https://github.com/Devtraycat/ada.git
cd ada

# Hemen canlı çalıştır (Swift Metal katmanını otomatik derler)
./scripts/run_ada.sh

# Canlı Katalog + Parkur + Görsel Levelizer Debug HUD ile çalıştır
./scripts/run_ada.sh --debug

# Bağımsız /Applications/Ada.app paketini oluştur ve kur (macOS sistem python3 ile sıfır bağımlılık)
./scripts/package_app.sh
```

---

### 🪟 Windows (Windows 10 / 11 x64 — Yerel Direct3D 11 + DirectComposition)

#### Yöntem 1: Taşınabilir Hazır Paket (Önerilen — **Python Kurulumu Gerekmez!**)
1. [Releases](https://github.com/Devtraycat/ada/releases) sayfasından **`Ada-Windows-v1.0.3.zip`** arşivini indirin.
2. İstediğiniz klasöre çıkarın (ör. `C:\Apps\Ada-Windows`).
3. **`Ada.exe`** dosyasına çift tıklayın (veya Debug HUD için **`Run_Ada_Debug.bat`** dosyasını açın).
4. Windows Sistem Tepsisindeki **Ada** simgesine sağ tıklayarak Ada'yı çağırabilir, Debug HUD'u açabilir, GDI Görsel Levelizer / UIA raflarını yönetebilir, sesi kapatabilir veya başlangıçta çalıştırmayı açabilirsiniz.

> **Python kurmadan nasıl çalışıyor?** Paket içinde Rust + Direct3D 11 ile derlenmiş yerel `Ada.exe`, resmi gömülü Windows Python 3.12 çalışma zamanı ve önceden derlenmiş `.pyc` bayt kodu (`runtime\ada_engine.zip`) birlikte gelir — sistem PATH'ini değiştirmez, `pip` gerektirmez.

#### Yöntem 2: Kaynak Koddan Derleme ve Paketleme (Windows)
**Gereksinimler:** [Rust](https://rustup.rs/) (`stable-x86_64-pc-windows-msvc`), Python 3.12+.

```powershell
git clone https://github.com/Devtraycat/ada.git
cd ada

# Yerel olarak derle ve başlat
.\scripts\run_ada.ps1

# Debug HUD ile başlat
.\scripts\run_ada.ps1 --debug

# Python gerektirmeyen taşınabilir dist\Ada-Windows.zip paketini üret
.\scripts\package_windows.ps1

# İsteğe bağlı: arka ucu PyInstaller ile tek ada_server.exe olarak derle
.\scripts\package_windows.ps1 -PyInstaller
```

#### macOS Üzerinden Windows Paketi Çapraz Derleme
`cargo-xwin` kurulu bir macOS cihazda:
```bash
./scripts/package_windows.sh
# Çıktılar: dist/Ada-Windows/ ve dist/Ada-Windows.zip
```

---

## Menü Çubuğu ve Sistem Tepsisi Kontrolleri

| İşlev | macOS Menü Çubuğu (`Ada`) | Windows Sistem Tepsisi (Sağ Tık) |
| :--- | :--- | :--- |
| **Ada'yı Çağır** | `Call Ada to Cursor` | `Call Ada to Cursor` |
| **Ses** | `Mute / Unmute Fox-Kitten Sounds` | `Mute / Unmute Fox-Kitten Sounds` |
| **Debug HUD (Levelizer + Rota + Katalog ID)** | `Toggle Debug Mode (Catalog + Parkour HUD)` | `Toggle Debug Mode (Catalog + Parkour HUD)` |
| **İşleyici Modu** | `3D Cel` / `2D Vector` geçişi | Yerel Direct3D 11 3D Cel |
| **Çoklu Masaüstü Takibi** | `Follow Across Spaces (Walk-In)` / `Pin to All Spaces` | `Follow Across Virtual Desktops (Walk-In)` |
| **Levelizer Kaynakları** | `Screen Recording` & `Accessibility` izin yardımcıları | `Visual UI Levelizer (GDI)` & `UI Automation Shelves` |
| **Başlangıç & Görünürlük** | `Launch at Login` · `Hide / Show Ada` · `Quit` | `Launch at Startup` · `Hide / Show Ada` · `Quit Ada` |

---

## Proje Yapısı ve Sürüm Evrimi

```text
ada/
├── src/ada/
│   ├── catalog/               # v1.0.3 Çekirdek: 160-ID katalog, 45 kemikli IK rig,
│   │                          #   etoloji zihni (behavior_mind) ve Dijkstra parkur (fox_cat_director)
│   ├── runtime/server.py      # 60 Hz sıfır bağımlılıklı TCP JSON sunucusu (:47291)
│   ├── sim/world.py           # Masaüstü raf & dikey duvar geometrisi
│   ├── procedural/            # Arşiv v0.5.0 2D prosedürel IK motoru
│   └── rl/ & brain/ & motion/ # Arşiv v0.4.0 MuJoCo + PPO/AMP pekiştirmeli öğrenme hattı
├── macos/AdaOverlay/          # Yerel Swift + Metal SceneKit 45-kemik renderer, SCK+AX Levelizer, AVAudioEngine
├── windows/AdaOverlay/        # Yerel Rust + Direct3D 11 + DirectComposition renderer, GDI+UIA Levelizer, waveOut
├── assets/ada_tripo_rigged/   # Kusursuz 45 kemikli 24 parçalı Tripo3D Spirit Fox-Kitten rig + dokular
├── scripts/                   # Otomatik rigger, macOS/Windows çalıştırıcıları ve paketleyiciler
├── docs/                      # 3D model şartnamesi ve demo medyası
├── CHANGELOG.md               # v0.4.0-rl'den v1.0.3-hardened'a tam teknik değişim günlüğü
└── VERSION                    # Güncel sürüm: v1.0.3-hardened
```

### Önemli Kilometre Taşları ([Tüm Değişiklikler](CHANGELOG.md))
- **`v0.4.0-rl`:** 240 Hz MuJoCo + PPO/AMP pekiştirmeli öğrenme temeli ve ilk hibrit ScreenCaptureKit levelizer.
- **`v0.5.0-procedural-fox`:** 60 Hz prosedürel yumuşak gövde IK ve organik dürtü zihni.
- **`v0.6.0` → `v0.7.1`:** Tam 160-ID Kedi×Tilki kataloğu, sıfır boşluklu 45 kemikli otomatik rigli Tripo3D Spirit Fox-Kitten, 3 katmanlı kedi zihni ve uzuv bazlı 3D anime mürekkep gölgelendiricisi.
- **`v0.8.0` → `v0.9.3`:** 2. derece `Spring1D` organik kas yayları, 45× daha pürüzsüz 14 kemikli açısal kuyruk, yüzen skapula/omurga dalgası, çift modlu sıfır-clipping pati IK, tam `AN01–AN35` yaşam spesifikasyonu, doğal fare etkileşimleri ve 44.1 kHz prosedürel ses motoru.
- **`v1.0.0` → `v1.0.3-hardened`:** Spaces / Sanal Masaüstü yürüyerek geçiş, bağımsız sıfır bağımlılıklı macOS `/Applications/Ada.app` + Windows yerel Rust/D3D11 Python'suz taşınabilir paket, App Nap/Metal/soket sertleştirmesi ve döngü korumalı Dijkstra parkur planlayıcı.
