using System;
using System.IO;
using System.Linq;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Keşif (Ctrl+F8 ya da uygulamadan "kesif" komutu). Yalnızca okur ve dosyaya yazar; oyuna hiçbir şey yazmaz.
    /// Tur 1-2 (30.11.2026): lig listeleri, turnuva türleri (DEVIR 8j). Tur 3: turnuva bazında oyuncu puanı (DEVIR 8r).
    /// Tur 4-5 (02.12.2026, kullanıcı: "kupayı takım farkından tahmin etmek güvenilir mi?"): takımın gerçekte hangi Avrupa
    /// kupasında oynadığı. Bulunanlar: TeamReference.CurrentComp1..8.Name sezon içinde kıta kupasını da veriyor (Brezilya
    /// takımlarında "Kupa Libertadores"; Avrupa kupaları sezon arasında listede yok); Club.ContinentalCompetition sezon arasında
    /// boş. Ulusun sezon özeti Nation.SeasonSummary (ctx Gender, YearIndex; 0 = kariyerin ilk sezonu):
    /// SeasonSummaryContinentalFates (Team.Name, ContinentalFateString: "UEFA Conference League Çeyrek Final'dan elendi")
    /// ve SeasonSummaryQualification (StageName, QualifiedTeamsString: gelecek sezonun kupa yerleri).
    /// Tur 7 (03.12.2026, kullanıcı: "gücü çok yükselen oyuncuların değeri artıyor dimi"): oyuncunun piyasa değeri ve itibarı
    /// hangi adlarla yanıt veriyor (bağlamsız ve "human" bağlamıyla).
    /// </summary>
    internal static class Discovery
    {
        private static readonly string[] Candidates =
        {
            "Name", "UniqueId", "PlayerCurrentAbility",
            "PlayerCurrentReputation", "PlayerHomeReputation", "PlayerWorldReputation", "Reputation",
            "DebugMaxDesiredTransferValue", "DebugMaxAcceptableTransferValue",
            "DebugCalculatedAskingPriceNoClub", "DebugCalculatedAskingPriceInterestedClubs",
            "LastTransferFee", "HistoryTotalTransferFee",
            "TransferValueRange", "TransferValueRange.Min", "TransferValueRange.Max", "TransferValueRange.MinValue",
            "TransferValueRange.MaxValue", "TransferValueRange.Value", "TransferValueRange.String",
            "ScoutedMinValue", "ScoutedMaxValue",
        };

        private static Spec League(int seasonYear, bool human)
        {
            var player = new Spec().Value(Candidates);
            if (human) player.Context("human", Spec.Ref("human"));
            var row = new Spec().Value("Team.Name").List("Team.Players", player, 8, "Players");
            return new Spec().Context("Year", seasonYear).Context("NextSeason", false).Value("Name", "SeasonName")
                .List("CurrentStages", new Spec().Context("LeagueTableType", 0).List("LeagueTable", row, 3, "LeagueTable"), 2, "Stages")
                .List("AllStages", new Spec().Context("LeagueTableType", 0).List("RowData.Stage.LeagueTable", row, 3, "LeagueTable"), 2, "AllStages");
        }

        // Tur 8: asıl okuma isteğiyle (değer + itibar eklenmiş) ilk 10 lig: süre ve kapsama denetimi + ilk değer kaydı.
        public static Spec Build(int seasonYear) =>
            Snapshots.BuildLeagues(System.Linq.Enumerable.Range(0, 10).Select(i => (i, (int?)seasonYear)).ToList(), prev: new bool[10]);

        public static void OnRead(GameRecord raw)
        {
            try
            {
                var folder = Plugin.OutputFolder();
                Directory.CreateDirectory(folder);
                var sb = new StringBuilder("Tarih;Lig;Kimlik;Oyuncu;Takim;Yas;CA;PA;Deger;DegerYazi;Itibar;DunyaItibar\n");
                int all = 0, withValue = 0, withRep = 0, noCa = 0;
                for (int i = 0; i < 10; i++)
                {
                    var league = Snapshots.LeagueRecord(raw, i);
                    if (league == null) continue;
                    string name = (Snapshots.Text(league.Get("Name")) ?? "?") + " (" + (Snapshots.Text(league.Get("Nation.Name")) ?? "?") + ")";
                    foreach (var p in Snapshots.FromGame(league, out _))
                    {
                        all++; if (p.Value != null) withValue++; if (p.Rep != null) withRep++; if (p.CA == null) noCa++;
                        sb.Append("kesif;").Append(name).Append(';').Append(p.Uid).Append(';').Append(p.Name).Append(';').Append(p.Team).Append(';')
                          .Append(p.Age).Append(';').Append(p.CA).Append(';').Append(p.PA).Append(';').Append(p.Value).Append(';')
                          .Append((p.ValueText ?? "").Replace(';', ',')).Append(';').Append(p.Rep).Append(';').Append(p.WorldRep).Append('\n');
                    }
                }
                var path = Path.Combine(folder, DataNames.DiscoveryValuesFile);
                File.WriteAllText(path, sb.ToString(), new UTF8Encoding(true));
                Plugin.L.LogInfo($"Keşif (tur 8) tamam: {all} oyuncu, değeri olan {withValue}, itibarı olan {withRep}, CA'sı gelmeyen {noCa}. {path}");
            }
            catch (Exception e) { Plugin.L.LogWarning("Keşif yazılamadı: " + e); }
        }
    }
}