// SPDX-License-Identifier: GPL-3.0-or-later
// Adapted from "True v1 : In-game Live Editor" 1.1.0 by Eishilive (source/bridge/GameData.cs and
// source/bridge/Fields.cs, GPL-3.0-or-later), which adapts the FM27 data layouts of FMLibreEditor by
// tozmoz and contributors (https://github.com/tozmoz/FMLibreEditor, GPL-3.0-or-later).
// Because of this file the DynamicAbility plugin as a whole is GPL-3.0-or-later.
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Bu süreç içindeki oyun motoru (game_plugin.dll) belleğine erişim. Bellek konumları oyun
    /// sürümüne özeldir: yalnızca imzası bilinen sürümlerde çalışır, tanınmayan sürümde hiçbir şey okumaz/yazmaz.
    /// </summary>
    internal static class GameMemory
    {
        private static readonly IntPtr Self = new IntPtr(-1); // her zaman bu süreç

        [DllImport("kernel32", SetLastError = true)]
        private static extern bool ReadProcessMemory(IntPtr process, IntPtr address, [Out] byte[] bytes, UIntPtr count, out UIntPtr copied);
        [DllImport("kernel32", SetLastError = true)]
        private static extern bool WriteProcessMemory(IntPtr process, IntPtr address, byte[] bytes, UIntPtr count, out UIntPtr copied);
        [DllImport("kernel32", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern IntPtr GetModuleHandleW(string name);

        public static long Module { get; private set; }
        public static string BuildName { get; private set; }
        private static uint _imageSize;
        private static readonly Dictionary<long, string> Classes = new Dictionary<long, string>();

        private static int _buildState; // 0 = henüz bilinmiyor, 1 = tanınan sürüm, 2 = tanınmayan sürüm
        private static string _buildError;

        /// <summary>
        /// Denetim (05.12.2026): tanınmayan sürümde WorldLoaded null dönüyor, 30.11 ana menü çökmesini önleyen bellek kontrolü
        /// atlanıp otomatik okuma ve oyun içi görünüm yine çalışıyordu. Motor yüklü ve imzası tanınmıyorsa true (güvenli mod).
        /// Motor henüz yüklenmemişse false (karar verilmez).
        /// </summary>
        public static bool IsUnknownBuild(out string error)
        {
            error = _buildError;
            if (_buildState == 1) return false;
            if (_buildState == 2) return true;
            if (TryVerifyBuild(out var e)) { _buildState = 1; return false; }
            if (GetModuleHandleW("game_plugin.dll") == IntPtr.Zero) return false;
            _buildState = 2; _buildError = error = e;
            return true;
        }

        /// <summary>Motorun sürüm imzasını (PE zaman damgası + görüntü boyutu) denetler.</summary>
        public static bool TryVerifyBuild(out string error)
        {
            error = null;
            long start = GetModuleHandleW("game_plugin.dll").ToInt64();
            if (start == 0) { error = "Oyun motoru (game_plugin.dll) yüklü değil."; return false; }
            if (Module == start && BuildName != null) return true;

            var header = TryBytes(start, 0x1000);
            if (header == null) { error = "Oyun motorunun başlığı okunamadı."; return false; }
            int pe = BitConverter.ToInt32(header, 0x3c);
            if (pe < 64 || pe > 0x1000 - 0x58 || BitConverter.ToUInt32(header, pe) != 0x4550 || BitConverter.ToUInt16(header, pe + 24) != 0x20b)
            { error = "Oyun motorunun başlığı tanınmadı."; return false; }
            uint timestamp = BitConverter.ToUInt32(header, pe + 8), imageSize = BitConverter.ToUInt32(header, pe + 0x50);

            string name = null;
            if (timestamp == 0x6AF5C68F && imageSize == 0x18878000) name = "27.1.0 (Steam 26620374)";
            else if (timestamp == 0x6AFF57A2 && imageSize == 0x1849A000) name = "27.1.1 (Steam 26797085)";
            if (name == null)
            {
                error = $"Tanınmayan oyun sürümü (motor imzası 0x{timestamp:X8}/0x{imageSize:X8}). Bellek konumları bu sürüm için doğrulanmadı; yazma kapalı.";
                return false;
            }
            Module = start;
            _imageSize = imageSize;
            BuildName = name;
            Classes.Clear();
            return true;
        }

        public static bool Valid(long pointer) => pointer >= 0x10000 && pointer < 0x0000800000000000;
        private static bool InModule(long pointer) => Module != 0 && pointer >= Module && pointer < Module + _imageSize;
        public static byte[] TryBytes(long at, int count)
        {
            if (!Valid(at) || count < 0 || count > 16_000_000) return null;
            var bytes = new byte[count];
            return ReadProcessMemory(Self, new IntPtr(at), bytes, (UIntPtr)(uint)count, out var read)
                   && read.ToUInt64() == (uint)count ? bytes : null;
        }

        public static byte[] Bytes(long at, int count) =>
            TryBytes(at, count) ?? throw new InvalidOperationException($"Bellek okunamadı (0x{at:X}).");

        public static short I16(long at) => BitConverter.ToInt16(Bytes(at, 2), 0);
        public static uint U32(long at) => BitConverter.ToUInt32(Bytes(at, 4), 0);
        public static long Ptr(long at) => BitConverter.ToInt64(Bytes(at, 8), 0);

        public static void WriteByte(long at, byte value)
        {
            var bytes = new[] { value };
            if (!Valid(at) || !WriteProcessMemory(Self, new IntPtr(at), bytes, (UIntPtr)1u, out var wrote) || wrote.ToUInt64() != 1)
                throw new InvalidOperationException("Oyun motoru yazmayı reddetti.");
        }

        public static void WriteI16(long at, short value)
        {
            var bytes = BitConverter.GetBytes(value);
            if (!Valid(at) || !WriteProcessMemory(Self, new IntPtr(at), bytes, (UIntPtr)2u, out var wrote) || wrote.ToUInt64() != 2)
                throw new InvalidOperationException("Oyun motoru yazmayı reddetti.");
        }

        /// <summary>Nesnenin MSVC RTTI sınıf adı (ör. ".?AVACTUAL_PLAYER@db@@"); bilinmiyorsa null.</summary>
        public static string Rtti(long obj)
        {
            var vt = TryBytes(obj, 8);
            return vt == null ? null : ClassOfVtable(BitConverter.ToInt64(vt, 0));
        }

        private static string ClassOfVtable(long vt)
        {
            if (!InModule(vt)) return null;
            if (Classes.TryGetValue(vt, out var known)) return known;
            var locatorBytes = TryBytes(vt - 8, 8);
            if (locatorBytes == null) return null;
            long locator = BitConverter.ToInt64(locatorBytes, 0);
            if (!InModule(locator)) return null;
            var data = TryBytes(locator, 24);
            if (data == null || BitConverter.ToUInt32(data, 0) != 1 || BitConverter.ToUInt32(data, 20) != locator - Module) return null;
            long names = Module + BitConverter.ToUInt32(data, 12) + 16;
            if (!InModule(names + 127)) return null;
            var raw = TryBytes(names, 128);
            if (raw == null) return null;
            int end = Array.IndexOf(raw, (byte)0);
            return Classes[vt] = end > 0 ? Encoding.ASCII.GetString(raw, 0, end) : null;
        }
    }

    /// <summary>Oyuncu nesneleri: bulma (UID ile), CA/PA okuma ve CA yazma.</summary>
    internal static class PlayerMemory
    {
        private const long PlayerArrayRva = 0x587B8B8; // begin/end işaretçi çifti
        private const long GameRva = 0x587C470;
        private const int CaOffset = 0x264, PaOffset = 0x266, IdOffset = 0x294, DualShift = 0xF8;
        private const string PlayerClass = ".?AVACTUAL_PLAYER@db@@";
        private const string DualClass = ".?AVACTUAL_PLAYER_AND_NON_PLAYER@db@@"; // hem oyuncu hem personel

        public static bool CareerLoaded()
        {
            var game = GameMemory.TryBytes(GameMemory.Module + GameRva, 8);
            return game != null && GameMemory.Rtti(BitConverter.ToInt64(game, 0)) == ".?AVGAME_UI@game_plugin@@";
        }

        /// <summary>
        /// Okuma öncesi bellek kontrolü (30.11.2026: ana menüde başlayan dünya okuması oyunu çökertti): oyun nesnesi var ve
        /// oyuncu listesinde en az 1000 oyuncu var mı. Sürüm tanınmıyorsa null (bilinmiyor; yalnızca oyun verisi kontrolü).
        /// </summary>
        public static bool? WorldLoaded()
        {
            if (!GameMemory.TryVerifyBuild(out _)) return null;
            if (!CareerLoaded()) return false;
            var pair = GameMemory.TryBytes(GameMemory.Module + PlayerArrayRva, 16);
            if (pair == null) return false;
            long begin = BitConverter.ToInt64(pair, 0), end = BitConverter.ToInt64(pair, 8);
            return GameMemory.Valid(begin) && GameMemory.Valid(end) && end > begin && (end - begin) / 8 >= 1000 && end - begin <= 16_000_000;
        }

        /// <summary>
        /// İstenen UID'lerin oyuncu nesnesi adreslerini tek geçişte bulur. Aynı UID iki kez
        /// bulunursa o UID güvenli değildir ve sonuçta 0 olur.
        /// </summary>
        public static Dictionary<uint, long> Find(ICollection<uint> wanted, out int scanned)
        {
            scanned = 0;
            var result = new Dictionary<uint, long>();
            var pair = GameMemory.Bytes(GameMemory.Module + PlayerArrayRva, 16);
            long begin = BitConverter.ToInt64(pair, 0), end = BitConverter.ToInt64(pair, 8);
            if (!GameMemory.Valid(begin) || !GameMemory.Valid(end) || end <= begin || end - begin > 16_000_000 || ((end - begin) & 7) != 0)
                throw new InvalidOperationException("Oyuncu listesi bellekte bulunamadı.");
            var pointers = GameMemory.Bytes(begin, (int)(end - begin));
            var set = new HashSet<uint>(wanted);

            for (int i = 0; i < pointers.Length; i += 8)
            {
                long address = BitConverter.ToInt64(pointers, i);
                if (!GameMemory.Valid(address)) continue;
                scanned++;
                // 10.12.2026 denetim: oyuncu+personel nesnelerinde (oyuncu-antrenör) yalnızca kimliğin kaydığı doğrulandı; CA/PA/nitelik
                // alanlarının yeri doğrulanmadı -> bu nesneler hiç bulunmaz (okunmaz, yazılmaz). Çok az oyuncu etkilenir.
                foreach (int shift in new[] { 0 })
                {
                    var idBytes = GameMemory.TryBytes(address + IdOffset + shift, 4);
                    if (idBytes == null) continue;
                    uint id = BitConverter.ToUInt32(idBytes, 0);
                    if (id == 0 || !set.Contains(id)) continue;
                    string cls = GameMemory.Rtti(address);
                    if (!(shift == 0 && cls == PlayerClass) && !(shift == DualShift && cls == DualClass)) continue;
                    result[id] = result.ContainsKey(id) ? 0 : address;
                }
            }
            return result;
        }

        /// <summary>Adresin hâlâ o UID'nin oyuncusu olduğunu doğrular.</summary>
        public static bool StillIs(long address, uint uid)
        {
            string cls = GameMemory.Rtti(address);
            int shift = cls == PlayerClass ? 0 : cls == DualClass ? DualShift : -1;
            return shift >= 0 && GameMemory.U32(address + IdOffset + shift) == uid;
        }

        /// <summary>Oyuncu nitelikleri: tek bayt, ham 0-100 (ekrandaki 1-20 = max(1, (ham+2)/5)). Kaynak: True v1 Fields.cs.</summary>
        public static readonly (string Key, int Offset)[] Attributes =
        {
            ("Korner", 0x17A), ("Orta", 0x15F), ("TopSurme", 0x160), ("Bitiricilik", 0x161), ("IlkKontrol", 0x175),
            ("SerbestVurus", 0x182), ("KafaVurusu", 0x162), ("UzaktanSut", 0x163), ("UzunTac", 0x17D), ("Markaj", 0x164),
            ("Pas", 0x166), ("Penalti", 0x167), ("TopKapma", 0x168), ("Teknik", 0x176),
            ("Agresiflik", 0x18C), ("Onsezi", 0x170), ("Cesaret", 0x18A), ("Sogukkanlilik", 0x193), ("Konsantrasyon", 0x194),
            ("KararAlma", 0x171), ("Kararlilik", 0x192), ("Yaraticilik", 0x179), ("Liderlik", 0x187), ("TopsuzOyun", 0x165),
            ("PozisyonAlma", 0x173), ("TakimOyunu", 0x17B), ("Vizyon", 0x169), ("CalismaOrani", 0x17C),
            ("Hizlanma", 0x181), ("Ceviklik", 0x18D), ("Denge", 0x189), ("Ziplama", 0x186), ("DogalForm", 0x191),
            ("Hiz", 0x185), ("Dayaniklilik", 0x184), ("Guc", 0x183),
            ("HavaHakimiyeti", 0x16B), ("AlanHakimiyeti", 0x16C), ("Iletisim", 0x16D), ("Eksantriklik", 0x17E),
            ("ElKullanimi", 0x16A), ("Degaj", 0x16E), ("BireBir", 0x172), ("Yumruklama", 0x180), ("Refleks", 0x174),
            ("KaleciCikisi", 0x17F), ("ElleOyunaSokma", 0x16F),
            ("Istikrar", 0x18B), ("SertOyun", 0x188), ("BuyukMaclar", 0x18E), ("SakatlikEgilimi", 0x18F), ("Coktalilik", 0x190),
            ("SolAyak", 0x177), ("SagAyak", 0x178),
        };

        private static int[] _offsets; // AttributeShift.Names sırasıyla bellek konumları

        private static int[] Offsets()
        {
            if (_offsets != null) return _offsets;
            var map = new Dictionary<string, int>();
            foreach (var a in Attributes) map[a.Key] = a.Offset;
            var result = new int[AttributeShift.Names.Length];
            for (int i = 0; i < result.Length; i++)
                result[i] = map.TryGetValue(AttributeShift.Names[i], out int o) ? o
                    : throw new InvalidOperationException($"Nitelik konumu yok: {AttributeShift.Names[i]}");
            if (map.Count != result.Length) throw new InvalidOperationException("Nitelik listeleri uyuşmuyor.");
            return _offsets = result;
        }

        /// <summary>Ham nitelikler, <see cref="AttributeShift.Names"/> sırasıyla.</summary>
        public static byte[] ReadAttributesRaw(long address)
        {
            var offsets = Offsets();
            var block = GameMemory.Bytes(address + 0x15F, 0x194 - 0x15F + 1);
            var result = new byte[offsets.Length];
            for (int i = 0; i < offsets.Length; i++) result[i] = block[offsets[i] - 0x15F];
            return result;
        }

        /// <summary>
        /// Değişen nitelikleri yazar. Her biri için önce beklenen eski değeri denetler, sonra geri okur;
        /// bir hata olursa o ana kadar yazılanları eski haline döndürür.
        /// </summary>
        public static void WriteAttributesRaw(long address, uint uid, byte[] expectedBefore, byte[] after)
        {
            var offsets = Offsets();
            if (expectedBefore.Length != offsets.Length || after.Length != offsets.Length) throw new ArgumentException("Nitelik sayısı uyuşmuyor.");
            if (!StillIs(address, uid)) throw new InvalidOperationException("Oyuncu nesnesi değişti; nitelik yazılmadı.");
            var current = ReadAttributesRaw(address);
            for (int i = 0; i < offsets.Length; i++)
                if (current[i] != expectedBefore[i]) throw new InvalidOperationException($"{AttributeShift.Names[i]} beklenen {expectedBefore[i]} değil ({current[i]}); yazılmadı.");

            var written = new List<int>();
            try
            {
                for (int i = 0; i < offsets.Length; i++)
                {
                    if (after[i] == expectedBefore[i]) continue;
                    if (after[i] > 100) throw new ArgumentOutOfRangeException(nameof(after), "Nitelik 0-100 arası olmalı.");
                    written.Add(i);
                    GameMemory.WriteByte(address + offsets[i], after[i]);
                    if (GameMemory.Bytes(address + offsets[i], 1)[0] != after[i])
                        throw new InvalidOperationException($"{AttributeShift.Names[i]} geri okuması farklı.");
                }
            }
            catch
            {
                foreach (int i in written)
                    try { GameMemory.WriteByte(address + offsets[i], expectedBefore[i]); } catch (Exception) { }
                throw;
            }
        }

        public static int ReadCa(long address) => GameMemory.I16(address + CaOffset);
        public static int ReadPa(long address) => GameMemory.I16(address + PaOffset);

        /// <summary>PA yazar (yalnızca pozitif, 1-200) ve geri okuyarak doğrular.</summary>
        public static void WritePa(long address, uint uid, int expectedBefore, int value)
        {
            if (value < 1 || value > 200) throw new ArgumentOutOfRangeException(nameof(value), "PA 1-200 arası olmalı.");
            if (!StillIs(address, uid)) throw new InvalidOperationException("Oyuncu nesnesi değişti; PA yazılmadı.");
            int before = ReadPa(address);
            if (before != expectedBefore) throw new InvalidOperationException($"PA beklenen {expectedBefore} değil ({before}); yazılmadı.");
            GameMemory.WriteI16(address + PaOffset, (short)value);
            if (ReadPa(address) != value)
            {
                try { GameMemory.WriteI16(address + PaOffset, (short)before); } catch (Exception) { }
                throw new InvalidOperationException("PA geri okuması farklı; eski değer geri yüklendi.");
            }
        }

        /// <summary>CA yazar ve geri okuyarak doğrular. Önce beklenen eski değeri denetler.</summary>
        public static void WriteCa(long address, uint uid, int expectedBefore, int value)
        {
            if (value < 1 || value > 200) throw new ArgumentOutOfRangeException(nameof(value), "CA 1-200 arası olmalı.");
            if (!StillIs(address, uid)) throw new InvalidOperationException("Oyuncu nesnesi değişti; yazılmadı.");
            int before = ReadCa(address);
            if (before != expectedBefore) throw new InvalidOperationException($"CA beklenen {expectedBefore} değil ({before}); yazılmadı.");
            GameMemory.WriteI16(address + CaOffset, (short)value);
            int after = ReadCa(address);
            if (after != value)
            {
                try { GameMemory.WriteI16(address + CaOffset, (short)before); } catch (Exception) { }
                throw new InvalidOperationException($"Geri okuma {after}, yazılan {value}; eski değer geri yüklendi.");
            }
        }
    }
}
