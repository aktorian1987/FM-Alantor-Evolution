using System;
using System.Collections.Generic;

namespace DynamicAbility
{
    internal enum PosGroup { Unknown, GK, DEF, MID, ATT }

    /// <summary>Bir oyuncunun oyundan okunan anlık durumu (sezon başından bugüne toplamlar).</summary>
    internal sealed class PlayerSnapshot
    {
        public string Key;          // ad + doğum tarihi
        public uint Uid;            // oyunun UniqueId'si (bellekte oyuncuyu bulmak için; 0 = okunamadı)
        public string Name, Team, PositionRaw;
        public PosGroup Group;
        public int Age;
        public int? CA, PA;         // null: oyun değeri vermedi
        public int Apps, Minutes;
        public double Rating;       // sezon ortalama puanı
        public int? DaysMissed;     // bu sezon sakatlıkta geçen gün (okunabildiyse)
        // Yalnızca kayıt (deger-*.csv, 03.12.2026): piyasa değeri aralığının üstü (oyunun ham birimi; satılık değilse null),
        // ekrandaki değer yazısı, güncel ve dünya itibarı. Motor kullanmaz; arayüzde gösterilmez.
        public long? Value;
        public string ValueText;
        public int? Rep, WorldRep;
        public string LoanFrom, LoanTo; // kiralıksa: ana kulüp / kiralık oynadığı kulüp
        public bool OutsideLeague;      // okunan ligin dışında kiralık oynuyor: istatistikleri başka ligden
        // Turnuva ayrımı (kullanıcı, 30.11.2026: "form turnuva özelinde; hazırlık ve yerel kupalar sayılmasın").
        // Apps/Rating = yalnızca LİG maçları (oyunun sezon kategori satırı); ClubApps = kulübün bütün resmi maçları
        // (dakika oranı için). LeagueStatsMissing: kategori satırı okunamadı -> bu güncellemede değerlendirilmez.
        public int ClubApps;
        public bool LeagueStatsMissing;
        public bool LeagueRowAbsent;    // bu sezonun kaydı okundu ama lig satırı yok (henüz lig maçı yok): eksik okuma sayılmaz
        public bool RatingAbsent;       // lig maçı var ama oyun not vermemiş (yalnızca kısa süre oyuna girmiş): değerlendirilmez, eksik okuma sayılmaz
        public string StatsSeason;      // kategori satırlarının sezonu ("2028/29")
        public int ContApps;            // bu sezon kıta kupası (ŞL/AL/KL) maçı
        public string Cup;              // takımın oyunda görünen Avrupa kupası: "CL" / "EL" / "KL" (sezon arasında / elenince null)
        public double ContRating;       // bu sezon kıta kupası ortalama puanı
        // Yerel kupalar (kullanıcı, 03.12.2026: "lige artı olarak sayalım, lig maçından biraz daha hafif"): oyunun kategori satırı
        // (ana kupa + lig kupası + süper kupa tek satır). Önceki kural (30.11.2026) "yerel kupalar sayılmasın" idi.
        public int DomApps;
        public double DomRating;
        public List<NatRow> National = new(); // milli turnuva (Dünya Kupası / Avrupa Şampiyonası / Copa) satırları
        // Önceki sezonun kategori satırları (kaçan sezon kapanışı: sezon sonu kontrolü yapılamadan yeni sezona geçildiyse).
        public string PrevSeason;
        public int PrevApps, PrevContApps, PrevClubApps;
        public double PrevRating, PrevContRating;
    }

    /// <summary>Tatilde alınan ligin fotoğrafı (yalnızca okuma): dönüşte normal güncelleme gibi işlenir.</summary>
    internal sealed class HolidaySnapshot
    {
        public string Date;      // yyyy-MM-dd
        public string Season;
        public bool InSeason;
        public string Why;
        public List<PlayerSnapshot> Players = new();

        private static readonly System.Text.Json.JsonSerializerOptions Json = new System.Text.Json.JsonSerializerOptions { IncludeFields = true };
        public string ToJson() => System.Text.Json.JsonSerializer.Serialize(this, Json);
        public static HolidaySnapshot FromJson(string json)
        {
            try { return System.Text.Json.JsonSerializer.Deserialize<HolidaySnapshot>(json, Json); }
            catch (Exception) { return null; }
        }
    }

    internal sealed class NatResult
    {
        public string Tournament { get; set; }
        public int Year { get; set; }
        public string Team { get; set; }
        public int Age { get; set; }
        public int Ca { get; set; }
        public int Apps { get; set; }
        public double Rating { get; set; }
        public double Expected { get; set; }
        public int Award { get; set; }
    }

    internal sealed class NatRow
    {
        public string Name { get; set; }
        public int Apps { get; set; }
        public double Rating { get; set; }
    }

    /// <summary>İki güncelleme arasındaki maçlar.</summary>
    internal sealed class Window
    {
        public int Apps { get; set; }
        public int Minutes { get; set; }
        public double Rating { get; set; }
        // Kullanıcı (30.11.2026): sakatlık/yedek dönemleri formsuz sayılmaz, hiç hesaba katılmaz.
        public bool Injured { get; set; } // bu dönemde sakatlıkta gün geçirdi: maçları forma katılmaz
        public bool Benched { get; set; } // maç başına < 45 dk (çoğunlukla yedekten): dönem değerlendirilmez
        public int ContApps { get; set; } // bu dönemde oynanan kıta kupası maçı
        public int ClubApps { get; set; } // bu dönemde kulübün bütün resmi maçları (maç başına dakika için)
        public int CupApps { get; set; }  // bu dönemde oynanan yerel kupa maçı (forma Settings.CupWeight ağırlığıyla girer)
        public double CupRating { get; set; } // o maçların ortalama puanı
    }

    internal sealed class PlayerState
    {
        public string Name { get; set; }
        public int Apps { get; set; }
        public int Minutes { get; set; }
        public double RatingSum { get; set; }
        public int DaysMissed { get; set; }
        public string LastSeen { get; set; }   // son görüldüğü okuma (yyyy-MM-dd); iki sezon görülmeyen oyuncu sezon devrinde silinir
        public string Club { get; set; }       // son okumadaki kulüp (aynı lig içi transfer/kiralık: pencere yeniden temel alınır)
        public List<Window> Windows { get; set; } = new();
        public double Acc { get; set; }        // birikmiş baskı; ±1'e ulaşınca 1 CA
        public int SeasonNet { get; set; }     // bu sezonki toplam CA değişimi
        public int BlockedUps { get; set; }    // PA tavanına takılan artışlar (geç patlama sinyali)
        public int BlockedDowns { get; set; }
        // Oyuncu sayfası (Haziran 2027: "her oyuncunun sayfası olsa, aylık formları olsa"): güncelleme başına kayıt, yeniden eskiye (en fazla 24).
        public List<MonthRecord> History { get; set; } = new();  // PA tavanındaki gençte oyunun geri aldığı düşüşler (potansiyel düşüşü sinyali)
        public int BadSeasons { get; set; }    // üst üste kötü sezon sayısı
        // Seri (kullanıcı, 01.12.2026: "sürekliliğin devamını ödüllendirelim veya cezalandıralım"): aynı yönde üst üste
        // değerlendirilen ay sayısı; beklentiye yakın ay seriyi bozmaz, duraklatır (üst üste ikincisi bitirir).
        public int StreakCount { get; set; }
        public int StreakDir { get; set; }
        public int StreakNear { get; set; }
        public double StreakSum { get; set; } // serideki dönemlerin |fark| toplamı (seri ödülünün kalitesi için)
        // Sezon boyu beklenti (maç ağırlıklı): sezon yarısı / sonu değerlendirmesi puanı bununla karşılaştırır (sezon sonundaki
        // CA'nın beklentisiyle değil: sezonda gelişenin çıtası sonradan yükselmesin).
        public double SeasonExpSum { get; set; }
        public int SeasonExpApps { get; set; }
        // FMDY'nin kendi sezon lig toplamı (dönemlerden): aynı ligde kulüp değiştirince oyunun satırı yalnızca yeni kulübü verir
        // (Corum test, Tom Rothe: Union 15 maç 7,08 + Freiburg 13 maç 6,59 -> sezon sonu yalnızca Freiburg'la −4).
        // Genç düşüşünde tavan denemesi (Settings.PaCutMode): grup (0 yok, 1 tavanı da iner, 2 kontrol), deneme başından beri FMDY'nin
        // net düşüşü (≤ 0) ve şu an kesilmiş duran PA.
        public int TrialGroup { get; set; }
        public int TrialNet { get; set; }
        public int PaCut { get; set; }
        public int SeasonPaRaised { get; set; } // bu sezon tavanda iyi oynadığı için verilen PA (sezon sonu düzeltmesinde geri alınabilir)
        public bool LoanedOut { get; set; }   // son okumada lig dışında kiralıktı (dönüşte ilk okuma yalnızca temel)
        public string SeasonCup { get; set; } // bu sezon takımında görülen son Avrupa kupası (CL/EL/KL); sezon dönünce silinir
        public int SeasonLeagueApps { get; set; }
        public double SeasonLeagueRatingSum { get; set; }
        public int VirtualCa { get; set; }     // oyuna henüz yazılmamış (kuru çalıştırma ya da bekleyen) CA farkı
        public int VirtualPa { get; set; }
        public int? LastCa { get; set; }       // son güncellemede oyunda okunan CA (oyunun kendi gelişimini ayırmak için)
        public int LastWritten { get; set; }   // son güncellemede bizim oyuna yazdığımız CA farkı
        public uint Uid { get; set; }          // oyuncunun oyun kimliği (yüklemede yazılanları bellekten doğrulamak için)
        public int ContApps { get; set; }      // son güncellemedeki sezonluk kıta kupası maçı
        public int ClubApps { get; set; }      // son güncellemedeki kulübün bütün resmi maçları (dakika oranı için)
        // Yerel kupa temeli: son güncellemedeki sezonluk maç ve puan toplamı. null = temel yok (eski durum dosyası): ilk okuma
        // yalnızca temel alır, sezonun o güne kadarki kupa maçları tek döneme yığılmaz. Sezon devrinde 0.
        public int? DomApps { get; set; }
        public double DomRatingSum { get; set; }
        // Kıta kupası ön elemeleri (kullanıcı, 30.11.2026: play-off öncesi ön elemeler sayılmaz): 1 Temmuz - 17 Ağustos arasında
        // görülen son sezonluk kıta kupası toplamı; o sezonun kıta formundan düşülür.
        public int ContQualApps { get; set; }
        public double ContQualSum { get; set; }
        public int ContQualYear { get; set; }
        public List<NatResult> NatResults { get; set; } = new(); // milli turnuva geçmişi (rapor için)
        public Dictionary<string, NatRow> NatSeen { get; set; } = new(); // milli turnuva: son görülen satır (ad|yıl)
        public Dictionary<string, int> NatGiven { get; set; } = new();   // milli turnuva: verilen ödül (ad|yıl -> CA)
    }

    /// <summary>Bir güncellemenin oyuncu kaydı (oyuncu sayfasındaki aylık tablo).</summary>
    internal sealed class MonthRecord
    {
        public string Date { get; set; }      // yyyy-MM-dd (güncelleme tarihi)
        public int Apps { get; set; }         // bu dönemdeki lig maçı
        public int Minutes { get; set; }
        public double Rating { get; set; }    // bu dönemin lig puanı
        public double? Expected { get; set; } // beklenen puan
        public int Delta { get; set; }        // bu güncellemede değişim (+/−)
        public int ContApps { get; set; }
        public int CupApps { get; set; }      // bu dönemdeki yerel kupa maçı
        public bool Benched { get; set; }
        public bool Injured { get; set; }
        // Kararın dayandığı form (kullanıcı, Aralık 2026: "tabloya bakan neden güçlendiğini anlasın"): karar o ayın maçlarına değil
        // son ~10 maça (Windows) bakar. Eski kayıtlarda yok (null): oyuncu sayfası geçmişten yaklaşık hesaplar.
        public double? Form { get; set; }     // son ~10 maçın ağırlıklı puanı
        public double? Diff { get; set; }     // kararda kullanılan fark (form − beklenti, kıta kupası dahil)
        public int FormApps { get; set; }     // formdaki maç sayısı
        public string Note { get; set; }      // motorun gerekçesi (teknik; oyuncu sayfası sadeleştirir)
    }

    internal sealed class SaveState
    {
        public int HistoryVersion { get; set; } // 1: aylık kayıtlar öneri dosyalarından dolduruldu
        public bool MidSeasonDone { get; set; }  // bu sezonun sezon yarısı istikrar değerlendirmesi yapıldı
        public int NotDetailedYear { get; set; } // lig bu sezon (başlangıç yılı) oyunda ayrıntılı oynatılmıyor: atlanır, yerine sıradaki lig
        public int PaCutVersion { get; set; }    // 1: genç PA kesintisi gerçek nete geçti, eski kesintiler onarıldı (08.12.2026)
        public int NoTableCount { get; set; }    // hiç okunamamış ligde sezon içi (Eylül–Nisan) art arda kaç güncellemede lig tablosu yoktu
        public string NoTableMonth { get; set; } // son sayılan ay (yyyy-MM): aynı ayda ikinci kez sayılmaz
        public string Season { get; set; }
        public string LastUpdate { get; set; }    // yyyy-MM-dd (oyun tarihi)
        public string RetroApplied { get; set; }  // uygulanmış geriye dönük fark dosyası (bir kez)
        public string LastRead { get; set; }      // yyyy-MM-dd: ligin son eksiksiz tam okuması (ayda bir okuma kuralı)
        public string LastPaReview { get; set; }
        public int UpdatesThisSeason { get; set; }
        public string WritesSince { get; set; }   // oyuna yazma bu tarihte başladı (öncesindeki sanal farklar sıfırlandı)
        public string SeasonClosed { get; set; }  // bu sezonun kapanış (sezon sonu) güncellemesi yapıldı
        // 2: Apps/RatingSum yalnızca lig maçları (önceden kulübün bütün maçları); ilk 2. sürüm güncellemesi yeniden temel alır.
        public int StatsVersion { get; set; }
        public List<string> NatAwarded { get; set; } = new(); // ödülü verilmiş milli turnuvalar (ad|yıl)
        public List<string> NatReportOnly { get; set; } = new(); // yeniden hesaplanıp yalnızca rapora yazılacak (ödül değişmez)
        public int NatVersion { get; set; }
        public int AccVersion { get; set; }  // 1: sezon devrinde birikim sıfırlanıyor (eski kalıntılar bir kez temizlendi)  // 2: ödüller havuz modeliyle ve NatGiven kaydıyla (2028 ödülleri yeniden değerlendirildi)
        public Dictionary<string, PlayerState> Players { get; set; } = new();
    }

    internal sealed class Settings
    {
        // Kullanıcı (Mayıs 2032, "gücü ayarlanan oyuncu sayısı sezon boyunca çok az": 5000 oyuncudan 508'i, çoğu ±1) -> "Güçlü ayar"
        // seçildi. 2031/32 verisinin yeniden oynatılmasında: değişen oyuncu ~2,2 kat, |net|>=4 47 -> 357, en yüksek +6 -> +10.
        // Önceki değerler: Deadband 0,15, FullDiff 0,45, MinStep 0,15.
        public double Deadband = 0.08;        // beklentiye bu kadar yakınsa dokunma
        // Kullanıcı (30.11.2026): "orta yaş bile olsa sağlam fark yaratan +8 alsın; 10 ligde sezonda 1-2 tane". 0,55 -> 0,45 -> 0,30.
        public double FullDiff = 0.30;        // bu fark ve üstü tam adım sayılır
        // Kullanıcı (30.11.2026, Greenwood/Kökçü −3 "çok acımasız"): sınırın hemen dışında küçük başlasın (0,40 -> 0,15 -> 0,30).
        public double MinStep = 0.30;         // ölü bölgenin hemen dışındaki adım
        // 08.12.2026 (kullanıcı: "mütevazilikten biraz çıkalım, dengeyi bozmadan" -> orta seçenek; ardından "kullanıcı hangisini
        // istediğini seçsin"): General.Impact = Guclu iken 1,5 ve sezon sonu rampası 0,015 (ApplyImpact). sonn 2026/27-2028/29
        // yeniden oynatması: ortalama CA, yaş/lig ortalamaları ve 160+/175+ sayıları aynı; 3 sezonda +10 ve üstü 88 -> 133,
        // −10 ve altı 37 -> 67. Varsayılan (Standart) uzun süre test edilen 1,25 / 0,02.
        public double StepScale = 1.25;       // bütün aylık adımların katsayısı (03.12.2026: uçlar genişlesin; geri almak için 1)

        /// <summary>Etki gücü seçimi: "Stronger" (eski adıyla "Guclu") adımları ve sezon sonu sınırını genişletir; başka her değer Standard.</summary>
        public Settings ApplyImpact(string impact)
        {
            if (ConfigValues.Impact(impact) == ConfigValues.Stronger) { StepScale = 1.5; ReconcileRampStep = 0.015; }
            return this;
        }
        public double AccDecay = 0.5;         // "beklentiye yakın" oynanan her güncellemede eski birikim bu oranla söner
        public int FormMatches = 10;          // form penceresi (maç)
        public double WindowDecay = 0.6;      // eski pencerelerin ağırlık çarpanı
        // Karar eşiği (kullanıcı, 03.12.2026: "hep ilk 11 4 maçta, 70'te çıkan 5 maçta, yarım maç oynayan 6 maçta puanlansın;
        // son 20 dk girenler aynı kalabilir"). Eşik için her maç, maç başı dakikaya göre "kredi" verir (Engine.MatchCredit):
        // CreditFullMinutes+ dk = 1; altında her eksik dakika CreditSlope düşürür (70 dk 0,91 · 45 dk 0,70 · 30 dk 0,57).
        // 4 kredi: 80+ dk 4 maç, 60-79 dk 5 maç, 45-59 dk 6 maç, 30-44 dk 7-9 maç (MinMinutes ile). Önceki: 5 × min(1, dk/75) ve 180 dk
        // (yarım maç oynayana 9 maç gerekiyordu). Formun AĞIRLIĞI değişmedi (hâlâ dk/75): yalnızca "karar verilir mi" eşiği.
        public int MinMatches = 4;            // formda en az bu kadar maç kredisi
        public int MinMinutes = 250;          // formda en az dakika (6 yarım maç ≈ 270 dk; kısa girişlerle eşik aşılmasın)
        // Yerel kupa (kullanıcı, 03.12.2026: "lig maçı gibi ya da biraz daha hafif; kupanın etkisi lig maçı kadar güçlü değil ama
        // olsun, oyuncu boş durmuyor; en az maç kuralı normal haliyle geçerli olsun"): dönemin yerel kupa maçları forma, lig maçının
        // CupWeight'i kadar ağırlıkla girer; beklenti lig beklentisi (güçlü takımlar üst turda başlıyor, rakip hep zayıf değil).
        // Karar eşiğini (MinMatches kredisi) lig maçı gibi DOLDURUR (kullanıcı, aynı gün: "kupa maçı sayılsın anlamında dedim");
        // en az MinLeagueMatches tam lig maçı şartı durur (yalnızca kupayla karar olmaz).
        public bool DomesticCup = true;
        public double CupWeight = 0.6;
        public double CreditFullMinutes = 80; // maç başı bu dakika ve üstü tam kredi
        public double CreditSlope = 0.3 / 35; // 80 dk altında dakika başına kredi kaybı (45 dk -> 0,70)
        // Sezon tavanı (kullanıcı, 30.11.2026): "6 olmasın, daha fazla olsun ama tavana erişmek çok zor olsun,
        // her sene 1-2 oyuncu en fazla erişebilsin". İlk SoftStart değişiklik normal (1 birikim); sonra her ek
        // değişiklik için gereken birikim artar: 1 + SoftSlope × (|sezon net| − SoftStart + 1).
        public int SeasonCap = 12;            // sezonluk ± CA mutlak tavanı (03.12.2026: 10 -> 12, seri ödülüyle "4-5 sezonda bir 12-13")
        public int SoftStart = 3;             // bu kadar değişiklik normal eşikle
        public double SoftSlope = 0.0;        // Haziran 2027: 0,05 -> 0 (uçlar açılsın; ±10 sezon tavanı ve üst seviye zorluğu duruyor)       // 0,15 -> 0,05 (aynı karar): 3. puandan sonraki zorlaşma üçte bir

        /// <summary>Sezon net değişimi |net| iken aynı yönde bir sonraki ±1 için gereken birikim.</summary>
        public double SeasonNeed(int absNet) => absNet < SoftStart ? 1.0 : 1.0 + SoftSlope * (absNet - SoftStart + 1);
        // Yedek (kullanıcı, 30.11.2026): dönemler dakikaya göre ağırlıklı; yalnızca maç başına 30 dk altı (neredeyse hep kısa giriş)
        // dönem atlanır. Model örneğinde (beklenti) düzenli oyuncu sınırı 45 dk kalır.
        public double BenchedMinutesPerApp = 30;
        public double ModelMinutesPerApp = 45;
        // Sakatlık dönemi: dönemin en az InjuryShare'i (ve en az InjuryMinDays gün) sakatlıkta geçtiyse. İlk güncellemede
        // dönem sezon başından bugüne (aylar) olduğu için "1 gün sakatlık dönemi siler" olmasın (oyunda bulundu, 30.11.2026).
        public double InjuryShare = 0.3;
        public int InjuryMinDays = 7;
        // Telafi (kullanıcı, 30.11.2026: "sezonu full tatil yapsam bozuk mu olur?"): uzun bir aradan sonraki güncelleme,
        // dönemde oynanan maç sayısına göre birden fazla güncellemenin karşılığını verir (normal dönem ~3,5 maç).
        // Eklentinin bir kayıttaki ilk güncellemesi telafi almaz (yalnızca başlangıç).
        public double MatchesPerUpdate = 2.0; // gerçek sezon testi: 18 günde ~2 maç (3,5 tatille oynayanı cezalandırıyordu)
        public int IntervalDays = 18;         // normal güncelleme aralığı; telafi = dönem günü / bu (oyuncunun maçıyla sınırlı)
        public int MaxCatchUp = 8;
        public int MinDaysBetweenUpdates = 14;
        public int PaReviewDays = 150;        // sezonda ~2 PA değerlendirmesi
        public int PaBlockedNeeded = 3;       // PA artışı/düşüşü için tavana takılan artış/düşüş sayısı (değerlendirme dönemi ~5 ay)
        // Mayıs 2032 (Oumar Tamba: CA=PA=160, 9 ayda yazılan -13'ü oyun her ay geri aldı): bu yaşa kadar CA'sı PA'sının en fazla 1
        // altında olan oyuncunun düşüşü CA'ya yazılmaz (oyun gelişimle geri alır), düşüş sinyali sayılır; PA değerlendirmesinde
        // PaBlockedNeeded sinyal varsa PA (ve CA) -2, iki katıysa -3. Kullanıcı: "PA belli süre boyunca performansa göre değişmeli".
        public int PaDropMaxAge = 24;
        // Deneme sonucu (yeni 2aytest 2026/27, 193 deneme / 192 kontrol): düşüşten sonra dönem başına oyun gelişimi +0,69 / +0,93
        // (düşmeyen genç ~+0,4..0,7): geri doldurmanın kabaca yarısını önlüyor -> kullanıcı: "evet, herkese aç" (03.12.2026).
        public int PaCutMode = 2;             // genç düşüşünde tavan: 0 kapalı (kesilen geri verilir), 1 deneme (yarısı), 2 herkes
        public bool YoungPaTwoWay = true;     // genç PA'sı FMDY'nin net CA değişimini iki yönde izler (10.12.2026); false = yalnızca düşüşte keser
        public int BadSeasonNet = -3;         // sezon net CA bu ve altıysa "kötü sezon"
        public double DefaultSlope = 0.010;   // CA başına beklenen puan artışı (yedek değer)
        public int ModelMinApps = 5, ModelMinMinutes = 270, ModelMinPlayers = 30, GroupMinPlayers = 12;
        public int ForgetAfterDays = 730; // bu kadar gün hiçbir okumada görülmeyen (bekleyen değişikliği olmayan) oyuncu durumdan silinir
        public int ModelMinSample = 20, GkGroupMinPlayers = 8; // beklenti için en az örnek; kaleci modeli için en az kaleci
        public bool TeamModel = true;  // beklentide takım gücü (takım içi + takımlar arası eğim; 10.12.2026). false = eski tek eğim
        public bool ModelWithoutOwnChanges = true; // lig modeli FMDY'nin kendi (son 24 ay) değişimleri çıkarılmış CA ile kurulur (yıldız sapması, 10.12.2026)
        public int TeamMinPlayers = 5, TeamModelMinTeams = 8; // takım gücü için takımın en az düzenli oyuncusu (azsa o takımda tek eğim)
        public double ExpectFloorQuantile = 0.05; // beklenti tabanı: model örneğinin (düzenli oyuncular) CA'sının bu dilimi ...
        public double ExpectFloorMargin = 10;     // ... eksi bu kadar CA
        public bool DryRun = true;            // true: CA oyuna yazılmaz, fark durum dosyasında birikir

        // Kullanıcı (30.11.2026): "CA artırmada biraz daha bonkör olabiliriz; 25 yaşında, CA'sı çok yüksek olmayan,
        // mükemmel sezon geçiren biri sezon sonunda +10 alabilmeli (PA da biraz); ama ligine göre: Süper Lig'de 160 CA
        // biri için +10 neredeyse imkânsız." -> orta yaş artış ağırlıkları yükseltildi (25-27: 0,60->0,75; 28-29: 0,40->0,50),
        // olağanüstü form bonusu (MaxStrength) ve lig içi konum freni (Standing) eklendi.
        // Kullanıcı (30.11.2026, ikinci karar): 25-27 0,65; 30-32 0,35; 33+ 0,20.
        // Kullanıcı (30.11.2026, Salah örneği + backtest): 30-32 0,35 -> 0,50; 33+ 0,20 -> 0,35 (lig dengesi korunuyor:
        // 2027/28 artan 38 / düşen 40; 0,60/0,50 enflasyon başlatıyordu).
        // Haziran 2027 (kullanıcı: "gençlerde çok az kolaylaştırma; +7'ler var ama 9-10 yok, uçları bir tık artır"): adımlar ~%15
        // büyüdü (yükseliş 0,65->0,75, 28-32 0,50->0,60, 33+ 0,35->0,40; düşüş 0,60->0,70, 24 ve altı 0,55), sezon yükü kaldırıldı.
        // 2026/27 yeniden oynatması: +8..+9 6 oyuncu, ±5..7 27->73, 22-24 yaş 201↑/195↓.
        public double Up30 = 0.60, Up33 = 0.40; // 30-32 ve 33+ artış çarpanları (backtest ile denenebilir)
        // Kasım 2026 (yeni kariyer: ≤21 46↑/10↓, 22-24 104↑/43↓; oyun gençleri zaten geliştiriyor) kullanıcı: "gençler de herkes kadar
        // güçlensin, daha çok güçlenmesin" -> 24 ve altı 25-27 ile aynı (önce 1,00 / 0,85).
        public double AgeUp(int age) =>
            age <= 27 ? 0.75 : age <= 29 ? 0.60 : age <= 32 ? Up30 : Up33;

        /// <summary>Beklentinin çok üstü/altı: adım gücü 1'in üstüne çıkabilir (FullDiff'te 1, sonra artar).</summary>
        public double MaxStrength = 1.5;

        /// <summary>Lig içi konum freni (yalnızca artışta): z = (CA − lig ort. CA) / lig CA std. sapması.
        /// z ≤ StandingStart: 1; sonra 1 / (1 + StandingStrength × (z − StandingStart)²): z=2 -> 0,5, z=3 -> 0,2.</summary>
        public double StandingStart = 1.0;
        public double StandingStrength = 1.0;
        // Ligin üst seviyesindeki oyuncu: sezonun n. artışı için ek zorluk (h = 1 − Standing ile çarpılır). 1-2 normal.
        public double StarHard3 = 1.5, StarHard4 = 4, StarHard5 = 10, StarHard6 = 25;
        // Mutlak CA zorluğu (kullanıcı, Haziran 2032: "160'ta biraz, 170'te biraz daha (160 ile 180 arası), 180'den sonra artır,
        // 190'dan sonra bir daha artır" — Lamine Yamal 195 CA +4 alıyordu). Kademeler arası doğrusal. 180 üstü kısım yalnızca
        // yükselişte (düşüşte en fazla 0,95); 180 üstünde +2 de zorlaşır (StarHard2High).
        public double[] AbsHardCa = { 145, 160, 170, 180, 190, 200 };
        public double[] AbsHardH = { 0, 0.40, 0.70, 0.95, 1.95, 4.95 };
        public double StarHard2High = 0.5;
        // Kullanıcı: "190 üstünde artışı tamamen kapatalım, 190 üstü adamın her şeyi yapmasını bekleriz" -> CA bu ve üstündeyse
        // hiçbir artış yok (aylık, PA değerlendirmesi, milli ödül); düşüş açık.
        public int UpBlockCa = 190;
        public int ReconcileMinApps = 10;
        public double ReconcileRampStep = 0.02; // (Guclu: 0,015) sezon sonu: ölü bölge dışında her 0,02 fark izin verilen toplamı 1 artırır
        public int ReconcileMaxDropAbove = 3;   // sezon sonu: sezonu beklentinin üstünde kapatan kapanış güncellemesinde en fazla bu kadar düşer (08.12.2026)
        public double ReconcileSignBand = 0.03; // sezon sonu: ölü bölge içinde bu kadar üstte/altta kapatan ters yönde ±1 ile kalmaz
        // Rotasyon (iki sezon incelemesi: maç başı <60 dk oynayanlar 2027/28'de −242; puanları tam maç beklentisiyle ölçülüyordu;
        // gerçek fark 45-60 dk −0,08, 60-75 −0,05, 75-85 −0,01, 85+ +0,01): beklenti − MinutesExpectK × (1 − dk/maç ÷ FullMatchMinutes).
        // 2aytest 2027/28 yeniden ölçüm (03.12.2026; 3582 oyuncu, tam oynayanlardan lig+mevki CA doğrusu, artık dk bandına göre):
        // 26 dk −0,157, 40 −0,131, 49 −0,087, 60 −0,086, 70 −0,059, 81 −0,021 (85+ = 0). 0,20 / 85 dk 60-79 dk bandında ~0,025
        // eksik düzeltiyordu (o bant 162 artan / 211 düşen, net −87). 0,23 / 90 dk bütün bantlarda ±0,01 içinde.
        public double MinutesExpectK = 0.23;
        public double FullMatchMinutes = 90;
        // Seri (kullanıcı, 01.12.2026; 2026/27 yeniden oynatmasında "yumuşak seri" seçildi): aynı yönde 1., 2., 3., 4.+ ay adımı.
        public double[] StreakMult = { 1.0, 1.10, 1.20, 1.30 };
        // İki ayda bir güncelleme (03.12.2026): seri bonusu yok. Kullanıcı: "en az 2 ay istikrar göstersin ki hak etsin" — iki aylık dönem
        // istikrarı zaten ölçüyor. Öykünme (bos test üç sezon, dönem puanı − beklenti): iki aylık düzen +0,15..0,30 bandına aylığa göre
        // %18-32 fazla veriyor (korelasyon 0,73-0,78 -> 0,80-0,85); seri 1,2/1,3 bunu |≥5|'te ~%40 daha büyütüp gürültüyü artırıyordu.
        // 03.12.2026 (kullanıcı: seri ödülü, "evet, uygula"): yeniden açıldı, kalite katsayısıyla; ayrıntı Engine.Apply.
        public double[] StreakMult2 = { 1.0, 1.15, 1.30, 1.45 };
        public double StreakQuality = 0.3, StreakQualityFrom = 0.12, StreakQualitySpan = 0.10;
        public int UpdateMonths = 1;          // güncelleme sıklığı (ay): eklenti ayarından (General.UpdateEveryMonths)
        // İki aylık dönemde sakatlık: dönem tatil sayılmaz (75 gün), yalnızca dönemin yarısı sakat geçtiyse atlanır (iki ayın maçları
        // tek sakatlık yüzünden kaybolmasın; aylık düzende %30).
        public int HolidayDays2 = 75;
        public double InjuryShare2 = 0.5;
        // Sezonun ilk güncellemesinde telafi yalnızca dönemde en az bu kadar lig maçı varsa (iki aylık ilk dönem ~8 maç; az maç gürültülü).
        public int SeasonFirstCatchUpApps = 6;
        public double StreakNearDecay = 0.8;
        public int StreakMaxNet = 4;          // seri bonusu sezon toplamı bunun altındayken (tavan nadir kalsın)  // seri sürerken beklentiye yakın ay: birikim yarıya değil bu kadarına iner
        // İstikrar (kullanıcı: "sezon yarısı ve sonu olarak ayarlayalım"): sezonu (ya da ilk yarısını) beklentinin belirgin üstünde/
        // altında geçirip hiç değişmemiş düzenli oyuncuya ±1. Yalnızca düzenli oynayan (maç başı 60+ dk): yeniden oynatmada herkese
        // uygulanınca sezon yarısında 335 −1 / 56 +1 (çoğu rotasyon oyuncusu, tam maç beklentisiyle ölçüldüğü için düşük görünüyor).
        public double ConsistencyDiff = 0.15;
        public int ConsistencyMidApps = 8, ConsistencyEndApps = 15;
        public int MinLeagueMatches = 3;      // formda en az bu kadar tam lig maçı (yalnızca Avrupa maçlarıyla karar olmasın)
        public double RegularMinutesPerApp = 60;
        // Sakatlık dönemi yalnızca normal (tatil olmayan) dönemde: aylık güncellemede dönem 28-31 gün (eski sınır 18 × 1,5 = 27 gün
        // olduğu için sakatlık filtresi hiç çalışmıyordu; 2026/27'de 32.296 aylık kayıtta 0).
        public int HolidayDays = 45;
        public double LostWriteShare = 0.8;   // yazılanların bu kadarı eski değerindeyse "kayıt yapılmadan çıkıldı" sayılır     // sezon sonu uzlaştırma için en az lig maçı
        public int ExpectCapCa = 185;         // beklenen puan bu CA'dan sonra artmaz (kullanıcı: önce 180, sonra "185 üstü sabitle")
        public double AbsHardUp(int ca)
        {
            if (ca <= AbsHardCa[0]) return 0;
            for (int i = 1; i < AbsHardCa.Length; i++)
                if (ca <= AbsHardCa[i])
                    return AbsHardH[i - 1] + (AbsHardH[i] - AbsHardH[i - 1]) * (ca - AbsHardCa[i - 1]) / (AbsHardCa[i] - AbsHardCa[i - 1]);
            return AbsHardH[AbsHardH.Length - 1];
        }
        public double AbsHard(int ca) => Math.Min(0.95, AbsHardUp(ca));
        public double StarHard(int n) => n <= 2 ? 0 : n == 3 ? StarHard3 : n == 4 ? StarHard4 : n == 5 ? StarHard5 : StarHard6;
        public double Standing(double z) => z <= StandingStart ? 1.0 : 1.0 / (1.0 + StandingStrength * (z - StandingStart) * (z - StandingStart));

        // Kullanıcı (30.11.2026): "yaşlı biri form tutamadıysa gücünü neden aşırı düşürüyoruz?" Oyun yaşlıları zaten
        // kendisi düşürüyor (testte 32 yaş −4 CA, müdahalesiz) -> çifte ceza olmasın: 25 yaştan sonra düşüş herkese aynı.
        // Gençte hafif (kötü dönem çoğunlukla tecrübesizlik).
        // Aralık 2026 (kullanıcı onayı, denge incelemesi): 33+ düzenli oyuncuda belirgin iyi sezon +2,55 / belirgin kötü −4,11 (artış
        // 0,40, düşüş 0,70) -> düşüş 0,50: −3,00 ("oyun yaşlıları zaten düşürüyor, çifte ceza olmasın"). 28-32 dengeli (+3,41 / −3,86).
        public double Down33 = 0.50;
        public double AgeDown(int age) => age <= 24 ? 0.55 : age >= 33 ? Down33 : 0.70; // Kasım 2026 herkes 0,60; Haziran 2027 gençlerde çok az kolay

        // Turnuvalar (kullanıcı kararları, 30.11.2026):
        // Avrupa kupası maçı formda lig maçının 1,5 katı; Avrupa formu sezonun tüm kıta kupası maçlarından (en az 3 maç),
        // beklentisi ligin kıta kupası oynayanlarından ayrı kurulur; ağırlığı form penceresindeki kıta kupası maçı kadar.
        public bool Balance = true;           // lig içi denge (üstte/altta kalan sayısı eşit)
        public bool BandBalance = true;       // CA seviyesi (z bandı) başına denge: bandın medyan farkı 0 (Haziran 2032)
        public int BandMinPlayers = 10;
        public bool GkBalance = true;         // kalecilerde ayrıca üstte/altta kalan sayısı eşit (02.12.2026, kaleci kayması)
        public int GkBalanceMin = 8;          // bu güncellemede değerlendirilen en az kaleci (mevki dengesinde de en az oyuncu)
        public bool GroupBalance = true;      // defans / orta saha / forvet de kendi aralarında (02.12.2026, forvet kayması)
        public double ContWeight = 1.5;
        public double ContMaxShare = 1.0 / 3;  // Avrupa maçlarının form içindeki en fazla payı
        public double GainExpectK = 0.015;     // son 12 ayda FMDY'den gelen her ±1 CA beklentiyi bu kadar oynatır (0,025 uçları fazla törpüledi)
        // Gerçek kupa (02.12.2026, oyundan: takımın CurrentComp listesi). Kupa zorluğu: oyuncuların Avrupa − lig puanı ortalaması
        // 2026/27 ŞL −0,031 / AL +0,023 / KL +0,070, 2027/28 ŞL −0,039 / AL +0,019 / KL +0,080 -> Avrupa beklentisi = lig beklentisi + bu.
        // KL 0,075 -> 0,045 (02.12.2026, kullanıcı: "evet, dene"): bos test üç sezon KL Avrupa − beklenti −0,020/−0,050/−0,050 (ŞL ve AL
        // ~−0,015), KL oyuncuları aynı lig performansındaki akranlarından −0,22/−0,30/−0,23 geride. Yeniden oynatma (0,045): akrana göre
        // −0,06 -> +0,04, −0,35 -> −0,14, −0,32 -> −0,25; 0,035 ek kazanç getirmedi. KL yine ŞL'den az değerli (değer ×1,25 / ×2,2).
        public double CupUpCL = -0.035, CupUpEL = 0.02, CupUpKL = 0.045;
        // Lig gücü payı (03.12.2026): 2aytest 3 sezon, 10 lig, 9.940 Avrupa satırında (≥3 maç) "Avrupa puanı − beklenti" ligin
        // ortalama CA'sıyla doğrusal: CA 115 −0,083 (Yunanistan, Belçika), 120 −0,06 (Türkiye, Portekiz), 140 +0,03, 145 +0,05
        // (İngiltere); her sezon aynı sıra. Pay = eğim × (lig ortalama CA − 133), en fazla ±0,10.
        public double ContLeagueSlope = 0.0045, ContLeagueRefCa = 133, ContLeagueMax = 0.10;
        // Sezon başı çıtası + sezon içi tavan (03.12.2026, kullanıcı onayı). Yeniden oynatma (2aytest üç sezon, seri ödülüyle):
        // kapanışta |düzeltme| ≥ 4: 2028/29 95 -> 8, 2027/28 76 -> 5, 2026/27 75 -> 3; ≥ +10 0 -> 8 / 1 -> 3 / 1 -> 6; korelasyon
        // 0,77 -> 0,76 / 0,77 / 0,79 (aynı); toplam +133 -> +191 (uçtakiler, beklentiye yakınlarda +0,07 -> +0,10).
        public bool SeasonBar = true;         // sezon farkı sezon başı çıtasıyla (Engine.BarAdj)
        public int RunCapMargin = 1;          // sezon içi tavan: kapanışın izin vereceği + bu kadar (−1 = kapalı)
        public int RunCapMinApps = 8;         // sezon içi tavan bu kadar lig maçından sonra
        // Avrupa'nın lig farkını oynatabileceği en büyük miktar (03.12.2026: "Avrupa lige destekçi gibi olması lazım"); kupa bilinmiyorsa KL.
        public double ContShiftCL = 0.15, ContShiftEL = 0.12, ContShiftKL = 0.10;
        // Kupa değeri (kullanıcı: "Avrupa ekstra yorgunluk ve vitrin, iyi oynayan ödüllendirilsin; Şampiyonlar Ligi Konferans'tan
        // değerli"): iyi Avrupa farkı (> 0) kupaya göre çarpılır; kötü Avrupa farkı çarpılmaz.
        public double CupValueCL = 2.2, CupValueEL = 1.6, CupValueKL = 1.25;
        public int ContQualEndMonth = 8, ContQualEndDay = 17; // bu tarihten önceki kıta kupası maçları (ön elemeler) sayılmaz
        public int ContMinApps = 3;
        public int ContModelMinPlayers = 10;
        // Milli turnuva (Dünya Kupası, Avrupa Şampiyonası, Copa América; elemeler ve dostluk hariç): turnuva bitince tek
        // seferlik ödül, en fazla ±3, en az 3 maç. Ödül günü: turnuva yılının NatAwardMonth/NatAwardDay'i (finaller ~20 Temmuz).
        public int NatMinApps = 3;
        public int NatMaxAward = 3;
        // İlk deneme (AŞ/Copa 2028): ölü bölge 0,15 / adım 0,15 ile turnuvada oynayanların %75'i değişti (3-5 maçlık ortalama
        // çok oynak: artık SS 0,26). Kullanıcı "çoğu 0 ya da ±1" istedi -> 0,30 / 0,20 (havuzda ~%78 sıfır, ±3 ~%1).
        public double NatDeadband = 0.30;
        public double NatStep = 0.20;         // ölü bölgeden sonra her 0,20 puan 1 CA (yaş/konum çarpanlarından önce)
        public int NatAwardMonth = 7, NatAwardDay = 25;
        public int NatModelMinPlayers = 20;   // havuzda (bütün ligler) bundan az oyuncu varsa varsayılan eğim
        public double NatDefaultSlope = 0.0075; // AŞ 2028: 0,0077, Copa 0,0071 (272 + 108 oyuncu)
    }

    internal sealed class Proposal
    {
        public PlayerSnapshot P;
        public int? Ca, Pa;          // etkin değerler (oyun + kuru çalıştırma farkı)
        public int Matches, FormMinutes;
        public double? Form, Expected, Diff;
        public int ContMatches;                   // form penceresindeki kıta kupası maçı (ağırlık)
        public int CupMatches;                    // form penceresindeki yerel kupa maçı
        public double? CupForm;                   // o maçların ortalama puanı (gerekçe için)
        public double FullMatches;                // formdaki "tam maç" karşılığı (dakikaya göre; en az MinMatches)
        public int ContApps;                      // sezonluk kıta kupası maçı (ön elemeler hariç)
        public double? ContForm, ContExpected;    // sezonluk kıta kupası ortalaması ve beklentisi
        public string Cup;                        // takımın bu sezonki Avrupa kupası (CL/EL/KL), bilinmiyorsa null
        public double? LeagueDiff;                // yalnızca lig formunun farkı (Diff = lig + kıta birleşik)
        public bool ContUsed;                     // kıta formu bu güncellemede farka girdi
        public int DeltaCa, DeltaPa;
        public double Acc;
        public string Reason;
        public int? GameDelta;       // son güncellemeden bu yana oyunun kendi gelişiminin verdiği CA (bizim yazdığımız hariç)
        public string Written;       // oyuna yazıldıysa ya da yazılamadıysa açıklama
        public int? NewCa => Ca + DeltaCa;
        public int? NewPa => Pa + DeltaPa;
    }

    internal sealed class LeagueModel
    {
        public double Slope;
        public bool SlopeFitted;
        public int Players;
        public int MinSample = 20; // beklenti için en az örnek (Settings.ModelMinSample)
        public double CaSd; // ligin CA standart sapması (konum freni için)
        public readonly Dictionary<PosGroup, (double rating, double ca, int n)> Groups = new();
        public (double rating, double ca, int n) All;

        public double MeanShortfall; // model örneğinin ortalama eksik dakika oranı (dakika düzeltmesi buna göre ortalanır)
        public double FloorCa; // beklentinin hesaplandığı en düşük CA (ligde düzenli oynayanların en zayıf %5'i); 0 = taban yok

        // Takım gücü terimi (BuildModel): takım içi eğim, takımlar arası eğim, takımların düzenli oyuncularının ort. CA'sı.
        public bool TeamFitted;
        public double SlopeIn, SlopeTeam;
        public readonly Dictionary<string, double> TeamMean = new(StringComparer.Ordinal);

        /// <summary>Oyuncunun kendi CA değişiminin beklentiye etkisi (aynı takımda): takım modeli varsa takım içi eğim.</summary>
        public double OwnSlope(string team) => TeamFitted && team != null && TeamMean.ContainsKey(team) ? SlopeIn : Slope;

        public double? Expected(PosGroup group, int ca, string team = null)
        {
            // 10.12.2026 denetim (küçük ligler): çok küçük örneklemde ya da kalecilere yeterli kaleci yokken (saha oyuncularının
            // ortalamasıyla kıyaslanıp her sezon geriliyorlardı) beklenti yok: o dönem değerlendirilmez.
            if (All.n < MinSample) return null;
            if (group == PosGroup.GK && !Groups.ContainsKey(PosGroup.GK)) return null;
            var g = Groups.TryGetValue(group, out var found) ? found : All;
            if (g.n == 0) return null;
            if (TeamFitted && team != null && TeamMean.TryGetValue(team, out var tm))
                return g.rating + SlopeIn * (Math.Max(ca, FloorCa) - tm) + SlopeTeam * (tm - g.ca);
            return g.rating + Slope * (Math.Max(ca, FloorCa) - g.ca);
        }

        /// <summary>Kıta kupası beklentisi: ligin kıta kupası oynayanlarının ortalaması + aynı eğim (yeterli oyuncu yoksa null).</summary>
        public (double rating, double ca, int n) Cont;
        public double? ContExpected(int ca) => Cont.n == 0 ? null : Cont.rating + Slope * (Math.Max(ca, FloorCa) - Cont.ca);    }

    internal sealed class UpdateResult
    {
        public DateTime Date;
        public string Season;
        public bool Committed;
        public string NotCommittedReason;
        public bool SeasonRolledOver, PaReviewed;
        public double BalanceShift;               // lig içi denge kayması (beklentiye eklendi)
        public int UpdateNumber;
        public LeagueModel Model;
        public readonly List<Proposal> Proposals = new();
    }
}
