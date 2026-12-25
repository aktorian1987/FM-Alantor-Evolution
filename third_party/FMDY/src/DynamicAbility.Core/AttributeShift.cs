using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;

namespace DynamicAbility
{
    /// <summary>Nitelik dağıtımı için ince rol (lig modelindeki PosGroup'tan daha ayrıntılı).</summary>
    internal enum Role { GK, CB, FB, DM, CM, WIDE, AM, ST }

    /// <summary>
    /// CA değişince niteliklerin değişimi (6. adım). Oyundan bağımsız; ham nitelik değerleri (0-100,
    /// ekrandaki 1-20 = max(1,(ham+2)/5)) üzerinde çalışır.
    ///
    /// Ölçü (oyunda ölçüldü, 30.11.2026): doğal +1 CA = 8 niteliğe toplam +10 ham puan, her biri +1/+2.
    /// Kurallar (kullanıcı, 30.11.2026):
    ///  - kötü formda zihinsel/teknik düşer, fiziksel (hız vb.) düşmez;
    ///  - havuz dar olmasın, aynı 3 nitelik sürekli gelişmesin;
    ///  - mevkiyle/oyun tarzıyla ilgisiz nitelik gelişmesin (forvette markaj, pasör orta sahada top kapma).
    /// Bunun için iki katman: (1) rol tablosu (DOS/OS/OOS/ST/D/KB/KL), (2) oyuncunun kendi profili —
    /// kendi ortalamasının çok altındaki nitelik onun oyun tarzı değildir, çok az değişir; en tepedekiler
    /// biraz yavaşlar; büyüme güçlü/ortalama nitelikler etrafında yoğunlaşır.
    /// </summary>
    internal static class AttributeShift
    {
        /// <summary>Nitelik adları; GameMemory'deki bellek konumlarıyla aynı adlar.</summary>
        public static readonly string[] Names =
        {
            "Korner", "Orta", "TopSurme", "Bitiricilik", "IlkKontrol", "SerbestVurus", "KafaVurusu", "UzaktanSut", "UzunTac", "Markaj",
            "Pas", "Penalti", "TopKapma", "Teknik",
            "Agresiflik", "Onsezi", "Cesaret", "Sogukkanlilik", "Konsantrasyon", "KararAlma", "Kararlilik", "Yaraticilik", "Liderlik", "TopsuzOyun",
            "PozisyonAlma", "TakimOyunu", "Vizyon", "CalismaOrani",
            "Hizlanma", "Ceviklik", "Denge", "Ziplama", "DogalForm", "Hiz", "Dayaniklilik", "Guc",
            "HavaHakimiyeti", "AlanHakimiyeti", "Iletisim", "Eksantriklik", "ElKullanimi", "Degaj", "BireBir", "Yumruklama", "Refleks",
            "KaleciCikisi", "ElleOyunaSokma",
            "Istikrar", "SertOyun", "BuyukMaclar", "SakatlikEgilimi", "Coktalilik", "SolAyak", "SagAyak",
        };

        /// <summary>Artışta yalnızca genç oyuncuda, düşük ağırlıkla; düşüşte hiç.</summary>
        public static readonly HashSet<string> Physical = new HashSet<string>
            { "Hizlanma", "Ceviklik", "Denge", "Ziplama", "Hiz", "Dayaniklilik", "Guc" };

        /// <summary>Hiç değişmeyenler: gizli nitelikler, ayaklar, kişilik benzeri olanlar.</summary>
        public static readonly HashSet<string> Frozen = new HashSet<string>
            { "Istikrar", "SertOyun", "BuyukMaclar", "SakatlikEgilimi", "Coktalilik", "SolAyak", "SagAyak",
              "Kararlilik", "Liderlik", "Agresiflik", "DogalForm" };

        public static readonly HashSet<string> GoalkeeperOnly = new HashSet<string>
            { "HavaHakimiyeti", "AlanHakimiyeti", "Iletisim", "Eksantriklik", "ElKullanimi", "Degaj", "BireBir",
              "Yumruklama", "Refleks", "KaleciCikisi", "ElleOyunaSokma" };

        public static readonly HashSet<string> SetPieces = new HashSet<string> { "Korner", "SerbestVurus", "Penalti", "UzunTac" };

        private static Dictionary<string, double> W(params (string n, double w)[] items)
        {
            var d = new Dictionary<string, double>();
            foreach (var (n, w) in items) d[n] = w;
            return d;
        }

        /// <summary>Rol bonusları (0,5-3; ×PositionBonusScale ile temel ağırlığa eklenir).</summary>
        private static readonly Dictionary<Role, Dictionary<string, double>> Weights = new Dictionary<Role, Dictionary<string, double>>
        {
            [Role.ST] = W(("Bitiricilik", 3), ("TopsuzOyun", 3), ("IlkKontrol", 2), ("Sogukkanlilik", 2), ("Teknik", 1.5), ("TopSurme", 1.5),
                          ("KafaVurusu", 1.5), ("Onsezi", 1.5), ("KararAlma", 1.5), ("UzaktanSut", 1), ("Pas", 0.5), ("TakimOyunu", 0.5),
                          ("CalismaOrani", 1), ("Konsantrasyon", 0.5)),
            [Role.AM] = W(("Pas", 2.5), ("Vizyon", 2.5), ("Yaraticilik", 2.5), ("Teknik", 2), ("IlkKontrol", 2), ("TopSurme", 2),
                          ("KararAlma", 2), ("TopsuzOyun", 2), ("Sogukkanlilik", 1.5), ("UzaktanSut", 1.5), ("Bitiricilik", 1),
                          ("Onsezi", 1), ("TakimOyunu", 1)),
            [Role.WIDE] = W(("TopSurme", 3), ("Orta", 2.5), ("Teknik", 2), ("IlkKontrol", 2), ("TopsuzOyun", 2), ("Yaraticilik", 1.5),
                            ("Pas", 1.5), ("KararAlma", 1.5), ("CalismaOrani", 1.5), ("Bitiricilik", 1), ("Vizyon", 1), ("TakimOyunu", 1)),
            [Role.CM] = W(("Pas", 3), ("KararAlma", 2.5), ("TakimOyunu", 2), ("IlkKontrol", 2), ("Teknik", 1.5), ("Vizyon", 1.5),
                          ("CalismaOrani", 2), ("Sogukkanlilik", 1.5), ("Onsezi", 1.5), ("TopsuzOyun", 1), ("PozisyonAlma", 1),
                          ("Konsantrasyon", 1), ("TopKapma", 1), ("UzaktanSut", 0.5)),
            [Role.DM] = W(("TopKapma", 2.5), ("PozisyonAlma", 2.5), ("Onsezi", 2.5), ("Markaj", 2), ("Konsantrasyon", 2), ("TakimOyunu", 2),
                          ("KararAlma", 2), ("Pas", 2), ("CalismaOrani", 1.5), ("Sogukkanlilik", 1.5), ("IlkKontrol", 1), ("Cesaret", 1)),
            [Role.CB] = W(("Markaj", 3), ("TopKapma", 3), ("PozisyonAlma", 3), ("KafaVurusu", 2.5), ("Onsezi", 2), ("Konsantrasyon", 2),
                          ("KararAlma", 2), ("Cesaret", 1.5), ("Sogukkanlilik", 1.5), ("Pas", 0.5), ("TakimOyunu", 1)),
            [Role.FB] = W(("TopKapma", 2.5), ("Markaj", 2), ("PozisyonAlma", 2), ("Orta", 2), ("CalismaOrani", 2), ("TakimOyunu", 1.5),
                          ("Onsezi", 1.5), ("Konsantrasyon", 1.5), ("KararAlma", 1.5), ("TopSurme", 1), ("Pas", 1), ("IlkKontrol", 1)),
            [Role.GK] = W(("Refleks", 3), ("BireBir", 2.5), ("ElKullanimi", 2.5), ("HavaHakimiyeti", 2), ("AlanHakimiyeti", 2),
                          ("PozisyonAlma", 2), ("Konsantrasyon", 2), ("Iletisim", 1.5), ("KaleciCikisi", 1.5), ("KararAlma", 1.5),
                          ("Sogukkanlilik", 1.5), ("Degaj", 1), ("ElleOyunaSokma", 1), ("Yumruklama", 1), ("Onsezi", 1),
                          ("Pas", 0.5), ("IlkKontrol", 0.5)),
        };

        /// <summary>Rolle ilgisiz nitelikler: çok düşük ağırlık, profil kuralı bunları kayırmaz.</summary>
        public static readonly Dictionary<Role, HashSet<string>> Irrelevant = new Dictionary<Role, HashSet<string>>
        {
            [Role.ST] = new HashSet<string> { "Markaj", "TopKapma", "PozisyonAlma" },
            [Role.AM] = new HashSet<string> { "Markaj", "TopKapma" },
            [Role.WIDE] = new HashSet<string> { "Markaj", "KafaVurusu" },
            [Role.CM] = new HashSet<string>(),
            [Role.DM] = new HashSet<string> { "Bitiricilik", "TopsuzOyun" },
            [Role.CB] = new HashSet<string> { "Bitiricilik", "UzaktanSut", "Yaraticilik", "TopsuzOyun", "TopSurme" },
            [Role.FB] = new HashSet<string> { "Bitiricilik", "UzaktanSut" },
            [Role.GK] = new HashSet<string> { "Bitiricilik", "TopSurme", "Orta", "KafaVurusu", "UzaktanSut", "Markaj",
                                              "TopKapma", "TopsuzOyun", "Yaraticilik", "Teknik" },
        };

        public const double IrrelevantWeight = 0.15;
        public const int RawPerCa = 10;       // ±1 CA başına dağıtılan ham puan
        public const int MaxPerAttribute = 2; // bir güncellemede bir niteliğe en fazla ±2 ham
        public const int YoungPhysicalAge = 24;
        public const double PhysicalWeight = 0.5;
        public const int PrimePhysicalAge = 29;   // 25-29: fizikselde çeyrek pay (iki yönde)

        /// <summary>
        /// Fiziksel niteliklerin (hız, hızlanma, çeviklik, denge, zıplama, dayanıklılık, güç) ağırlığı. Kullanıcı (Aralık 2026: "fiziksele
        /// hiç dokunmamamız mantıksız profiller oluşturuyor" — düşen kanatta pas/top sürme düşerken hız aynı kalıyordu): yaşa göre kademeli.
        /// Artışta: ≤24 yarım, 25-29 çeyrek, 30+ yok (zirve geçti). Düşüşte: ≤24 yok (kötü dönem tecrübesizlik), 25-29 çeyrek,
        /// 30+ yok. Önceki kural: düşüşte hiç, artışta yalnızca ≤24 yarım.
        /// Kullanıcı (02.12.2026): "yaşlıları fiziksel olarak oyun düşürüyor, biz düşürmeyelim çünkü geri kazanamıyorlar" — 30+ düşüşte
        /// yarım paydı (2028/29: düşüşteki nitelik puanının %14,4'ü fiziksel); oyun 30+ oyuncuyu kendisi her sezon ~−4.000 CA
        /// yaşlandırıyor, artışta 30+ fiziksel almadığı için kaybı geri gelmiyordu. 30+ artık iki yönde de fiziksele dokunulmaz.
        /// </summary>
        /// Kullanıcı (03.12.2026, Trenskow 26 yaş +10 "fizikseli hiç gelişmedi"; inceleme: ≤24'te +3-4 alanların yarısı ekranda hiç
        /// fiziksel görmüyor, 25-29'da pay %5): artışta pay yükseltildi — ≤21 tam (1,0), 22-24 0,75, 25-29 0,5 (önce 0,5 / 0,5 / 0,25);
        /// düşüş aynı (≤24 yok, 25-29 0,25, 30+ yok). Ayrıca fiziksel puanlar role göre dağıtılır (PhysicalRole) ve oyuncunun kendi
        /// fiziksel ortalamasının çok üstündeki nitelik yavaşlar (PhysicalProfile).
        /// Kullanıcı (03.12.2026, 3 sezon sonra: "fizikseli biraz artıralım, Trenskow teknik/zihinselde güçlenmiş garip bir kanat olmuş";
        /// ölçüm: en çok gelişen 5 oyuncuda verilen nitelik puanının %12-18'i fiziksel, Trenskow'da 3 sezonda hız hiç artmadı):
        /// artışta pay yeniden yükseltildi — ≤21 1,5, 22-24 1,25, 25-29 1,0 (önce 1,0 / 0,75 / 0,5); 25-29'da beklenen pay ≈ %12 -> ≈ %20.
        /// Düşüş aynı (≤24 yok, 25-29 0,25, 30+ yok); 30+ artışta yine yok. İzlenecek: oyun fazla fizikseli geri alıyor mu
        /// (yazilanlar "Ham önce/sonra"; Hokke'de +5,4 ekran puanının 4,0'ını geri almıştı).
        public const int TeenPhysicalAge = 21;
        /// Kullanıcı (03.12.2026): "30 yaş üstüne de ekleyelim… oyun zaten o konuda cezalandırıyor, iyi oynayanı biz niye cezalandıralım" —
        /// artışta 30+ payı 25-29 ile aynı (1,0 ≈ verilen puanın dörtte biri; ilk deneme 0,4 idi;
        /// önce 0: iyi oynayan 30+ oyuncu oyunun yaşlandırmasına karşı hiç fiziksel geri alamıyordu). Düşüşte 30+ yine yok.
        public const double VeteranPhysicalUp = 1.0;
        public static double PhysicalShare(int age, int sign) =>
            age > PrimePhysicalAge ? (sign > 0 ? VeteranPhysicalUp : 0)
            : sign > 0 ? (age <= TeenPhysicalAge ? 1.5 : age <= YoungPhysicalAge ? 1.25 : 1.0)
                       : (age <= YoungPhysicalAge ? 0 : PhysicalWeight / 2);

        /// <summary>
        /// Fiziksel niteliklerin role göre göreli ağırlığı (her rolde toplam ≈ 7, yani pay değişmez; yalnızca dağılım): kanat ve bekte
        /// hız/hızlanma, stoperde zıplama/güç, orta sahada dayanıklılık, kalecide çeviklik/zıplama. Önce yedi niteliğe eşit dağılıyordu
        /// (kanat oyuncusu en çok Denge ve Güç alıyordu).
        /// </summary>
        private static readonly Dictionary<Role, Dictionary<string, double>> PhysicalRole = new Dictionary<Role, Dictionary<string, double>>
        {
            [Role.ST] = W(("Hiz", 1.4), ("Hizlanma", 1.4), ("Ceviklik", 1.0), ("Denge", 0.9), ("Ziplama", 1.0), ("Dayaniklilik", 0.6), ("Guc", 1.0)),
            [Role.AM] = W(("Hiz", 1.1), ("Hizlanma", 1.3), ("Ceviklik", 1.4), ("Denge", 1.2), ("Ziplama", 0.5), ("Dayaniklilik", 0.9), ("Guc", 0.6)),
            [Role.WIDE] = W(("Hiz", 1.5), ("Hizlanma", 1.5), ("Ceviklik", 1.3), ("Denge", 0.9), ("Ziplama", 0.3), ("Dayaniklilik", 1.0), ("Guc", 0.5)),
            [Role.CM] = W(("Hiz", 0.9), ("Hizlanma", 0.9), ("Ceviklik", 1.0), ("Denge", 1.1), ("Ziplama", 0.6), ("Dayaniklilik", 1.5), ("Guc", 1.0)),
            [Role.DM] = W(("Hiz", 0.8), ("Hizlanma", 0.8), ("Ceviklik", 0.7), ("Denge", 1.1), ("Ziplama", 0.9), ("Dayaniklilik", 1.4), ("Guc", 1.3)),
            [Role.CB] = W(("Hiz", 1.0), ("Hizlanma", 0.8), ("Ceviklik", 0.5), ("Denge", 1.0), ("Ziplama", 1.5), ("Dayaniklilik", 0.7), ("Guc", 1.5)),
            [Role.FB] = W(("Hiz", 1.3), ("Hizlanma", 1.3), ("Ceviklik", 1.0), ("Denge", 0.8), ("Ziplama", 0.5), ("Dayaniklilik", 1.4), ("Guc", 0.7)),
            [Role.GK] = W(("Hiz", 0.4), ("Hizlanma", 0.8), ("Ceviklik", 1.5), ("Denge", 1.0), ("Ziplama", 1.3), ("Dayaniklilik", 0.3), ("Guc", 1.0)),
        };

        /// <summary>Fizikselde profil (yalnızca artışta): oyuncunun kendi fiziksel ortalamasının üstündeki nitelik yavaşlar, 90+ ham (18+) çok yavaş.</summary>
        public static double PhysicalProfile(double distance, int raw, int sign)
        {
            if (sign < 0) return 1.0;
            double f = distance <= 5 ? 1.0 : distance < 25 ? 1.0 - 0.5 * (distance - 5) / 20 : 0.5;
            return raw >= 90 ? f * 0.4 : f;
        }
        /// <summary>
        /// Fiziksel denge (kullanıcı, 03.12.2026: "teknik ve zihinseline göre fizikseli çok kötü olanlarda artıralım, fizikseliyle öne
        /// çıkan oyuncuda azaltalım"): yalnızca artışta, kaleci hariç. <paramref name="gap"/> = fiziksel ortalama − teknik/zihinsel
        /// ortalama (ham; 5 ham = ekranda 1). Fiziksel 3 ekran puanı (15 ham) ve daha geride: pay ×1,4; 3 puan ve daha ileride: ×0,7;
        /// arası doğrusal. Ölçülü tutuldu: oyuncu tipi (yavaş oyun kurucu, hızlı kanat) silinmesin.
        /// </summary>
        public const double PhysicalBalanceSpan = 15, PhysicalBalanceUp = 0.4, PhysicalBalanceDown = 0.3;
        public static double PhysicalBalance(double gap, int sign)
        {
            if (sign < 0) return 1.0;
            double t = Math.Max(-1, Math.Min(1, gap / PhysicalBalanceSpan));
            return t < 0 ? 1.0 + PhysicalBalanceUp * -t : 1.0 - PhysicalBalanceDown * t;
        }
        /// <summary>Teknik/zihinsel ağırlıkların eşit paya çekilen kısmı (0 = eski davranış). Alan: karşılaştırma aracı 0 yapabilsin.</summary>
        public static double SpreadShare = 0.4;   // önce 1/3; kullanıcı (03.12.2026): "3'te 2 demiştik, 5'te 3 yapalım" (mevkiye göre %60, eşit %40)
        public const double BaseWeight = 1.0;
        // Kullanıcı (30.11.2026): "4 puanın 1'i 3 niteliğe girmesin" -> mevki bonusu küçük (en fazla +0,75),
        // tepedekiler daha güçlü yavaşlar, bir güncellemede ikinci puan yarı şansla.
        public const double PositionBonusScale = 0.25; // tablo değeri (0,5-3) × 0,25 = +0,125..+0,75
        public const double SecondPointFactor = 0.5;
        public const double SetPieceWeight = 0.25;

        /// <summary>
        /// Mevki metninden rol: ilk mevki belirleyici ("DOS, OS (M)" -> DM). Kenar (Sğ/Sl) olup merkez (M)
        /// olmayan OS/OOS -> WIDE. Tanınmazsa lig grubundan.
        /// </summary>
        public static Role ParseRole(string position, PosGroup group)
        {
            if (!string.IsNullOrWhiteSpace(position))
            {
                string text = position.Trim().ToUpperInvariant();
                var m = Regex.Match(text, @"^([A-ZÇĞİÖŞÜ/]+)\s*(\(([^)]*)\))?");
                string first = m.Groups[1].Value.Split('/')[0];
                string sides = m.Groups[3].Value;
                bool central = sides.Length == 0 || sides.Contains("M") || sides.Contains("C");
                switch (first)
                {
                    case "KL": case "GK": return Role.GK;
                    case "D": case "DF": return central && !m.Groups[1].Value.Contains("KB") ? Role.CB : Role.FB;
                    case "KB": case "WB": return Role.FB;
                    case "DOS": case "DM": return Role.DM;
                    case "OS": case "M": return central ? Role.CM : Role.WIDE;
                    case "OOS": case "AM": return central ? Role.AM : Role.WIDE;
                    case "ST": case "F": case "SN": case "FV": return Role.ST;
                }
            }
            switch (group)
            {
                case PosGroup.GK: return Role.GK;
                case PosGroup.DEF: return Role.CB;
                case PosGroup.ATT: return Role.ST;
                default: return Role.CM;
            }
        }

        /// <summary>
        /// Profil çarpanı: oyuncunun kendi ortalamasına uzaklık (ham). Artışta: çok altında (oyun tarzı değil) 0,2;
        /// ortalama civarı 1; en tepede 0,5'e iner. Düşüşte: çok altındakiler az düşer (0,4), diğerleri 1.
        /// </summary>
        public static double ProfileFactor(double distance, int sign)
        {
            if (sign < 0) return distance <= -25 ? 0.4 : distance >= -8 ? 1.0 : 0.4 + 0.6 * (distance + 25) / 17;
            if (distance <= -25) return 0.2;                                // oyun tarzı değil
            if (distance < -10) return 0.2 + 0.8 * (distance + 25) / 15;     // 0,2 -> 1,0
            if (distance <= 5) return 1.0;                                   // gelişim bölgesi
            if (distance < 25) return 1.0 - 0.5 * (distance - 5) / 20;       // tepedekiler yavaşlar
            return 0.5;
        }

        /// <summary>
        /// Yeni ham değerler. <paramref name="deltaCa"/> ±1 (ya da 0: değişiklik yok). Sonuç belirlenimci:
        /// aynı tohum aynı dağılımı verir.
        /// </summary>
        public static byte[] Apply(byte[] raw, PosGroup group, string position, int age, int deltaCa, int seed, out List<string> changes)
        {
            if (raw == null || raw.Length != Names.Length) throw new ArgumentException("Nitelik sayısı uyuşmuyor.", nameof(raw));
            changes = new List<string>();
            var result = (byte[])raw.Clone();
            if (deltaCa == 0) return result;

            int sign = Math.Sign(deltaCa);
            int points = RawPerCa * Math.Abs(deltaCa);
            var role = ParseRole(position, group);
            var table = Weights[role];
            var offRole = Irrelevant[role];
            bool goalkeeper = role == Role.GK;

            var weight = new double[Names.Length];
            var irrelevant = new bool[Names.Length];
            var profiled = new bool[Names.Length]; // profil ortalamasına giren (teknik/zihinsel, role uygun havuz)
            for (int i = 0; i < Names.Length; i++)
            {
                string name = Names[i];
                if (Frozen.Contains(name)) continue;
                if (GoalkeeperOnly.Contains(name) && !goalkeeper) continue;
                if (Physical.Contains(name))
                {
                    weight[i] = PhysicalShare(age, sign) * (PhysicalRole[role].TryGetValue(name, out var pw) ? pw : 1.0);
                    continue;
                }
                if (offRole.Contains(name)) { weight[i] = IrrelevantWeight; irrelevant[i] = true; continue; }
                if (SetPieces.Contains(name)) { weight[i] = SetPieceWeight; continue; }
                weight[i] = BaseWeight + (table.TryGetValue(name, out var bonus) ? bonus * PositionBonusScale : 0);
                profiled[i] = true;
            }

            double sum = 0; int count = 0;
            for (int i = 0; i < Names.Length; i++) if (profiled[i]) { sum += raw[i]; count++; }
            double mean = count > 0 ? sum / count : 50;
            double physSum = 0; int physCount = 0;
            for (int i = 0; i < Names.Length; i++) if (Physical.Contains(Names[i])) { physSum += raw[i]; physCount++; }
            double physMean = physCount > 0 ? physSum / physCount : 50;
            double physBalance = goalkeeper ? 1.0 : PhysicalBalance(physMean - mean, sign);
            for (int i = 0; i < Names.Length; i++)
            {
                if (weight[i] <= 0) continue;
                if (Physical.Contains(Names[i])) { weight[i] *= physBalance * PhysicalProfile(raw[i] - physMean, raw[i], sign); continue; }
                double factor = ProfileFactor(raw[i] - mean, sign);
                weight[i] *= irrelevant[i] ? Math.Min(1, factor) : factor;
            }

            // Yayma (kullanıcı, 03.12.2026, Ito/Al-Tamari incelemesi: "sadece mevkisiyle ilgili güçlerini güçlendirdiğimiz için aşırı
            // güçleniyor; mevkiyle ilgili olan öncelikli olsun ama her puan işine yarayacak yere gitmesin"): teknik/zihinsel (kalecide
            // kaleci nitelikleri dahil) ağırlıkların SpreadShare kadarı eşit paya çekilir. Toplam değişmez (fiziksel pay aynı kalır);
            // mevkiyle ilgisiz, duran top ve oyuncunun zayıf nitelikleri daha çok, en uygun nitelikler biraz daha az pay alır. İki yönde.
            if (SpreadShare > 0)
            {
                double flatSum = 0; int flatCount = 0;
                for (int i = 0; i < Names.Length; i++)
                    if (weight[i] > 0 && !Physical.Contains(Names[i])) { flatSum += weight[i]; flatCount++; }
                if (flatCount > 0)
                {
                    double flat = flatSum / flatCount;
                    for (int i = 0; i < Names.Length; i++)
                        if (weight[i] > 0 && !Physical.Contains(Names[i])) weight[i] = (1 - SpreadShare) * weight[i] + SpreadShare * flat;
                }
            }

            var used = new int[Names.Length];
            var rng = new Random(seed);
            while (points > 0)
            {
                double total = 0;
                for (int i = 0; i < Names.Length; i++)
                    if (Eligible(i)) total += Current(i);
                if (total <= 0) break; // yer kalmadı (hepsi tavanda/tabanda)

                double pick = rng.NextDouble() * total;
                int chosen = -1;
                for (int i = 0; i < Names.Length; i++)
                {
                    if (!Eligible(i)) continue;
                    pick -= Current(i);
                    if (pick <= 0) { chosen = i; break; }
                }
                if (chosen < 0) // kayan nokta artığı: son uygun olan
                    for (int i = Names.Length - 1; i >= 0 && chosen < 0; i--) if (Eligible(i)) chosen = i;

                result[chosen] = (byte)(result[chosen] + sign);
                used[chosen]++;
                points--;
            }

            for (int i = 0; i < Names.Length; i++)
                if (result[i] != raw[i]) changes.Add($"{Names[i]} {raw[i]}->{result[i]}");
            return result;

            bool Eligible(int i) =>
                weight[i] > 0 && used[i] < MaxPerAttribute
                && (sign > 0 ? result[i] < 100 : result[i] > 1);

            double Current(int i) => used[i] > 0 ? weight[i] * SecondPointFactor : weight[i];
        }

        /// <summary>Ekranda görünen değer (1-20).</summary>
        public static int Display(int raw) => Math.Max(1, (raw + 2) / 5);
    }
}
