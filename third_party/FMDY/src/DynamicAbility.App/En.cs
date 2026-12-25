using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

namespace DynamicAbility.App
{
    /// <summary>
    /// Uygulama İngilizce (kullanıcı, 04.12.2026: "uygulamayı İngilizceye çevir"). Eklentinin yazdığı veriler (panel dosyaları,
    /// canlı durum, günlük) Türkçe kalır: uygulamanın mantığı o sözcüklere bakar (sütun adları, "▲", "Lig (" ...). Bu sınıf yalnızca
    /// GÖSTERİMDE çevirir: bilinen etiketler birebir, oyuncu sayfası ve gerekçe cümleleri kalıpla, kalan sözcükler sözlükle.
    /// Bilinmeyen metin (kulüp, lig, ülke, mevki adları: oyunun kendi dilinde) olduğu gibi kalır.
    /// </summary>
    internal static class En
    {
        private static readonly Dictionary<string, string> Exact = new(StringComparer.Ordinal)
        {
            // Sekmeler ve tablo başlıkları (eklentinin ve uygulamanın ürettiği)
            ["Sezon"] = "Season", ["Yükselenler"] = "Risers", ["Düşenler"] = "Fallers", ["Bu ay"] = "This period", ["Bu dönem"] = "This period",
            ["Formdakiler"] = "In form", ["Takımlar"] = "Teams", ["Oyuncular"] = "Players", ["En formdakiler"] = "Top form",
            ["Formdan düşenler"] = "Out of form", ["İzlediklerim"] = "Watchlist", ["Sezonlar"] = "Seasons", ["Hikayeler"] = "Stories",
            ["Oyuncu"] = "Player", ["Takım"] = "Team", ["Yaş"] = "Age", ["Mevki"] = "Position", ["Maç"] = "Apps",
            ["Puan / beklenti"] = "Rating / exp.", ["Son form"] = "Recent form", ["Sezon gelişimi"] = "Season growth",
            ["Dakika"] = "Minutes", ["Sezon puanı"] = "Season rating", ["Gelişen"] = "Improved", ["Gerileyen"] = "Declined",
            ["Formdaki"] = "In form", ["Ay"] = "Period", ["Ayın puanı"] = "Rating", ["Ayın formu"] = "Form",
            ["Son maçlar (karar)"] = "Recent matches (decision)", ["Beklenti"] = "Expected", ["Karar"] = "Decision", ["Neden"] = "Why",
            ["Lig"] = "League", ["Puan"] = "Rating", ["Turnuva formu"] = "Tournament form", ["Sonuç"] = "Result", ["Turnuva"] = "Tournament",
            ["Gelişim"] = "Growth", ["Hikaye"] = "Story", ["Toplam"] = "Total", ["Gidişat"] = "Outlook", ["Gör"] = "View",
            ["Milli turnuvalar"] = "International tournaments", ["Tüm ligler"] = "All leagues",
            // Sezon raporu
            ["Sezon raporu"] = "Season review", ["Bu sezon"] = "This season", ["Sezonun enleri"] = "Season awards", ["Lig lig"] = "By league",
            ["Ödül"] = "Award", ["En çok gelişen"] = "Most improved", ["En çok gerileyen"] = "Most declined", ["Fark"] = "Diff.",
            ["En istikrarlı yükseliş"] = "Steadiest rise", ["Beklentisini en çok aşan"] = "Most above expectation", ["Hayal kırıklığı"] = "Disappointment",
            ["Genç yıldız (21 yaş ve altı)"] = "Young star (21 and under)", ["Yaşına rağmen (31 yaş ve üstü)"] = "Defying age (31 and over)",
            ["Avrupa'nın yıldızı"] = "Star of Europe", ["Her sezon yükseldi"] = "Rose every season", ["Her sezon geriledi"] = "Declined every season",
            ["Yön değiştirdi"] = "Changed direction", ["Toplamda en çok gelişen"] = "Most improved overall", ["Toplamda en çok gerileyen"] = "Most declined overall",
            ["Bu sezon için henüz yeterli veri yok."] = "Not enough data for this season yet.", ["Lig verisi yok."] = "No league data.",
            ["Hikayeler için en az iki sezonluk kayıt gerekir."] = "Stories need records from at least two seasons.",
            ["Son güncellemede değişen oyuncu yok."] = "No player changed in the last update.",
            ["Şampiyonlar Ligi"] = "Champions League", ["Avrupa Ligi"] = "Europa League", ["Konferans Ligi"] = "Conference League",
            // Kutucuklar
            ["Bu ay güçlenen"] = "Up this period", ["Bu ay gerileyen"] = "Down this period", ["Bu dönem güçlenen"] = "Up this period",
            ["Bu dönem gerileyen"] = "Down this period", ["Sezonda gelişen"] = "Improved this season", ["Sezonda gerileyen"] = "Declined this season",
            // Boş liste ve uyarı metinleri
            ["Bu listede kimse yok."] = "Nobody in this list.", ["Takım bilgisi yok."] = "No team data.",
            ["Bu sezon henüz kimse değişmedi."] = "Nobody has changed yet this season.",
            ["Bu sezon henüz gelişen oyuncu yok."] = "No player has improved yet this season.",
            ["Bu sezon henüz gerileyen oyuncu yok."] = "No player has declined yet this season.",
            ["Bu güncellemede değişen oyuncu yok."] = "No player changed in this update.",
            ["Şu an belirgin formda oyuncu yok."] = "No player is in clear form right now.",
            ["Şu an belirgin formsuz oyuncu yok."] = "No player is clearly out of form right now.",
            ["Bu sezon henüz aylık kayıt yok."] = "No periods recorded yet this season.",
            ["Önizleme: bu okumada oyuna bir şey yazılmadı."] = "Preview: nothing was written to the game in this read.",
            ["Kayıt yok."] = "No records.", ["Oyuncu yok."] = "No players.", ["İzleme listen boş."] = "Your watchlist is empty.",
            ["Henüz güncelleme yapılmadı"] = "No update yet",
            ["Oyun güncellenmiş olabilir: bu FM sürümü için bellek konumları doğrulanmadı, FMDY oyuncuları DEĞİŞTİRMİYOR (yalnızca okuyor, değişiklikler bekliyor). FMDY'nin bu sürüme uyarlanması gerekiyor."]
                = "The game may have been updated: FMDY has not been verified for this FM version, so it is NOT changing players (it only reads; changes are on hold). FMDY needs an update for this version.",
            ["Oyun güncellenmiş olabilir: FMDY bu FM sürümünü tanımıyor. Oyunu bozmamak için FMDY duraklatıldı (okuma, oyun içi görünüm ve oyuncu değişikliği kapalı; verin korunuyor). FMDY'nin bu sürüme uyarlanması gerekiyor."]
                = "The game seems to have been updated and FMDY doesn't recognise this FM version yet. To keep your game safe, FMDY is paused (no reading, no in-game display, no player changes; your data is kept). Watch for an FMDY update.",
            // Gerekçeler (eklentinin "Neden" sütunu)
            ["Sezonun ilk yarısını istikrarlı biçimde beklentisinin üstünde geçirdi"] = "Consistently above expectation through the first half of the season",
            ["Sezonun ilk yarısını istikrarlı biçimde beklentisinin altında geçirdi"] = "Consistently below expectation through the first half of the season",
            ["Bütün sezonu istikrarlı biçimde beklentisinin üstünde geçirdi"] = "Consistently above expectation all season",
            ["Bütün sezonu istikrarlı biçimde beklentisinin altında geçirdi"] = "Consistently below expectation all season",
            ["Sezon sonu: bütün sezonu beklentisinin üstünde kapattı, önceki düşüşler geri verildi"] = "Season end: finished the season above expectation, earlier drops were given back",
            ["Sezon sonu: bütün sezonu beklentisinin altında kapattı, önceki artışlar geri alındı"] = "Season end: finished the season below expectation, earlier gains were taken back",
            ["Sezon sonu değerlendirmesi"] = "Season-end review",
            ["Sakatlık dönemi: değerlendirilmedi"] = "Injured this period: not judged",
            ["Çoğunlukla yedek: değerlendirilmedi"] = "Mostly a substitute: not judged",
            ["Karar için henüz yeterli süre yok (ilk 11'de 4 maç, yarım maçlarla 6 maç gerekir)"] = "Not enough time yet for a decision (needs 4 starts, or 6 matches with part games)",
            ["Karar için yeterli süre yok (ilk 11'de 4 maç, yarım maçlarla 6 maç gerekir)"] = "Not enough time for a decision (needs 4 starts, or 6 matches with part games)",
            ["Bu dönemde oynamadı"] = "Did not play this period",
            ["Bir süredir beklentinin biraz üstünde; küçük artılar birikti"] = "Slightly above expectation for a while; small gains added up",
            ["Bir süredir beklentinin biraz altında; küçük eksiler birikti"] = "Slightly below expectation for a while; small losses added up",
            ["Beklentinin üstünde; bu dönem değişiklik yok"] = "Above expectation; no change this period",
            ["Bu sezonki en yüksek gelişime ulaştı"] = "Reached this season's maximum growth",
            ["Beklentinin üstünde; artış birikiyor, henüz yetmedi"] = "Above expectation; a rise is building up, not enough yet",
            ["Beklentinin altında; düşüş birikiyor, henüz yetmedi"] = "Below expectation; a drop is building up, not enough yet",
            ["Bu dönemin puan bilgisi eksik (eski kayıt)"] = "Rating data missing for this period (old record)",
        };

        /// <summary>Kalıplar: (Türkçe düzenli ifade, İngilizce karşılık). Sırayla uygulanır; ilk eşleşen tümce/parça çevrilir.</summary>
        private static readonly (Regex re, string en)[] Patterns = new (string, string)[]
        {
            // Gerekçe kalıpları
            (@"^Bu (?:dönem|ay) (.+?) ama son (\d+) maçı hâlâ beklentinin üstünde \(önceki iyi maçlar etkili\)", "This period $1, but the last $2 matches are still above expectation (earlier good games count)"),
            (@"^Bu (?:dönem|ay) (.+?) ama son maçları hâlâ beklentinin üstünde \(önceki iyi maçlar etkili\)", "This period $1, but recent matches are still above expectation (earlier good games count)"),
            (@"^Bu (?:dönem|ay) (.+?) ama son (\d+) maçı hâlâ beklentinin altında \(önceki kötü maçlar etkili\)", "This period $1, but the last $2 matches are still below expectation (earlier poor games count)"),
            (@"^Bu (?:dönem|ay) (.+?) ama son maçları hâlâ beklentinin altında \(önceki kötü maçlar etkili\)", "This period $1, but recent matches are still below expectation (earlier poor games count)"),
            (@"^Bu (?:dönem|ay) (.+?) ama son (\d+) maçı beklentisi kadar: tek kötü (?:dönem|ay) yetmez", "This period $1, but the last $2 matches are as expected: one poor period is not enough"),
            (@"^Bu (?:dönem|ay) (.+?) ama son maçları beklentisi kadar: tek kötü (?:dönem|ay) yetmez", "This period $1, but recent matches are as expected: one poor period is not enough"),
            (@"^Bu (?:dönem|ay) (.+?) ama son (\d+) maçı beklentisi kadar: tek iyi (?:dönem|ay) yetmez", "This period $1, but the last $2 matches are as expected: one good period is not enough"),
            (@"^Bu (?:dönem|ay) (.+?) ama son maçları beklentisi kadar: tek iyi (?:dönem|ay) yetmez", "This period $1, but recent matches are as expected: one good period is not enough"),
            (@"^Son (\d+) maçı beklentinin belirgin üstünde", "Last $1 matches clearly above expectation"),
            (@"^Son maçları beklentinin belirgin üstünde", "Recent matches clearly above expectation"),
            (@"^Son (\d+) maçı beklentinin belirgin altında", "Last $1 matches clearly below expectation"),
            (@"^Son maçları beklentinin belirgin altında", "Recent matches clearly below expectation"),
            (@"^Son (\d+) maçı beklentisi kadar", "Last $1 matches as expected"),
            (@"^Son maçları beklentisi kadar", "Recent matches as expected"),

            (@"^Karar için (?:henüz )?yeterli maç yok.*$", "Not enough matches yet for a decision"),
            (@"^(\S+) sezonu boyunca sistemin verdiği net CA \(oyunun kendi gelişimi hariç\)\. En çok artan ve düşenler; kendi takımın vurgulu\. Bu sezon: (\d+) oyuncu arttı, (\d+) oyuncu düştü, lig toplamı [^.]*\.",
                "Players who improved or declined most in $1 (by performance; the game's own development not included). This season $2 players improved and $3 declined. Your club is highlighted."),
            // Not satırları (tablo açıklamaları)
            (@"^(\S+) sezonunda en çok gelişen ve gerileyen oyuncular \(oyunun kendi gelişimi hariç; performansa göre\)\. Bu sezon (\d+) oyuncu gelişti, (\d+) oyuncu geriledi\. Kendi takımın vurgulu\.",
                "Players who improved or declined most in $1 (by performance; the game's own development not included). This season $2 players improved and $3 declined. Your club is highlighted."),
            (@"^(\S+) sezonunda en çok gelişen oyuncular \(oyunun kendi gelişimi hariç; performansa göre\)\.", "Biggest risers in $1 (by performance; the game's own development not included)."),
            (@"^(\S+) sezonunda en çok gerileyen oyuncular \(performansa göre\)\.", "Biggest fallers in $1 (by performance)."),
            (@"^Bu güncellemede güçlenen ve gerileyen oyuncular\. Kendi takımın vurgulu ve en üstte\.", "Players who improved or declined in this update. Your club is highlighted and first."),
            (@"^Son haftalarda kendi seviyesinin en üstünde oynayanlar \(son form, oyuncunun seviyesine göre\)\.", "Players well above their own level in recent weeks (recent form against the player's level)."),
            (@"^Ligdeki takımlar \(sezon puan ortalamasına göre\)\.", "Clubs of the league (by season average rating)."),
            (@"^Ligdeki bütün oyuncular \(varsayılan: sezon gelişimine göre\)\.", "Every player in the league (default: by season growth)."),
            (@"^(.+): (\d+) oyuncu\. ", "$1: $2 players. "),
            (@"Oyuncunun sayfası için ""Gör""; sıralamak için başlığa tıkla\.", "Click a row for the player's page; click a header to sort."),
            (@"Oyuncunun sayfası için ""Gör""\.", "Click a row for the player's page."),
            (@"Takımın oyuncuları için ""Gör"", oradan oyuncunun sayfasına geçilir\.", "Click a club for its squad, and from there a player."),
            (@"Başlığa tıklayarak sırala; ilk 150 satır gösterilir\.", "Click a header to sort; the first 150 rows are shown."),
            (@"Aylık form \(her güncelleme, yeniden eskiye\):", "Form by period (each update, newest first):"),
            // Oyuncu sayfası bilgi satırları
            (@" \(kiralık, ana kulübü (.+?)\)", " (on loan from $1)"),
            (@"\b(\d+) yaş\b", "age $1"),
            (@"^Lig \((.+?)\)$", "League ($1)"),
            (@"bu sezon lig maçı yok", "no league matches this season"),
            (@"\(son (\d+) maç ", "(last $1 apps "),
            (@"; son kayıttan\)", "; from the last record)"),
            (@"değerlendirilecek kadar maç yok", "not enough matches to judge"),
            (@" \(Şampiyonlar Ligi katkısıyla\)", " (with Champions League boost)"),
            (@" \(Avrupa Ligi katkısıyla\)", " (with Europa League boost)"),
            (@" \(Konferans Ligi katkısıyla\)", " (with Conference League boost)"),
            (@" \(Avrupa katkısıyla\)", " (with European boost)"),
            (@"^Avrupa \(Şampiyonlar Ligi\)$", "Europe (Champions League)"),
            (@"^Avrupa \(Avrupa Ligi\)$", "Europe (Europa League)"),
            (@"^Avrupa \(Konferans Ligi\)$", "Europe (Conference League)"),
            (@"^Avrupa$", "Europe"),
            (@"^Yerel kupa$", "Domestic cups"),
            (@" \(forma lig maçından hafif katılır\)", " (counts a little less than league matches)"),
            (@"^Sakatlık$", "Injury"),
            (@"^Sakatlık: ", "Injury: "),
            (@"bu sezon (\d+) gün sahalardan uzak", "$1 days out this season"),
            (@"^Yerel kupa: ", "Domestic cups: "),
            (@"^Avrupa \(Şampiyonlar Ligi\): ", "Europe (Champions League): "),
            (@"^Avrupa \(Avrupa Ligi\): ", "Europe (Europa League): "),
            (@"^Avrupa \(Konferans Ligi\): ", "Europe (Conference League): "),
            (@"^Avrupa: ", "Europe: "),
            (@"^Lig \((.+?)\): ", "League ($1): "),
            (@"^Son form: ", "Recent form: "),
            (@"^Sezon gelişimi: ", "Season growth: "),
            (@"^Uyarı: ", "Warning: "),
            (@"\bBu (?:ay|dönem): ", "This period: "),
            (@"\bGidişat: ", "Outlook: "),
            (@"değişiklik yok", "no change"),
            (@"üst üste (\d+) kötü sezon", "$1 poor seasons in a row"),
            // Eski panellerde takım notu CA'dan söz ediyordu (ipucu): gösterilmez.
            (@"\s*Fark = form − beklenti \(.*?\)\. Birikim [^.]*? CA değişir\.", ""),
            (@"Sıralamak için başlığa tıkla\.", "Click a header to sort."),
            (@"^Tüm ligler\b", "All leagues"),
            (@"\b1 lig\b", "1 league"),
            (@" · ▲ turnuvadan güçlenerek döndü", " · ▲ came back stronger from the tournament"),
            (@" · ▼ turnuvada geriledi", " · ▼ declined at the tournament"),
            (@"^Uyarı$", "Warning"),
            (@"^üst üste (\d+) kötü sezon$", "$1 poor seasons in a row"),
            (@"^değişiklik yok$", "No change"),
            (@"ortalama puan", "avg rating"),
            (@"\(beklenti ", "(expected "),
            (@" · sezon sonu\b", " · season end"),
            (@"\b(\d+) maç\b", "$1 apps"),
            (@"\b(\d+) dakika\b", "$1 min"),
            (@"\b(\d+) lig\b", "$1 leagues"),
            (@"\b(\d+) oyuncu\b", "$1 players"),
            (@"(\d{4}/\d{2}) sezonu\b", "$1 season"),
            (@" \+(\d+) Avrupa\b", " +$1 Europe"),
            (@" \+(\d+) kupa\b", " +$1 cup"),
            (@" \(çoğunlukla yedek\)", " (mostly sub)"),
            (@" \(sakatlık\)", " (injured)"),
        }.Select(p => (new Regex(p.Item1, RegexOptions.Compiled | RegexOptions.CultureInvariant), p.Item2)).ToArray();

        // Hücre sözcükleri: uzun olan önce ("Biraz gelişim" "Gelişim"den önce).
        private static readonly (string tr, string en)[] Words =
        {
            ("Beklendiği gibi", "As expected"), ("Olağanüstü", "Outstanding"), ("Çok kötü", "Very poor"), ("Çok iyi", "Very good"),
            ("Kötü", "Poor"), ("Düşük", "Low"), ("İyi", "Good"),
            ("Büyük sıçrama", "Big leap"), ("Güçlü gelişim", "Strong growth"), ("Biraz gelişim", "Slight growth"), ("Gelişim", "Growth"),
            ("Değişmedi", "No change"), ("Biraz gerileme", "Slight decline"), ("Belirgin düşüş", "Clear decline"), ("Sert düşüş", "Big decline"),
            ("Gerileme", "Decline"), ("Belirgin güçlendi", "Clearly improved"), ("Belirgin geriledi", "Clearly declined"),
            ("Güçlendi", "Improved"), ("Geriledi", "Declined"), ("Kısa süreler", "Few minutes"),
            ("Yükselişe yakın", "Close to a rise"), ("Düşüşe yakın", "Close to a drop"), ("Dengeli", "Steady"),
            ("çok kötü", "very poor"), ("kötü", "poor"), ("düşük", "low"), ("beklendiği gibi", "as expected"), ("olağanüstü", "outstanding"), ("çok iyi", "very good"), ("iyi", "good"),
            (" · ŞL", " · CL"), (" · AL", " · EL"), (" · KL", " · ECL"), (" · Avrupa", " · Europe"),
            ("Son güncelleme", "Last update"), ("Sıradaki güncelleme", "Next update"),
            ("Tüm ligler", "All leagues"), ("Sezon raporu", "Season review"), ("sezon sürüyor", "season in progress"), ("(bu sezon)", "(this season)"),
            ("güçlenen", "improved"), ("gerileyen", "declined"),
        };

        // Lig adındaki ülke (oyun Türkçe ise "Bundesliga (Almanya)"); yalnızca parantez içinde çevrilir.
        private static readonly Dictionary<string, string> Countries = new()
        {
            ["Almanya"] = "Germany", ["Belçika"] = "Belgium", ["Fransa"] = "France", ["Hollanda"] = "Netherlands", ["İngiltere"] = "England",
            ["İspanya"] = "Spain", ["İtalya"] = "Italy", ["Portekiz"] = "Portugal", ["Türkiye"] = "Türkiye", ["Yunanistan"] = "Greece",
            ["İskoçya"] = "Scotland", ["Galler"] = "Wales", ["İrlanda"] = "Ireland", ["Kuzey İrlanda"] = "Northern Ireland",
            ["Avusturya"] = "Austria", ["İsviçre"] = "Switzerland", ["Danimarka"] = "Denmark", ["İsveç"] = "Sweden", ["Norveç"] = "Norway",
            ["Finlandiya"] = "Finland", ["Polonya"] = "Poland", ["Çekya"] = "Czech Republic", ["Çek Cumhuriyeti"] = "Czech Republic",
            ["Slovakya"] = "Slovakia", ["Slovenya"] = "Slovenia", ["Hırvatistan"] = "Croatia", ["Sırbistan"] = "Serbia", ["Romanya"] = "Romania",
            ["Macaristan"] = "Hungary", ["Bulgaristan"] = "Bulgaria", ["Ukrayna"] = "Ukraine", ["Rusya"] = "Russia", ["Kıbrıs"] = "Cyprus",
            ["İsrail"] = "Israel", ["Brezilya"] = "Brazil", ["Arjantin"] = "Argentina", ["Şili"] = "Chile", ["Kolombiya"] = "Colombia",
            ["Uruguay"] = "Uruguay", ["Meksika"] = "Mexico", ["ABD"] = "USA", ["Amerika Birleşik Devletleri"] = "USA", ["Kanada"] = "Canada",
            ["Japonya"] = "Japan", ["Güney Kore"] = "South Korea", ["Çin"] = "China", ["Avustralya"] = "Australia",
            ["Suudi Arabistan"] = "Saudi Arabia", ["Birleşik Arap Emirlikleri"] = "UAE", ["Katar"] = "Qatar", ["Mısır"] = "Egypt", ["Fas"] = "Morocco",
            ["Güney Afrika"] = "South Africa",
        };
        private static readonly Regex Paren = new(@"\(([^()]+)\)", RegexOptions.Compiled);

        private static readonly Regex Turkish = new(@"[çğıöşüÇĞİÖŞÜ]|\b(ve|ile|bu|için|yok|maç|lig|sezon)\b", RegexOptions.Compiled);
        private static readonly Regex Streak = new(@"^(.+?) · üst üste (\d+)\. ay \(seri\)$", RegexOptions.Compiled);
        private static readonly Regex DecimalComma = new(@"(\d),(\d)", RegexOptions.Compiled);
        private static readonly string[] MonthFull = { "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık" };
        private static readonly string[] MonthShort = { "Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara" };
        private static readonly string[] MonthEn = CultureInfo.InvariantCulture.DateTimeFormat.AbbreviatedMonthNames;
        private static readonly string[] MonthEnFull = CultureInfo.InvariantCulture.DateTimeFormat.MonthNames;
        private static readonly Regex PeriodLabel = new(@"^(\p{L}+)(?:–(\p{L}+))? (\d{4})$", RegexOptions.Compiled);
        private static readonly Regex MonthWord = new(@"\b(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\b", RegexOptions.Compiled);

        /// <summary>Eklentiden gelen bir metni (etiket, hücre, açıklama) gösterim için İngilizceye çevirir.</summary>
        public static string T(string s)
        {
            if (string.IsNullOrEmpty(s) || s == "-") return s;
            if (Exact.TryGetValue(s, out var exact)) return exact;
            // Gerekçenin sonundaki seri eki: " · üst üste 2. ay (seri)" -> gerekçe ayrı çevrilir.
            var streak = Streak.Match(s);
            if (streak.Success) return T(streak.Groups[1].Value) + $" · {streak.Groups[2].Value} periods in a row (streak)";
            string trimmed = s.Trim();
            if (trimmed != s && Exact.TryGetValue(trimmed, out exact)) return exact;
            // Eski panellerde "▲ Güçlendi (+2)": değişim miktarı gösterilmez (CA ipucu).
            if (s.StartsWith("▲ Güçlendi (", StringComparison.Ordinal)) s = "▲ Belirgin güçlendi";
            else if (s.StartsWith("▼ Geriledi (", StringComparison.Ordinal)) s = "▼ Belirgin geriledi";
            var m = PeriodLabel.Match(s);
            if (m.Success && Month(m.Groups[1].Value) is string m1)
                return m.Groups[2].Success && Month(m.Groups[2].Value) is string m2 ? $"{m1}–{m2} {m.Groups[3].Value}" : $"{m1} {m.Groups[3].Value}";
            string r = s;
            foreach (var (re, en) in Patterns) if (re.IsMatch(r)) r = re.Replace(r, en);
            foreach (var (tr, en) in Words)
                if (r.Contains(tr, StringComparison.Ordinal))
                    r = Regex.Replace(r, (char.IsLetter(tr[0]) ? @"(?<!\p{L})" : "") + Regex.Escape(tr) + (char.IsLetter(tr[^1]) ? @"(?!\p{L})" : ""), en.Replace("$", "$$"));
            r = MonthWord.Replace(r, x => MonthEnFull[Array.IndexOf(MonthFull, x.Value)]);
            if (r.IndexOf('(') >= 0) r = Paren.Replace(r, x => Countries.TryGetValue(x.Groups[1].Value, out var c) ? $"({c})" : x.Value);
            return DecimalComma.Replace(r, "$1.$2");
        }

        /// <summary>Kutucuk etiketi ("Oyuncu" kutucukta sayı: "Players").</summary>
        public static string Tile(string s) => s == "Oyuncu" ? "Players" : T(s);

        private static string Month(string w)
        {
            int i = Array.IndexOf(MonthFull, w);
            if (i < 0) i = Array.IndexOf(MonthShort, w);
            return i < 0 ? null : MonthEn[i];
        }

        /// <summary>Tarih: "13 Jul 2026".</summary>
        public static string Date(DateTime d) => d.ToString("d MMM yyyy", CultureInfo.InvariantCulture);

        /// <summary>Çevrilemeyen Türkçe kaldı mı (geliştirme denetimi için).</summary>
        public static bool LooksTurkish(string s) => !string.IsNullOrEmpty(s) && Turkish.IsMatch(s);

        /// <summary>İngilizce sıra eki: 1st, 2nd, 3rd, 12th.</summary>
        public static string Ordinal(int n)
        {
            int t = n % 100;
            string suf = t is >= 11 and <= 13 ? "th" : (n % 10) switch { 1 => "st", 2 => "nd", 3 => "rd", _ => "th" };
            return n.ToString(CultureInfo.InvariantCulture) + suf;
        }
    }
}
