using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;

namespace DynamicAbility
{
    /// <summary>Oyundan ne okunacağı ve okunanın oyuncu listesine çevrilmesi.</summary>
    internal static class Snapshots
    {
        public const string Team = "GameCurrentManagerClubTeam";
        public const string Division = Team + ".Division";

        /// <summary>Mevki için denenen özellik adları. Hangisinin yanıt verdiği ilk çalıştırmada
        /// görülecek (özet dosyasında ham değerler yazılır); yanıt vermeyenler zararsızdır.</summary>
        // FM27 27.1.x özellik dökümünde (ozellikler.txt) bulunan adlar.
        public static readonly string[] PositionPaths =
            { "PositionCombinedString", "BestPositionShortString", "Position" };

        // CA/PA: dökümde "PlayerCurrentAbility"/"PlayerPotentialAbility" (Int16). Eski adlar yedek.
        // CurrentAbility/PotentialAbility 27.1.x'te hiç yanıt vermedi (548 oyuncuda 0); okunmuyor.
        public static readonly string[] CaPaths = { "PlayerCurrentAbility" };
        public static readonly string[] PaPaths = { "PlayerPotentialAbility" };
        public static readonly string[] ValuePaths = { "PlayerCurrentReputation", "PlayerWorldReputation", "TransferValueRange" };

        /// <param name="seasonYear">
        /// Verilirse bitmiş sezonun tablosu da okunur: lig bitince oyun güncel aşamaları (CurrentStages) boşaltıyor;
        /// o sezonun aşamaları Division.AllStages (Year, NextSeason=false bağlamıyla) üzerinden okunur
        /// (Season Review'un doğruladığı yol; satırlar "RowData.Stage.LeagueTable").
        /// </param>
        private static Spec PlayerSpec(bool national = false, bool prev = true, bool abilities = true)
        {
            // Yalnızca yanıt veren adlar: yanıtsız istekler okuyucunun istek sınırını doldurup okumayı yavaşlatır.
            // (Appearances/AverageRating "team" bağlamı istiyor, bağlamsız yanıt vermiyor.)
            // 02.12.2031 deneme GERİ ALINDI: CA/PA istenmeyince (bellekten) oyun ~5000 oyuncunun Age/Minutes/... değerlerini de vermedi
            // (oyuncu verisi CA istenince hazırlanıyor gibi) ve bellek her oyuncuyu kapsamıyor (Eredivisie 130, Yunanistan 107 bulunamadı).
            // İstek kümesi 29.11.2031'de kanıtlandı (10 lig tek okumada tam, 97 sn). Azaltma denemeleri (02.12: CA/PA bellekten;
            // 06.12: CA sorulup tek mevki/kulüp reytingi yok/dostluk satırı yok) ikisinde de ~5000 oyuncunun bütün değerleri düştü ve
            // süre kısalmadı (92 sn): süreyi soru sayısı değil oyunun soğuk veriyi hazırlaması belirliyor. Değiştirme.
            var player = new Spec().Value(CaPaths).Value(PaPaths).Value(
                "Name", "Age", "DateOfBirth", "UniqueId",
                "ClubAppearancesThisSeason", "ClubAverageRatingThisSeason",
                "Minutes", "TimeMissedThisSeason");
            player.Value(PositionPaths);
            // Piyasa değeri + itibar (keşif tur 7, 03.12.2026; kullanıcı: "gücü çok yükselen oyuncuların değeri artıyor dimi").
            // Yalnızca kayıt için (deger-*.csv); motor kullanmaz, arayüzde gösterilmez. Üçü de bağlamsız her oyuncuda yanıt verdi.
            // "TransferValueRange" tek istekle kayıt olarak gelir (…RangeMaxValue = aralığın üstü, £; satılık değilse −1;
            // …RangeString = ekrandaki yazı "€2,7M - €8,2M" / "Satılık Değil").
            player.Value(ValuePaths);
            // Kiralık: OnLoanFrom = ana kulüp, LoanClub = kiralık oynadığı kulüp. Kiralık oyuncu ana
            // kulübün kadrosunda da görünür ve Club…ThisSeason istatistikleri kiralık kulüpten gelir.
            // (LastFiveClubMatchesForm denendi: bağlamsız okununca tüm alanlar 0, kullanılamıyor.)
            // 21.11.2031: oyuncu başına "OnLoanFrom.Name"/"LoanClub.Name" kiralık olmayanlarda HİÇ yanıt vermiyor (10 ligde ~9000 ölü
            // istek okuyucuyu tıkıyordu). Kiralık bilgisi artık kulüp başına: Team.Club.PlayersOutOnLoan (RowSpec, "LoansOut").
            // Turnuva ayrımı (keşif tur 3): sezon kategori satırları [0] dostluk, [1] lig, [2] yerel kupalar, [3] kıta kupaları,
            // [4] milli takım, [5] kulüp toplamı. İlk öğe en son sezon (sezon ortası transferde aynı sezondan iki öğe olur).
            // Önceki sezon (2. öğe, 6. satır = kulüp toplamı) yalnızca kaçan sezon kapanışında gerekir; normalde 1 öğe 4 satır
            // (11.10.2031 hız: oyuncu başına istenen değerin ~%40'ı bu listeydi).
            // Normalde dostluk satırı ([0]) da atlanır: "Rows1" = [1] lig, [2] yerel kupa, [3] kıta.
            var seasonItem = new Spec().Value("SeasonYearLong");
            seasonItem.List("SeasonStats", new Spec().Value("Appearances", "AverageRating"), prev ? 6 : 4, "Rows");
            player.List("CareerStatsPerSeason", seasonItem, prev ? 2 : 1, "Career");
            // Milli turnuvalar yalnızca yaz aylarında (Haziran-Ağustos) okunur: turnuva adıyla satırlar.
            if (national)
                player.List("SeasonStatsList", new Spec().Value("Competition.Name", "Competition.IsNational", "Appearances", "AverageRating"), 10, "Comps");
            return player;
        }

        // Takımın Avrupa kupası (keşif tur 4-5, 02.12.2026): Team.CurrentComp1..8 takımın güncel turnuvaları (lig, kupalar, kıta
        // kupası; Brezilya takımlarında "Kupa Libertadores" görüldü); sezon arasında / elenince kıta kupası listede yok.
        // Club.ContinentalCompetition sezon arasında boş; sezon içinde ikinci kaynak. Takım başına 8 değer (lig başına ~160): okumayı yavaşlatmaz.
        public static readonly string[] CupPaths =
            { "Team.Club.ContinentalCompetition.Name", "Team.CurrentComp3.Name", "Team.CurrentComp4.Name", "Team.CurrentComp5.Name",
              "Team.CurrentComp6.Name", "Team.CurrentComp7.Name", "Team.CurrentComp2.Name" };

        private static Spec RowSpec(bool national = false, bool prev = true, bool abilities = true) => new Spec().Value("Team.Name", "LeagueGamesPlayed", "Team.Club.PlayersOutOnLoanCount")
            .Value(CupPaths)
            .List("Team.Club.PlayersOutOnLoan", new Spec().Value("UniqueId", "LoanClub.Name"), 80, "LoansOut")
            .List("Team.Players", PlayerSpec(national, prev, abilities), 70, "Players");

        // ── Çoklu lig (30.11.2026): lig kataloğu ve kulüpten bağımsız lig okuması ───────────────────
        // Dünya kıtasının lig listesi (Gender 0 = erkek) itibara göre sıralı CompReference listesi (keşif tur 2).

        /// <summary>Katalog: Dünya'daki ligler (ad, ülke, kıta, itibar) + kendi kulübü/ligi (varsa).</summary>
        public static Spec BuildCatalog(int maxLeagues = 80) => new Spec()
            .Value("CurrentGameDate", "GameName", Team + ".Name", Division + ".Name", Division + ".Nation.Name")
            .Value("GameCurrentManager.UniqueId", "GameCurrentManager.Name") // kariyer kimliği (01.12.2026: aynı adlı iki kariyer karıştı)
            .Object("WorldContinent", new Spec().Context("Gender", 0)
                .List("DivisionList", new Spec().Value("Name", "Nation.Name", "Continent.Name", "Reputation"), maxLeagues, "Leagues"), "World");

        /// <summary>Katalogdaki <paramref name="index"/>. lig (yalnızca o): tablo, takımlar, oyuncular.</summary>
        public static Spec BuildLeague(int index, int? seasonYear = null, bool national = false, bool prev = true, bool abilities = true) =>
            BuildLeagues(new[] { (index, seasonYear) }, national, single: true, prev: new[] { prev }, abilities: abilities);

        /// <summary>
        /// Birden fazla lig tek okumada (hız, 01.12.2026): her okumanın sonunda yanıtsız değerler için bekleme var; ligler birlikte
        /// okununca bu bekleme lig başına değil okuma başına bir kez. Kayıtlar "League0", "League1"... (LeagueRecord(raw, i)).
        /// </summary>
        public static Spec BuildLeagues(IList<(int index, int? seasonYear)> leagues, bool national = false, bool single = false, IList<bool> prev = null, bool abilities = true)
        {
            var world = new Spec().Context("Gender", 0);
            for (int i = 0; i < leagues.Count; i++)
                world.List("DivisionList", LeagueSpec(leagues[i].seasonYear, national, prev == null || prev[i], abilities), 1, single ? "League" : $"League{i}", skip: leagues[i].index);
            return new Spec()
                .Value("CurrentGameDate", "GameName", Team + ".Name", Division + ".Name", Division + ".Nation.Name")
                .Object("WorldContinent", world, "World");
        }

        private static Spec LeagueSpec(int? seasonYear, bool national, bool prev, bool abilities)
        {
            var league = new Spec().Value("Name", "SeasonName", "Nation.Name", "Reputation")
                .List("CurrentStages", new Spec().Context("LeagueTableType", 0).List("LeagueTable", RowSpec(national, prev, abilities), 40, "LeagueTable"), 12, "Stages");
            if (seasonYear != null)
                league.Context("Year", seasonYear.Value).Context("NextSeason", false)
                    .List("AllStages", new Spec().Context("LeagueTableType", 0)
                        .List("RowData.Stage.LeagueTable", RowSpec(national, prev, abilities), 40, "LeagueTable"), 12, "AllStages");
            return league;
        }

        /// <summary>
        /// Hızlı durum okuması (kullanıcı, 30.11.2026: "ligleri güncelleme işi uzun sürdü"): katalogdaki ilk <paramref name="count"/>
        /// ligin yalnızca adı, sezonu ve tablodaki oynanan maç sayıları (oyuncu yok, ~1 sn). Hangi ligin tam okumaya ihtiyacı
        /// olduğu buna göre seçilir (sezon arası / güncelleme zamanı gelmemiş ligler okunmaz).
        /// </summary>
        public static Spec BuildStatus(int count, int seasonYear)
        {
            var row = new Spec().Value("LeagueGamesPlayed");
            var league = new Spec().Context("Year", seasonYear).Context("NextSeason", false).Value("Name", "SeasonName")
                .List("CurrentStages", new Spec().Context("LeagueTableType", 0).List("LeagueTable", row, 40, "LeagueTable"), 12, "Stages")
                .List("AllStages", new Spec().Context("LeagueTableType", 0).List("RowData.Stage.LeagueTable", row, 40, "LeagueTable"), 12, "AllStages");
            return new Spec().Value("CurrentGameDate")
                .Object("WorldContinent", new Spec().Context("Gender", 0).List("DivisionList", league, count, "Leagues"), "World");
        }

        /// <summary>Lig okumasından lig kaydı (yoksa null); birden fazla ligli okumada i. lig.</summary>
        public static GameRecord LeagueRecord(GameRecord raw, int? i = null)
        {
            var world = raw.Items("World");
            if (world.Count == 0) return null;
            var league = world[0].Items(i == null ? "League" : $"League{i}");
            return league.Count == 0 ? null : league[0];
        }

        public static Spec Build(int? seasonYear = null)
        {
            var player = PlayerSpec();
            var row = RowSpec();

            var spec = new Spec().Value("CurrentGameDate", "GameName", Team + ".Name", Division + ".Name", Division + ".SeasonName");
            spec.List(Division + ".CurrentStages", new Spec()
                .Context("LeagueTableType", 0)
                .List("LeagueTable", row, 40, "LeagueTable"), 12, "Stages");
            // Yedek: lig tablosundan diğer takımlara ulaşılamazsa en azından kendi kadron.
            spec.List(Team + ".Players", player, 70, "OwnPlayers");
            if (seasonYear != null)
                spec.Object(Division, new Spec()
                    .Context("Year", seasonYear.Value).Context("NextSeason", false)
                    .List("AllStages", new Spec().Context("LeagueTableType", 0)
                        .List("RowData.Stage.LeagueTable", row, 40, "LeagueTable"), 12, "AllStages"), "SeasonDivision");
            return spec;
        }

        /// <summary>Lig aşamaları: güncel aşamalar; yoksa (sezon bitmiş) o sezonun aşamaları.</summary>
        public static List<GameRecord> LeagueStages(GameRecord raw)
        {
            var stages = raw.Items("Stages");
            if (stages.Count > 0) return stages;
            var result = new List<GameRecord>();
            foreach (var division in raw.Items("SeasonDivision"))
                foreach (var stage in division.Items("AllStages"))
                    if (stage.Items("LeagueTable").Count > 0) result.Add(stage);
            foreach (var stage in raw.Items("AllStages")) // çoklu lig okuması: lig kaydının kendi AllStages'i
                if (stage.Items("LeagueTable").Count > 0) result.Add(stage);
            return result;
        }

        /// <summary>Milli turnuvalar (oyundaki adlarıyla, birebir): elemeler ("… El.", "… Elemeleri") ve play-off hariç.</summary>
        public static readonly HashSet<string> NationalTournaments = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                "Dünya Kupası", "Avrupa Şampiyonası", "Kupa Amerika", "Copa América",
                // Denetim (05.12.2026): İngilizce oyunda milli turnuva ödülü hiç verilmiyordu (doğrulanmadı: oyundaki tam adlar).
                "World Cup", "FIFA World Cup", "European Championship", "UEFA European Championship", "EURO", "UEFA EURO", "Copa America",
                // 10.12.2026 denetim: başka oyun dillerinde hiç verilmiyordu (doğrulanmadı; tam ad eşleşmesi, elemeler eşleşmez).
                "Weltmeisterschaft", "FIFA-Weltmeisterschaft", "Europameisterschaft", "Copa Mundial", "Copa Mundial de la FIFA", "Copa del Mundo",
                "Eurocopa", "Coupe du Monde", "Coupe du Monde de la FIFA", "Championnat d'Europe", "Copa do Mundo", "Copa do Mundo FIFA",
                "Campeonato Europeu", "Coppa del Mondo", "Campionato Europeo", "Campionato Europeo UEFA", "Mistrzostwa Świata", "Mistrzostwa Europy",
            };

        /// <summary>Milli turnuva mı: ad birebir, ya da sonundaki yıl atılınca ("EURO 2028", "FIFA World Cup 2030").</summary>
        public static bool IsNationalTournament(string comp)
        {
            if (string.IsNullOrWhiteSpace(comp)) return false;
            if (NationalTournaments.Contains(comp.Trim())) return true;
            var m = System.Text.RegularExpressions.Regex.Match(comp.Trim(), @"^(.*?)\s*(19|20)\d{2}$");
            return m.Success && NationalTournaments.Contains(m.Groups[1].Value.Trim());
        }

        /// <summary>Turnuva adından kıta kupası düzeyi: CL / EL / KL (Süper Kupa, Kıtalararası, gençler vb. null).</summary>
        public static string CupTier(string name)
        {
            if (string.IsNullOrEmpty(name)) return null;
            // 10.12.2026 denetim: iki takımlı kupalar (Recopa) ve gençler turnuvaları düzey sayılıyor, Libertadores şampiyonunu EL'e indiriyordu.
            foreach (var x in new[] { "Super Cup", "Süper Kupa", "Supercup", "Supercopa", "Supercoppa", "Supercoupe", "Recopa", "Intercontinental",
                                      "Club World Cup", "Kulüpler Dünya Kupası", "Sub-20", "Sub 20", "U20", "U-20", "U19", "U-19", "Youth", "Gençler" })
                if (name.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0) return null;
            // İkinci düzey Asya kupası ("AFC Champions League Two") ve Afrika Konfederasyon Kupası EL düzeyi.
            if (name.IndexOf("Champions League Two", StringComparison.OrdinalIgnoreCase) >= 0 || name.IndexOf("Champions League 2", StringComparison.OrdinalIgnoreCase) >= 0
                || name.IndexOf("Confederation Cup", StringComparison.OrdinalIgnoreCase) >= 0) return "EL";
            foreach (var x in new[] { "Conference League", "Konferans Ligi", "Conference-League", "Conférence", "Conferencia", "Conferência" })
                if (name.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0) return "KL";
            foreach (var x in new[] { "Champions League", "Şampiyonlar Ligi", "Champions-League", "Liga de Campeones", "Ligue des Champions", "Liga dos Campeões",
                                      "Champions Cup", "Libertadores" })
                if (name.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0) return "CL";
            foreach (var x in new[] { "Europa League", "Avrupa Ligi", "Europa-League", "Liga Europa", "Ligue Europa", "Sudamericana" })
                if (name.IndexOf(x, StringComparison.OrdinalIgnoreCase) >= 0) return "EL";
            return null;
        }

        /// <summary>Tablo satırındaki takımın kıta kupası. Birden çoksa (ŞL ön elemesinden AL'ye düşen) en alt düzey: oynadığı kupa.</summary>
        public static string TeamCup(GameRecord tableRow)
        {
            string best = null;
            foreach (var path in CupPaths)
            {
                var tier = CupTier(Text(tableRow.Get(path)));
                if (tier != null && (best == null || string.CompareOrdinal(Rank(tier), Rank(best)) > 0)) best = tier;
            }
            return best;
            static string Rank(string t) => t == "CL" ? "1" : t == "EL" ? "2" : "3";
        }

        public static List<PlayerSnapshot> FromGame(GameRecord raw, out string source)
        {
            var result = new Dictionary<string, PlayerSnapshot>();
            string seasonName = Text(raw.Get("SeasonName")) ?? Text(raw.Get(Division + ".SeasonName"));
            // Kulüplerin kiraladığı oyuncular: UID -> (ana kulüp, kiralık oynadığı kulüp).
            var loans = new Dictionary<string, (string From, string To)>();
            foreach (var stage in LeagueStages(raw))
                foreach (var tableRow in stage.Items("LeagueTable"))
                {
                    string team = Text(tableRow.Get("Team.Name"));
                    foreach (var lp in tableRow.Items("LoansOut"))
                    {
                        string uid = lp.Get("UniqueId"), to = Text(lp.Get("LoanClub.Name"));
                        if (uid != null && to != null) loans[uid] = (team, to);
                    }
                }
            foreach (var stage in LeagueStages(raw))
                foreach (var tableRow in stage.Items("LeagueTable"))
                {
                    string team = Text(tableRow.Get("Team.Name"));
                    foreach (var p in tableRow.Items("Players")) Add(result, p, team, seasonName, loans);
                }
            var leagueTeams = new HashSet<string>();
            var teamCups = new Dictionary<string, string>();
            foreach (var stage in LeagueStages(raw))
                foreach (var tableRow in stage.Items("LeagueTable"))
                {
                    string team = Text(tableRow.Get("Team.Name"));
                    if (team != null) leagueTeams.Add(team);
                    string cup = TeamCup(tableRow);
                    if (team != null && cup != null) teamCups[team] = cup;
                }
            foreach (var p in result.Values)
                if (p.Team != null && teamCups.TryGetValue(p.Team, out var c)) p.Cup = c;
            int teams = leagueTeams.Count;
            source = $"lig tablosu ({teams} takım)";

            if (result.Count == 0)
            {
                string own = Text(raw.Get(Team + ".Name"));
                foreach (var p in raw.Items("OwnPlayers")) Add(result, p, own, seasonName);
                source = "yalnızca kendi kadron (lig tablosundan diğer takımlara ulaşılamadı)";
            }
            // Ligin dışında kiralık oynayanlar: istatistikleri başka ligden, bu ligin modeliyle karşılaştırılamaz.
            if (leagueTeams.Count > 0)
                foreach (var p in result.Values)
                    if (p.LoanTo != null && !leagueTeams.Contains(p.LoanTo)) p.OutsideLeague = true;
            return result.Values.ToList();
        }

        private static void Add(Dictionary<string, PlayerSnapshot> result, GameRecord p, string team, string seasonName,
                                Dictionary<string, (string From, string To)> loans = null)
        {
            string name = Text(p.Get("Name"));
            if (name == null) return;
            string key = name + "|" + (Text(p.Get("DateOfBirth")) ?? "?");
            if (result.ContainsKey(key)) return; // kiralık oyuncu iki kadroda görünebilir

            int apps = Int(p, "ClubAppearancesThisSeason") ?? Int(p, "Appearances") ?? 0;
            double rating = Number(p, "ClubAverageRatingThisSeason") ?? Number(p, "AverageRating") ?? 0;
            string position = PositionPaths.Select(path => Text(p.Get(path))).FirstOrDefault(v => v != null);
            string loanFrom = Text(p.Get("OnLoanFrom.Name")), loanTo = Text(p.Get("LoanClub.Name")); // eski okumalar / testler
            string uidText = p.Get("UniqueId");
            if (loans != null && uidText != null && loans.TryGetValue(uidText, out var loan)) { loanFrom = loan.From; loanTo = loan.To; }

            result[key] = new PlayerSnapshot
            {
                Key = key, Name = name, Team = loanTo ?? team, // kiralıksa oynadığı kulüp
                Uid = uint.TryParse(p.Get("UniqueId"), NumberStyles.None, CultureInfo.InvariantCulture, out var uid) ? uid : 0,
                LoanFrom = loanFrom, LoanTo = loanTo,
                Age = Int(p, "Age") ?? 0,
                CA = CaPaths.Select(path => Ability(Int(p, path))).FirstOrDefault(v => v != null),
                PA = PaPaths.Select(path => Ability(Int(p, path))).FirstOrDefault(v => v != null),
                Apps = apps, Rating = rating,
                Minutes = Int(p, "Minutes") ?? 0,
                DaysMissed = Int(p, "TimeMissedThisSeason"),
                PositionRaw = position, Group = ParseGroup(position),
                Rep = Int(p, "PlayerCurrentReputation"), WorldRep = Int(p, "PlayerWorldReputation"),
                ValueText = Text(p.Get("TransferValueRange.TransferValueRangeString")),
            };
            // 10.12.2026 denetim: yaş okunamazsa 0 sayılıyordu (genç kuralları ve PA kesintisi yanlışlıkla işliyordu) -> bu dönem
            // değerlendirilmez, eski temel korunur.
            if (Int(p, "Age") == null) result[key].LeagueStatsMissing = true;
            var valueMax = Number(p, "TransferValueRange.TransferValueRangeMaxValue");
            if (valueMax != null && valueMax > 0) result[key].Value = (long)Math.Round(valueMax.Value);
            var snap = result[key];
            snap.ClubApps = apps;

            // Lig / kıta kupası ayrımı: bu sezonun kategori satırları. Okunamazsa (eski okuma, yanıtsız) lig istatistiği
            // eksik sayılır ve oyuncu bu güncellemede değerlendirilmez (kulüp toplamıyla karıştırılmaz).
            var career = p.Items("Career");
            bool hasCareerList = p.Lists.ContainsKey("Career");
            var current = career.Count > 0 ? career[0] : null;
            string year = current == null ? null : Text(current.Get("SeasonYearLong"));
            GameRecord leagueRow = null, contRow = null, domRow = null;
            if (current != null)
            {
                var rows = current.Items("Rows");
                var rows1 = current.Items("Rows1"); // dostluk satırı atlanmış okuma: [0] lig, [1] yerel kupa, [2] kıta
                if (rows.Count >= 4) { leagueRow = rows[1]; domRow = rows[2]; contRow = rows[3]; }
                else if (rows1.Count >= 3) { leagueRow = rows1[0]; domRow = rows1[1]; contRow = rows1[2]; }
            }
            if (current != null && leagueRow != null && (seasonName == null || year == seasonName))
            {
                snap.StatsSeason = year;
                snap.Apps = Int(leagueRow, "Appearances") ?? 0;
                snap.Rating = snap.Apps > 0 ? Number(leagueRow, "AverageRating") ?? 0 : 0;
                snap.ContApps = Int(contRow, "Appearances") ?? 0;
                snap.ContRating = snap.ContApps > 0 ? Number(contRow, "AverageRating") ?? 0 : 0;
                snap.DomApps = domRow == null ? 0 : Int(domRow, "Appearances") ?? 0;
                snap.DomRating = snap.DomApps > 0 ? Number(domRow, "AverageRating") ?? 0 : 0;
                // FM kısa süre oyuna giren yedeğe not vermez (GameReader.NeverAnswers): değerlendirilmez. Satırın maç sayısı geldiyse
                // bu oyunun verisi (eksik okuma değil); sezon başında küçük liglerde oyuncuların %10'unu aşıp ligi her gün atlatıyordu
                // (07.12.2026, Danimarka 15.08: 322 oyuncudan 34'ü).
                if (snap.Apps > 0 && snap.Rating <= 0) { snap.LeagueStatsMissing = true; snap.RatingAbsent = leagueRow.Get("Appearances") != null; }
            }
            else if (hasCareerList && (current == null || (year != null && seasonName != null && year != seasonName)) && apps == 0)
            {
                snap.Apps = 0; snap.Rating = 0; // bu sezon hiç oynamamış
            }
            else if (hasCareerList)
            {
                snap.LeagueStatsMissing = true;
                // 05.12.2026 testi (Eredivisie/Jupiler, Ağustos): bu sezonun kaydı var ama lig satırı yok (yalnızca Avrupa ön eleme /
                // süper kupa oynamış). Eksik okuma değil: oyuncu bu güncellemede değerlendirilmez, ama lig bu yüzden atlanmaz.
                if (current != null && leagueRow == null && year != null && (seasonName == null || year == seasonName)) snap.LeagueRowAbsent = true;
            }
            // (Kategori listesi hiç istenmediyse — eski okuma/testler — Apps/Rating kulüp toplamı olarak kalır.)
            // Doğum tarihi okunamadıysa anahtar geçici ("Ad|?"): bu güncellemede değerlendirilmez. Araştırma (01.12.2026): aksi halde
            // geçici kayıt sezonun bütün maçlarını tek dönem sayıp karar veriyor, ertesi ay asıl kayıt aynı maçları yeniden sayıyordu.
            if (hasCareerList && key.EndsWith("|?", StringComparison.Ordinal)) snap.LeagueStatsMissing = true;

            // Önceki sezon (kaçan sezon kapanışı): bu sezondan farklı ilk öğe.
            var prev = seasonName != null
                ? career.FirstOrDefault(item => { var y = Text(item.Get("SeasonYearLong")); return y != null && y != seasonName; })
                : (career.Count > 1 ? career[1] : null);
            var prevRows = prev?.Items("Rows");
            if (prev != null && prevRows != null && prevRows.Count >= 6)
            {
                snap.PrevSeason = Text(prev.Get("SeasonYearLong"));
                snap.PrevApps = Int(prevRows[1], "Appearances") ?? 0;
                snap.PrevRating = snap.PrevApps > 0 ? Number(prevRows[1], "AverageRating") ?? 0 : 0;
                snap.PrevContApps = Int(prevRows[3], "Appearances") ?? 0;
                snap.PrevContRating = snap.PrevContApps > 0 ? Number(prevRows[3], "AverageRating") ?? 0 : 0;
                snap.PrevClubApps = Int(prevRows[5], "Appearances") ?? 0;
            }

            foreach (var row in p.Items("Comps"))
            {
                string comp = Text(row.Get("Competition.Name"));
                if (comp == null || !IsNationalTournament(comp)) continue;
                int natApps = Int(row, "Appearances") ?? 0;
                if (natApps <= 0) continue;
                snap.National.Add(new NatRow { Name = comp, Apps = natApps, Rating = Number(row, "AverageRating") ?? 0 });
            }
        }

        private static int? Ability(int? value) => value >= 1 && value <= 200 ? value : null;

        /// <summary>"D (C), DM" gibi bir mevki metninden ana grup. Tanınmazsa Unknown (lig geneli ortalaması kullanılır).</summary>
        public static PosGroup ParseGroup(string position)
        {
            if (string.IsNullOrWhiteSpace(position)) return PosGroup.Unknown;
            // İlk mevki belirleyici: "AM (RL), ST (C)" -> AM
            string first = Regex.Match(position.Trim().ToUpperInvariant(), @"^[A-ZÇĞİÖŞÜ/]+").Value;
            first = first.Split('/')[0];
            switch (first)
            {
                case "GK": case "KL": case "K": return PosGroup.GK;
                case "D": case "WB": case "SW": case "DF": case "KB": return PosGroup.DEF; // KB = kanat bek (Türkçe WB)
                case "DM": case "M": case "DOS": case "OS": return PosGroup.MID;
                case "AM": case "ST": case "S": case "F": case "OOS": case "SN": case "FV": return PosGroup.ATT;
                default: return PosGroup.Unknown;
            }
        }

        /// <summary>
        /// Lig sezonu sürüyor mu? Sezon arası: güncel aşama yok (oyun sezon bitince boş döner); hazırlık dönemi: hiç
        /// lig maçı oynanmamış; sezon sonu: her takım tüm maçlarını (çift devre: 2 × (takım − 1)) oynamış.
        /// </summary>
        public const string SeasonEndedText = "lig sezonu bitti";

        /// <summary>
        /// Lig oyunda ayrıntılı oynatılıyor mu (kullanıcı, Aralık 2026: "Hollanda'yı oynanabilir eklememişiz"): oynanabilir olmayan ligde
        /// oyun kadroları uydurma oyuncularla doldurur, gerçek oyuncuların lig istatistiği eksik kalır. Takım başına okunan oyuncuların
        /// lig maçı toplamı / (takımın maçı × 11): oynanabilir ligde her takımda ~1,0-1,3; Corum test 2026/27'de Hollanda ve
        /// Yunanistan'da zayıf takımlarda 0,3-0,5 (takım toplamlarının en az/en çok oranı 0,21-0,27; oynanabilir liglerde 0,66-0,92).
        /// En az 3 takım 0,6'nın altındaysa (takımlar en az 3 maç oynamışken) ayrıntısız sayılır. Karar verilemiyorsa null.
        /// </summary>
        public static bool? Detailed(GameRecord raw, IReadOnlyList<PlayerSnapshot> players, out string detail)
        {
            detail = null;
            var games = new Dictionary<string, int>();
            foreach (var stage in LeagueStages(raw))
                foreach (var row in stage.Items("LeagueTable"))
                {
                    string team = Text(row.Get("Team.Name"));
                    int played = Int(row, "LeagueGamesPlayed") ?? 0;
                    if (team != null && played > (games.TryGetValue(team, out var g) ? g : 0)) games[team] = played;
                }
            if (games.Count < 4 || games.Values.Min() < 3) return null;
            var apps = players.Where(p => p.Team != null && !p.OutsideLeague).GroupBy(p => p.Team).ToDictionary(g => g.Key, g => g.Sum(p => p.Apps));
            var weak = games.Where(kv => (apps.TryGetValue(kv.Key, out var a) ? a : 0) < 0.6 * 11 * kv.Value)
                            .Select(kv => $"{kv.Key} {(apps.TryGetValue(kv.Key, out var a) ? a : 0)}/{11 * kv.Value}").ToList();
            detail = weak.Count == 0 ? null : $"{weak.Count}/{games.Count} takımın okunan oyuncularının lig maçı eksik (" + string.Join(", ", weak.Take(4)) + (weak.Count > 4 ? ", …" : "") + ")";
            return weak.Count < 3;
        }

        public static bool InSeason(GameRecord raw, out string why)
        {
            var stages = LeagueStages(raw);
            if (stages.Count == 0) { why = "sezon arası (lig aşaması yok)"; return false; }
            int teams = 0, maxPlayed = 0, minPlayed = int.MaxValue;
            foreach (var stage in stages)
                foreach (var row in stage.Items("LeagueTable"))
                {
                    teams++;
                    int played = Int(row, "LeagueGamesPlayed") ?? 0;
                    maxPlayed = Math.Max(maxPlayed, played);
                    minPlayed = Math.Min(minPlayed, played);
                }
            if (teams == 0) { why = "lig tablosu okunamadı"; return false; }
            if (maxPlayed == 0) { why = "sezon başlamadı (hazırlık dönemi)"; return false; }
            if (teams >= 4 && minPlayed >= 2 * (teams - 1)) { why = SeasonEndedText; return false; }
            why = $"sezon sürüyor (en çok {maxPlayed} maç)";
            return true;
        }

        /// <summary>
        /// Kaydın kalıcı anahtarı. Oyun "GameName"in sonuna kaç kez kaydedildiğini ekliyor
        /// ("\"Samsunspor test\" (4 defa kaydedildi)"); bu ek her kayıtta değiştiği için atılır.
        /// </summary>
        public static string SaveKey(string gameName)
        {
            string text = Text(gameName);
            if (text == null) return null;
            text = Regex.Replace(text, @"\s*\([^()]*\d[^()]*\)\s*$", "");
            return text.Trim().Trim('"').Trim();
        }

        // ── Değer ayrıştırma ───────────────────────────────────────────────

        public static string Text(string raw)
        {
            if (raw == null) return null;
            var text = string.Join(" ", GameText.StripLink(raw).Split((char[])null, StringSplitOptions.RemoveEmptyEntries));
            if (text.Length == 0) return null;
            if (text.StartsWith("FM.", StringComparison.Ordinal) || text.StartsWith("SI.", StringComparison.Ordinal)
                || text.StartsWith("System.", StringComparison.Ordinal)) return null;
            return text;
        }

        /// <summary>Düz sayı ya da küçük kayıt ("Minutes" -> "Minutes.PropertyValue") olarak gelen değer.</summary>
        public static double? Number(GameRecord record, string path)
        {
            foreach (var candidate in new[] { path, path + ".PropertyValue", path + ".SortValue" })
            {
                var raw = record.Get(candidate)?.Trim();
                if (string.IsNullOrEmpty(raw)) continue;
                if (double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var n)) return n;
                if (double.TryParse(raw.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out n)) return n;
            }
            return null;
        }

        public static int? Int(GameRecord record, string path)
        {
            var n = Number(record, path);
            return n == null ? null : (int)Math.Round(n.Value);
        }
    }
}
