# Üçüncü Taraf Kaynak Envanteri (`third_party/THIRD_PARTY_INVENTORY.md`)

**Tarih:** 2026-12-15  
**Not:** Bu dizindeki üçüncü taraf depolar yalnızca inceleme ve (MIT lisanslı `fmsave` için) salt-okunur okuma kütüphanesi olarak kullanılır. Hiçbir üçüncü taraf çalıştırılabilir dosya (`.exe`/`.dll`) çalıştırılmamıştır.

| Proje | Kaynak URL | Sürüm | Git Commit SHA-1 | Lisans | Yerel Dizin |
|---|---|---|---|---|---|
| **FMDY Dynamic Ability** | `https://github.com/ocobayhan/FMDY` (`https://fmportugal.net/en/fmdy-dynamic-ability-fm27/`) | `v0.9.0-beta` | `ed0f38690be38e23136f8e44e6c60d917c97edde` | GPL-3.0 (`LICENSE-GPL-3.0.txt`) | `third_party/FMDY/` |
| **fmsave** | `https://github.com/rhiever/fmsave` (`https://rhiever.github.io/fmsave/index.html`) | `v0.18.5` | `4a3e4707034dc65c113091ce4409a560b8bd2018` | MIT (`LICENSE`) | `third_party/fmsave/` |
| **FM Simple Editor** (`FM26SimpleEditor`) | `https://github.com/hierro1981/FM26SimpleEditor` (`https://fmeditor.ramaya.org/en/`) | `v13.1.1` | `5728b20ea0e04dcda9969d7e5fb7b544e34b3fd5` | GPL-3.0 (`LICENSE`) | `third_party/FM26SimpleEditor/` |
| **FM27 Dynamic Potential** | `https://github.com/joaomartins27396/FM27-Dynamic-Potential` | `v0.2.5` | `fdea980d5b141d1fac2279d2e5fcbb067ab9130c` | Belirtilmemiş (All Rights Reserved — kod kopyalanmaz) | `third_party/FM27-Dynamic-Potential/` |

## Python Bağımlılıkları (`.venv`)
- `backports.zstd==1.9.0` (Python 3.12 için Zstandard desteği; Python 3.14'te standart kütüphane `compression.zstd` ile yer değiştirir).
