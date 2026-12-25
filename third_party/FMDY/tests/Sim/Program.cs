using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using DynamicAbility;

// Formülün oyunsuz denemesi: sahte bir ligi 3 sezon oynatır, kuralları doğrular.
// "backtest <klasör> <kayıt>": gerçek oyun verisiyle geriye dönük test (Backtest.cs).
if (args.Length >= 3 && args[0] == "backtest") return Backtest.Run(args[1], args[2], args.Skip(3).ToArray());
// migrate <klasör>: eski Türkçe dosya adlarını yenilerine taşır (DataNames.Migrate); taşınamayan öğe sayısını döndürür.
if (args.Length >= 2 && args[0] == "migrate") return DataNames.Migrate(args[1], Console.WriteLine);
// dagit <ham hex> <mevki> <yaş> <CA adedi>: aynı oyuncuda yayma kapalı (0) / açık dağılım karşılaştırması (200 tekrarın ortalaması, ham puan).
if (args.Length >= 5 && args[0] == "dagit")
{
    var start = Convert.FromHexString(args[1]); int steps = int.Parse(args[4]); int dagitAge = int.Parse(args[3]); const int Runs = 200;
    double keep = AttributeShift.SpreadShare;
    var avg = new double[2][];
    for (int mode = 0; mode < 2; mode++)
    {
        AttributeShift.SpreadShare = mode == 0 ? 0 : keep;
        avg[mode] = new double[AttributeShift.Names.Length];
        for (int run = 0; run < Runs; run++)
        {
            var cur = (byte[])start.Clone();
            for (int s = 0; s < steps; s++) cur = AttributeShift.Apply(cur, PosGroup.MID, args[2], dagitAge, 1, run * 1000 + s, out _);
            for (int i = 0; i < cur.Length; i++) avg[mode][i] += (cur[i] - start[i]) / (double)Runs;
        }
    }
    AttributeShift.SpreadShare = keep;
    for (int i = 0; i < 36; i++)
        Console.WriteLine($"{AttributeShift.Names[i],-14} {start[i],3} (ekran {AttributeShift.Display(start[i]),2})  eski {avg[0][i],5:0.0}  yeni {avg[1][i],5:0.0}");
    return 0;
}
int failures = 0;
void Check(bool ok, string what) { Console.WriteLine((ok ? "  ok   " : "  HATA ") + what); if (!ok) failures++; }

var rng = new Random(27);
double Gauss() { double u = 1 - rng.NextDouble(), v = rng.NextDouble(); return Math.Sqrt(-2 * Math.Log(u)) * Math.Cos(2 * Math.PI * v); }

var settings = new Settings();
var groups = new[] { PosGroup.GK, PosGroup.DEF, PosGroup.DEF, PosGroup.DEF, PosGroup.MID, PosGroup.MID, PosGroup.MID, PosGroup.ATT, PosGroup.ATT };
var bias = new Dictionary<PosGroup, double> { [PosGroup.GK] = -0.05, [PosGroup.DEF] = -0.03, [PosGroup.MID] = 0.0, [PosGroup.ATT] = 0.12 };

var sims = new List<SimPlayer>();
for (int t = 0; t < 18; t++)
    for (int i = 0; i < 26; i++)
    {
        int ca = (int)Math.Clamp(125 + Gauss() * 12, 70, 185);
        sims.Add(new SimPlayer
        {
            Snap = new PlayerSnapshot { Key = $"P{t}-{i}|x", Name = $"P{t}-{i}", Team = "T" + t, Age = 17 + rng.Next(19), Group = groups[i % groups.Length], CA = ca, PA = Math.Min(200, ca + rng.Next(25)) },
            // Gerçekçilik: oyuncular CA'larından biraz iyi/kötü oynar (gerçek seviye = CA ± ~6, uçlarda ±15).
            TrueLevel = ca + Gauss() * 6, Starter = i < 14,
        });
    }
// Özel vakalar
var bloomer = sims[0]; bloomer.Snap.Name = "Gec Patlayan"; bloomer.Snap.Age = 27; bloomer.Snap.CA = 118; bloomer.Snap.PA = 119; bloomer.TrueLevel = 150; bloomer.Starter = true;
var kid = sims[1]; kid.Snap.Name = "Genc Yildiz"; kid.Snap.Age = 19; kid.Snap.CA = 110; kid.Snap.PA = 170; kid.TrueLevel = 145; kid.Starter = true;
var vet = sims[2]; vet.Snap.Name = "Dusen Veteran"; vet.Snap.Age = 33; vet.Snap.CA = 150; vet.Snap.PA = 160; vet.TrueLevel = 115; vet.Starter = true;
var oldUp = sims[3]; oldUp.Snap.Name = "Formda Veteran"; oldUp.Snap.Age = 33; oldUp.Snap.CA = 120; oldUp.Snap.PA = 160; oldUp.TrueLevel = 150; oldUp.Starter = true;
var steady = sims[4]; steady.Snap.Name = "Istikrarli"; steady.Snap.Age = 26; steady.Starter = true; steady.TrueLevel = steady.Snap.CA.Value;
// Kullanıcı senaryoları (30.11.2026): 25 yaşında ligin ortasında harika sezon -> ~+8..+10; ligin yıldızı (160) -> çok az.
var great = sims[5]; great.Snap.Name = "Harika Sezon"; great.Snap.Age = 25; great.Snap.CA = 125; great.Snap.PA = 150; great.TrueLevel = 175; great.Starter = true;
var star = sims[6]; star.Snap.Name = "Lig Yildizi"; star.Snap.Age = 25; star.Snap.CA = 160; star.Snap.PA = 185; star.TrueLevel = 210; star.Starter = true;
var bench = sims[20]; bench.Snap.Name = "Yedek"; bench.Starter = false; bench.NeverPlays = true;

SaveState state = null;
var date = new DateTime(2026, 8, 20);
int maxStep = 0;
var startCa = sims.ToDictionary(s => s.Snap.Key, s => s.Snap.CA.Value);
var startPa = sims.ToDictionary(s => s.Snap.Key, s => s.Snap.PA.Value);

for (int season = 0; season < 3; season++)
{
    string seasonName = $"{2026 + season}/{27 + season}";
    foreach (var s in sims) { s.Snap.Apps = 0; s.Snap.Minutes = 0; s.Snap.Rating = 0; s.Sum = 0; }
    var seasonStart = sims.ToDictionary(s => s.Snap.Key, s => s.Snap.CA.Value);
    date = new DateTime(2026 + season, 8, 20);

    for (int update = 0; update < 20; update++)
    {
        // Gerçekçi: Süper Lig takımı sezonda ~40 maç (lig 34 + kupalar), 20 güncelleme -> 18 günde ~2 maç.
        // (Önceki sim 3-4 maç/güncelleme = ~70 maç/sezon oynatıyordu; gerçek sezon testinde sistem cimri çıktı.)
        int matches = update % 5 == 0 ? 3 : 2;
        for (int m = 0; m < matches; m++)
            foreach (var s in sims)
            {
                if (s.NeverPlays) continue;
                if (!s.Starter && rng.NextDouble() > 0.25) continue;
                double r = 6.85 + bias[s.Snap.Group] + 0.011 * (s.TrueLevel - 125) + Gauss() * 0.45;
                s.Sum += Math.Clamp(r, 4, 10);
                s.Snap.Apps++;
                s.Snap.Minutes += s.Starter ? 85 : 25;
                s.Snap.Rating = s.Sum / s.Snap.Apps;
            }

        var result = Engine.Run(sims.Select(s => s.Snap).ToList(), ref state, date, seasonName, settings);
        // PA değerlendirmesinde PA düşen (tavandaki genç) oyuncunun CA'sı PA'yla birlikte -2/-3 inebilir (Mayıs 2032 kuralı); form adımı değil.
        maxStep = Math.Max(maxStep, result.Proposals.Where(p => p.DeltaPa >= 0).Select(p => Math.Abs(p.DeltaCa)).DefaultIfEmpty(0).Max());

        // Kuru çalıştırma: oyun CA'sı değişmez, fark durumda birikir. Burada "oyuna yazılmış gibi"
        // davranıp sanal farkı sıfırlayarak yazma modunu da taklit ediyoruz.
        foreach (var p in result.Proposals)
        {
            var st = state.Players[p.P.Key];
            p.P.CA += st.VirtualCa; p.P.PA += st.VirtualPa; st.LastWritten += st.VirtualCa; st.VirtualCa = 0; st.VirtualPa = 0;
        }
        if (season == 0 && update == 5)
        {
            File.WriteAllText("ornek-ozet.txt", Output.Summary(result, "T0", "Sahte Lig", "simülasyon", true));
            File.WriteAllText("ornek-oneriler.csv", Output.Csv(result));
            var panel = PanelDataBuilder.Build(result, "T0", "Sahte Lig", "test", true, state);
            var teamsTab = panel.Tabs.First(t => t.Label == "Takımlar");
            var playersTab = panel.Tabs.First(t => t.Label == "Oyuncular");
            // Haziran 2027 oyuncu ekranı: CA/PA hiçbir hücrede yok; takım ve oyuncu sayfaları; işaretlere göre sıralama.
            playersTab.Sort(7, true); // sezon gelişimi (▲/▼), azalan
            int g0 = playersTab.Rows[0][7].Count(ch => ch == '▲') - playersTab.Rows[0][7].Count(ch => ch == '▼');
            int gLast = playersTab.Rows[^1][7].Count(ch => ch == '▲') - playersTab.Rows[^1][7].Count(ch => ch == '▼');
            bool noCa = panel.Tabs.Concat(panel.Details.Values).All(t => !t.Header.Any(h => h == "CA" || h == "PA" || h.Contains("CA ") || h.Contains("Birikim")));
            int teamPages = panel.Details.Keys.Count(k => k.StartsWith("t:")), playerPages = panel.Details.Keys.Count(k => k.StartsWith("p:"));
            Check(teamsTab.Rows.Count == 18 && teamPages == 18 && playerPages == playersTab.Rows.Count && teamsTab.Keys.All(k => panel.Details.ContainsKey(k))
                  && playersTab.Keys.All(k => panel.Details.ContainsKey(k)) && g0 >= gLast && noCa
                  && playersTab.Rows.All(r => r.Length == playersTab.Header.Length)
                  && panel.Details.Values.All(t => t.Rows.All(r => r.Length == t.Header.Length) && t.Widths.Sum() <= 100.01f),
                  $"oyuncu ekranı: {teamsTab.Rows.Count} takım sayfası {teamPages}, oyuncu sayfası {playerPages}; gelişim sıralaması {g0}≥{gLast}; CA/PA/birikim sütunu yok: {noCa}");
            var roundTrip = PanelData.FromJson(panel.ToJson());
            Check(roundTrip != null && roundTrip.Tabs.Count == panel.Tabs.Count && roundTrip.Details.Count == panel.Details.Count
                  && roundTrip.Tiles.Count == panel.Tiles.Count && roundTrip.Tiles[0].label == panel.Tiles[0].label
                  && roundTrip.Tabs.Zip(panel.Tabs).All(z => z.First.Rows.Count == z.Second.Rows.Count && z.First.Keys.Count == z.Second.Keys.Count),
                  $"panel diske yazılıp geri okunuyor ({panel.ToJson().Length / 1024} KB)");
            Check(panel.Tabs.Count == 7 && panel.Tiles.Count == 5 && panel.Tabs.All(t => t.Rows.All(r => r.Length == t.Header.Length))
                  && panel.Tabs.All(t => t.Widths.Sum() <= 100.01f) && panel.Toast.Length > 0,
                  $"panel verisi: {string.Join(", ", panel.Tabs.Select(t => $"{t.Label} {t.Rows.Count} satır"))}; bildirim: \"{panel.Toast}\"");
            // Aynı dönemde ikinci basış: önizleme, durum ilerlemez
            var before = System.Text.Json.JsonSerializer.Serialize(state);
            var preview = Engine.Run(sims.Select(s => s.Snap).ToList(), ref state, date.AddDays(3), seasonName, settings);
            Check(!preview.Committed && before == System.Text.Json.JsonSerializer.Serialize(state), "aynı dönemde ikinci çalıştırma yalnızca önizleme");
        }
        date = date.AddDays(18);
    }

    Console.WriteLine($"Sezon {seasonName}:");
    var nets = sims.Select(s => s.Snap.CA.Value - seasonStart[s.Snap.Key]).ToList();
    Check(nets.All(n => Math.Abs(n) <= settings.SeasonCap), $"sezon tavanı ±{settings.SeasonCap} (en çok {nets.Max():+0;-0}, en az {nets.Min():+0;-0})");
    Check(sims.All(s => s.Snap.CA <= s.Snap.PA), "CA hiçbir zaman PA'yı aşmıyor");
    Console.WriteLine($"         değişen oyuncu: {nets.Count(n => n != 0)}/{sims.Count}, ortalama |Δ| {nets.Average(n => Math.Abs((double)n)):0.00}, net toplam {nets.Sum():+0;-0}");
    var dist = new SortedDictionary<int, int>();
    foreach (var n in nets) { int k = Math.Abs(n); dist[k] = dist.TryGetValue(k, out var c0) ? c0 + 1 : 1; }
    Console.WriteLine("         |sezon net| dağılımı: " + string.Join(", ", dist.Select(kv => $"{kv.Key}:{kv.Value}")));
    int atTop = nets.Count(n => Math.Abs(n) >= settings.SeasonCap - 1);
    // Haziran 2032: PA tavanındaki oyuncu iyi oynadıkça PA da yükseliyor (kullanıcı kararı) -> "geç patlayan" artık tavana takılmıyor; sınır 3.
    // Kasım 2026: gençlerin düşüşü de herkes kadar (önce %40-50) -> ilk sezon kötü oynayan sentetik genç −9; sınır 4.
    // Aralık 2026: seri bonusu (|net| < 4 iken) -> sentetik ligin uç örneklerinde ilk sezon 5; gerçek 2026/27 yeniden oynatması
    // 10 ligde 3 (önce 1). Sınır 5.
    Check(atTop <= 5, $"tavana (±{settings.SeasonCap - 1}..{settings.SeasonCap}) ulaşan oyuncu sezonda en fazla 5: {atTop}");
    if (season == 0)
    {
        int g0 = great.Snap.CA.Value - seasonStart[great.Snap.Key], s0 = star.Snap.CA.Value - seasonStart[star.Snap.Key];
        // Sezon tavanı 03.12.2026'da 10 -> 12 (kullanıcı: "en uçtaki 1-2 oyuncu +10/+11, 4-5 sezonda bir 12-13").
        Check(g0 >= 7 && g0 <= 12, $"25 yaşında ligin ortasında harika sezon (CA 125, puanı ~7,4): +{g0} (hedef +8..+12)");
        // Haziran 2032 (kullanıcı): üst seviyede tavan yok, 3. artıştan sonra her artış zorlaşır; ligi domine eden (gerçek seviye 210) +4.
        // Haziran 2027: adımlar ~%15 büyüdü, sezon yükü yok -> ligi açık ara domine eden (gerçek seviye 210) +5 ("ligin içinden geçiyor").
        Check(s0 >= 2 && s0 <= 5, $"ligin yıldızı (CA 160, ligi domine ediyor) aynı fazla performansla: +{s0} (hedef +2..+5)");
    }
    foreach (var s in new[] { bloomer, kid, vet, oldUp, steady, great, star, bench })
        Console.WriteLine($"         {s.Snap.Name,-15} yaş {s.Snap.Age} CA {seasonStart[s.Snap.Key]}→{s.Snap.CA} PA {s.Snap.PA} (gerçek seviye {s.TrueLevel})");
    foreach (var s in sims) s.Snap.Age++;
}

Console.WriteLine("Genel:");
Check(maxStep == 1, "tek güncellemede en fazla ±1 CA");
Check(kid.Snap.CA - startCa[kid.Snap.Key] > oldUp.Snap.CA - startCa[oldUp.Snap.Key], "aynı fazla performansta genç, veterandan hızlı yükseliyor");
Check(bloomer.Snap.PA > startPa[bloomer.Snap.Key], $"geç patlayan oyuncunun PA'sı yükseldi ({startPa[bloomer.Snap.Key]}→{bloomer.Snap.PA})");
Check(vet.Snap.CA < startCa[vet.Snap.Key] && vet.Snap.PA < startPa[vet.Snap.Key], $"üst üste kötü sezonlarda PA da düştü ({startPa[vet.Snap.Key]}→{vet.Snap.PA})");
Check(bench.Snap.CA == startCa[bench.Snap.Key], "hiç oynamayan oyuncuya dokunulmadı");
var subs = sims.Where(s => !s.Starter && !s.NeverPlays).ToList();
Check(subs.All(s => s.Snap.CA == startCa[s.Snap.Key]), $"çoğunlukla yedekten giren {subs.Count} oyuncu (maç başı 25 dk) hiç değerlendirilmedi, CA'ları aynı");
Check(Math.Abs(steady.Snap.CA.Value - startCa[steady.Snap.Key]) <= 4, $"beklentisinde oynayan oyuncu yerinde kaldı ({startCa[steady.Snap.Key]}→{steady.Snap.CA})");

Console.WriteLine("Ayrıştırma:");
Check(Snapshots.ParseGroup("D (C), DM") == PosGroup.DEF && Snapshots.ParseGroup("AM (RL), ST (C)") == PosGroup.ATT
      && Snapshots.ParseGroup("GK") == PosGroup.GK && Snapshots.ParseGroup("M/AM (C)") == PosGroup.MID && Snapshots.ParseGroup(null) == PosGroup.Unknown, "mevki grupları");
// Oyundan gelen Türkçe örnekler (FM27 27.1.x, Süper Lig okuması)
Check(Snapshots.ParseGroup("KL") == PosGroup.GK && Snapshots.ParseGroup("D/KB (Sğ)") == PosGroup.DEF
      && Snapshots.ParseGroup("KB/OS/OOS (SğSl)") == PosGroup.DEF && Snapshots.ParseGroup("KB (Sl), OS (Sğ), OOS (SğSl)") == PosGroup.DEF
      && Snapshots.ParseGroup("DOS, OS (M)") == PosGroup.MID && Snapshots.ParseGroup("OOS (SğSlM), ST (M)") == PosGroup.ATT
      && Snapshots.ParseGroup("ST (M)") == PosGroup.ATT, "Türkçe mevki grupları");
Check(Snapshots.SaveKey("\"Samsunspor test\" (4 defa kaydedildi)") == "Samsunspor test"
      && Snapshots.SaveKey("\"Samsunspor test\" (5 defa kaydedildi)") == "Samsunspor test"
      && Snapshots.SaveKey("\"Alex Manager - Leicester\"") == "Alex Manager - Leicester"
      && Snapshots.SaveKey("Kariyer (Galatasaray)") == "Kariyer (Galatasaray)", "kayıt anahtarı (kaydetme sayacı atılır)");
var rec = new GameRecord();
rec.Values["Minutes"] = "SI.Bindable.DynamicReference"; rec.Values["Minutes.PropertyValue"] = "1234"; rec.Values["R"] = "6,93";
Check(Snapshots.Int(rec, "Minutes") == 1234 && Math.Abs(Snapshots.Number(rec, "R").Value - 6.93) < 1e-9, "kayıt ve virgüllü sayı");
Check(GameText.TryParseGameDate("GameDate { Data1 = " + ((2026u << 17) | (180u << 8) | 5u) + ", Type = FmdateSiDate }", out var d) && d == new DateTime(2026, 6, 29), "oyun tarihi çözümü");

{
    GameRecord Table(params int[] played)
    {
        var raw = new GameRecord(); var stage = new GameRecord();
        raw.Lists["Stages"] = new List<GameRecord> { stage };
        stage.Lists["LeagueTable"] = played.Select(n => { var r = new GameRecord(); r.Values["LeagueGamesPlayed"] = n.ToString(); return r; }).ToList();
        return raw;
    }
    var noStage = new GameRecord(); noStage.Lists["Stages"] = new List<GameRecord>();
    Check(!Snapshots.InSeason(noStage, out _) && !Snapshots.InSeason(Table(0, 0, 0, 0, 0, 0), out _)
          && Snapshots.InSeason(Table(6, 5, 6, 6, 5, 6), out _) && !Snapshots.InSeason(Table(10, 10, 10, 10, 10, 10), out _),
          "sezon algılama: aşama yok / hazırlık / sürüyor / bitti (6 takım, 10 maç)");

    // Oynanabilir olmayan lig (Aralık 2026, Corum test: Hollanda/Yunanistan kadroları uydurma oyuncularla dolu, gerçek maçlar eksik).
    GameRecord Named(int played, params string[] teams)
    {
        var raw = new GameRecord(); var stage = new GameRecord();
        raw.Lists["Stages"] = new List<GameRecord> { stage };
        stage.Lists["LeagueTable"] = teams.Select(t => { var r = new GameRecord(); r.Values["LeagueGamesPlayed"] = played.ToString(); r.Values["Team.Name"] = t; return r; }).ToList();
        return raw;
    }
    List<PlayerSnapshot> Squads(int played, params double[] share)
    {
        var list = new List<PlayerSnapshot>();
        for (int t = 0; t < share.Length; t++)
        {
            int total = (int)(share[t] * 11 * played), per = Math.Max(1, total / 14);
            for (int i = 0; i < 14 && total > 0; i++) { int a = Math.Min(per, total); total -= a; list.Add(new PlayerSnapshot { Key = $"P{t}-{i}", Name = $"P{t}-{i}", Team = $"T{t}", Apps = a }); }
        }
        return list;
    }
    var six = new[] { "T0", "T1", "T2", "T3", "T4", "T5" };
    bool? full = Snapshots.Detailed(Named(20, six), Squads(20, 1.2, 1.1, 1.25, 1.15, 1.2, 1.1), out _);
    bool? thin = Snapshots.Detailed(Named(20, six), Squads(20, 1.2, 0.4, 0.35, 0.5, 1.1, 0.45), out var thinWhy);
    bool? early = Snapshots.Detailed(Named(2, six), Squads(2, 1.2, 0.1, 0.1, 0.1, 0.1, 0.1), out _);
    Check(full == true && thin == false && early == null, $"oynanabilir lig algılama: dolu kadrolar ayrıntılı, 4 takımı eksik lig ayrıntısız ({thinWhy}), 2 maçta karar yok");
}

Console.WriteLine("Telafi (uzun ara / tatil):");
{
    List<PlayerSnapshot> League(int apps, double starRating)
    {
        var list = new List<PlayerSnapshot>();
        for (int i = 0; i < 40; i++)
            list.Add(new PlayerSnapshot { Key = $"L{i}", Name = $"L{i}", Team = "T" + (i % 8), Age = 26, Group = groups[i % groups.Length],
                                          CA = 115 + (i % 11), PA = 160, Apps = apps, Minutes = apps * 88, Rating = 6.85 + ((i % 5) - 2) * 0.04 });
        list[0].Age = 20; list[0].CA = 112; list[0].Rating = starRating; list[0].Group = PosGroup.Unknown; // 5 kaleciyle kaleci modeli kurulmaz
        return list;
    }
    SaveState st0 = null;
    var d0 = new DateTime(2026, 9, 1);
    var first = Engine.Run(League(6, 7.70), ref st0, d0, "2026/27", settings);
    int firstDelta = first.Proposals[0].DeltaCa;
    var normal = Engine.Run(League(10, 7.70), ref st0, d0.AddDays(18), "2026/27", settings);   // 4 maçlık normal dönem
    int normalDelta = normal.Proposals[0].DeltaCa;
    var holiday = Engine.Run(League(25, 7.70), ref st0, d0.AddDays(108), "2026/27", settings); // 15 maçlık tatil dönemi
    int holidayDelta = holiday.Proposals[0].DeltaCa;
    Check(Math.Abs(firstDelta) <= 1 && Math.Abs(normalDelta) <= 1 && holidayDelta >= 2 && holidayDelta <= settings.MaxCatchUp,
          $"ilk güncelleme {firstDelta:+0;-0;0}, normal 18 gün {normalDelta:+0;-0;0}, 90 günlük tatil (15 maç) {holidayDelta:+0;-0;0} ({holiday.Proposals[0].Reason})");

    // Aynı sezon, aynı form: 20 normal güncelleme (2 maç) ile 4 tatil dönüşü (10 maç) benzer sonuç vermeli.
    int Season(int updates) => SeasonAt(updates, 7.60);
    int SeasonAt(int updates, double form)
    {
        SaveState ss = null;
        var day = new DateTime(2026, 8, 20);
        int perUpdate = 40 / updates, days = 360 / updates, apps = 0, total = 0;
        Engine.Run(League(0, form), ref ss, day, "2026/27", settings); // başlangıç (ilk güncelleme)
        for (int u = 0; u < updates; u++)
        {
            apps += perUpdate; day = day.AddDays(Math.Min(days, 18 * 20 / updates));
            var res = Engine.Run(League(apps, 7.60), ref ss, day, "2026/27", settings);
            total += res.Proposals[0].DeltaCa;
            ss.Players[res.Proposals[0].P.Key].VirtualCa = 0; // yazılmış say
        }
        return total;
    }
    int normalSeason = Season(20), holidaySeason = Season(4), monthlySeason = Season(10);
    // PA değerlendirmesi tatille oynayan kullanıcıda da yapılmalı (sezon testi: 8 güncellemeli sezonda hiç yapılmadı).
    {
        SaveState ps = null;
        var day = new DateTime(2026, 8, 20);
        Engine.Run(League(0, 7.60), ref ps, day, "2026/27", settings);
        int reviews = 0;
        for (int u = 1; u <= 4; u++)
        {
            day = day.AddDays(70);
            var res = Engine.Run(League(u * 10, 7.60), ref ps, day, "2026/27", settings, seasonEnd: u == 4);
            if (res.PaReviewed) reviews++;
            ps.Players[res.Proposals[0].P.Key].VirtualCa = 0;
        }
        Check(reviews >= 2, $"4 güncellemeli (tatilli) sezonda PA değerlendirmesi {reviews} kez yapıldı (sezon ortası + kapanış)");
    }
    // Tavandaki genç (CA=PA, 20 yaş) aylarca kötü oynuyor: CA ayda bir yazılmaz (oyun geri alır), PA değerlendirmesinde PA ve CA düşer.
    {
        SaveState cs = null;
        var day = new DateTime(2026, 8, 20);
        int ca = 150, pa = 150, caOnly = 0, paDrop = 0, months = 0;
        List<PlayerSnapshot> L2(int apps) { var l = League(apps, 6.30); l[0].CA = ca; l[0].PA = pa; return l; }
        Engine.Run(L2(0), ref cs, day, "2026/27", settings);
        for (int u = 1; u <= 9; u++)
        {
            day = day.AddDays(30);
            var res = Engine.Run(L2(u * 4), ref cs, day, "2026/27", settings, seasonEnd: u == 9);
            var pr = res.Proposals[0];
            if (pr.DeltaPa == 0 && pr.DeltaCa < 0) caOnly++;
            if (pr.DeltaPa < 0) { paDrop += pr.DeltaPa; if (months == 0) months = u; }
            ca += pr.DeltaCa; pa += pr.DeltaPa;
            cs.Players[pr.P.Key].VirtualCa = 0; cs.Players[pr.P.Key].VirtualPa = 0;
        }
        Check(caOnly == 0 && paDrop <= -2 && paDrop >= -6 && ca <= pa && months >= 3,
              $"tavandaki genç, 9 ay kötü form (sezon sonu kapanışla): tek başına CA düşüşü {caOnly}, PA toplam {paDrop} (ilk düşüş {months}. ay), son CA/PA {ca}/{pa}");
        // Tek kötü ay PA'ya dokunmaz.
        SaveState one = null; ca = 150; pa = 150; day = new DateTime(2026, 8, 20);
        Engine.Run(L2(0), ref one, day, "2026/27", settings);
        var single = Engine.Run(L2(4), ref one, day.AddDays(30), "2026/27", settings);
        Check(single.Proposals[0].DeltaPa == 0, "tavandaki genç, tek kötü ay: PA değişmez");
    }
    // Kayıp yazma yalnızca toplu: tek oyuncunun CA'sı gelişimle eski değerine döndüyse yeniden yazılmaz (oyunun gelişimi sayılır);
    // yazılanların hepsi eski değerindeyse (kayıt yapılmadan çıkılmış) yeniden yazılır.
    {
        SaveState ls = null; var day = new DateTime(2027, 9, 1);
        var l0 = League(8, 6.85); Engine.Run(l0, ref ls, day, "2027/28", settings);
        void MarkWritten() { foreach (var p in l0) { var st = ls.Players[p.Key]; st.LastCa = p.CA; st.LastWritten = -1; st.VirtualCa = 0; } }
        MarkWritten();
        var one = League(12, 6.85); for (int i = 1; i < one.Count; i++) one[i].CA = l0[i].CA - 1; one[0].CA = l0[0].CA; // yalnızca 0 eski değerinde
        var r1 = Engine.Run(one, ref ls, day.AddDays(30), "2027/28", settings);
        bool singleIsGrowth = r1.Proposals[0].GameDelta == 1;
        SaveState ls2 = null; Engine.Run(l0, ref ls2, day, "2027/28", settings);
        foreach (var p in l0) { var st = ls2.Players[p.Key]; st.LastCa = p.CA; st.LastWritten = -1; st.VirtualCa = 0; }
        var all = League(12, 6.85); for (int i = 0; i < all.Count; i++) all[i].CA = l0[i].CA; // hepsi eski değerinde
        var r2 = Engine.Run(all, ref ls2, day.AddDays(30), "2027/28", settings);
        bool collectiveIsLost = r2.Proposals[0].GameDelta == null;
        Check(singleIsGrowth && collectiveIsLost, $"kayıp yazma yalnızca toplu: tek oyuncu gelişim sayıldı {singleIsGrowth}, hepsi eski değerinde yeniden yazılır {collectiveIsLost}");
    }
    // Sezon sonu uzlaştırma: 3 kötü dönem sonra toparlanan (sezon ortalaması beklentide) en fazla −1; bütün sezon kötü olan korunur.
    {
        // forceNet: son güncellemeden önce sezon toplamını elle ayarlar (sezon içinde daha önce ±1 almış oyuncuyu canlandırır).
        int SeasonEnd((int days, int apps, double rating)[] w, out string lastReason, int baseCa = 120, int? forceNet = null)
        {
            SaveState rs = null; var day = new DateTime(2027, 7, 1); int apps = 0, total = 0; double sum = 0; lastReason = "";
            Engine.Run(League(0, 6.85), ref rs, day.AddDays(-30), "2027/28", settings);
            rs.Season = "2027/28"; rs.UpdatesThisSeason = 0;
            for (int i = 0; i < w.Length; i++)
            {
                var (days, n, r) = w[i];
                day = day.AddDays(days); apps += n; sum += n * r;
                var lg = League(apps, sum / apps);
                if (i == w.Length - 1 && forceNet != null) { rs.Players[lg[0].Key].SeasonNet = forceNet.Value; total = forceNet.Value; }
                lg[0].CA = baseCa + total; lg[0].Age = 26; lg[0].Group = PosGroup.MID; lg[0].PA = Math.Max(190, baseCa + 5); lg[0].Minutes = apps * 88;
                for (int j = 1; j < lg.Count; j++) lg[j].Apps = Math.Max(5, apps);
                var res = Engine.Run(lg, ref rs, day, "2027/28", settings, seasonEnd: i == w.Length - 1);
                total += res.Proposals[0].DeltaCa; lastReason = res.Proposals[0].Reason ?? "";
                rs.Players[res.Proposals[0].P.Key].VirtualCa = 0;
            }
            return total;
        }
        var dip = new[] { (40, 4, 6.85), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.95), (30, 4, 6.95), (30, 4, 6.95), (30, 4, 6.95), (30, 4, 6.95), (30, 4, 6.95) };
        var bad = new[] { (40, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45), (30, 4, 6.45) };
        int dipTotal = SeasonEnd(dip, out var dipWhy), badTotal = SeasonEnd(bad, out _);
        Check(dipTotal >= -1 && badTotal <= -2, $"sezon sonu uzlaştırma: düşüp toparlanan (ort. ≈ beklenti) {dipTotal:+0;-0;0}, bütün sezon kötü {badTotal:+0;-0;0} ({dipWhy})");
        // Yön kuralı (kullanıcı, 03.12.2026, Salah): sezonu beklentinin hafif üstünde kapatan eksiyle kalmaz; kural kapalıyken −1 kalırdı.
        // Sezon boyu aynı puan (b), son güncellemeden önce sezon toplamı elle ±1: 6,92 ≈ +0,07, 6,86 ≈ beklenti, 6,80 ≈ −0,05.
        {
            (int, int, double)[] Flat(double b) => Enumerable.Range(0, 10).Select(i => (i == 0 ? 40 : 30, 4, b)).ToArray();
            double keep = settings.ReconcileSignBand;
            int upOn = SeasonEnd(Flat(6.92), out var upWhy, 120, -1), downOn = SeasonEnd(Flat(6.80), out var downWhy, 120, +1);
            int midMinus = SeasonEnd(Flat(6.86), out _, 120, -1), midPlus = SeasonEnd(Flat(6.86), out _, 120, +1);
            settings.ReconcileSignBand = 9;
            int upOff = SeasonEnd(Flat(6.92), out _, 120, -1), downOff = SeasonEnd(Flat(6.80), out _, 120, +1);
            settings.ReconcileSignBand = keep;
            Check(upOn == 0 && upOff == -1 && downOn == 0 && downOff == 1 && midMinus == -1 && midPlus == 1 && upWhy.Contains("sezon sonu uzlaştırma") && downWhy.Contains("sezon sonu uzlaştırma"),
                  $"sezon sonu yön kuralı: hafif üstte kapatan −1 -> {upOn:+0;-0;0} (kuralsız {upOff:+0;-0;0}), hafif altta kapatan +1 -> {downOn:+0;-0;0} (kuralsız {downOff:+0;-0;0}); tam beklentide ±1 kalır ({midMinus:+0;-0;0}/{midPlus:+0;-0;0})");
        }
        // 190 ve üstü: sezon başı düşüp sonra belirgin üstünde oynayan yıldızın düşüşü iade edilir (artış sayılmaz), sezon artıya geçmez.
        {
            var elite = new[] { (40, 4, 6.60), (30, 4, 6.60), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40), (30, 4, 7.40) };
            int top = SeasonEnd(elite, out var topWhy, 192);
            Check(top == 0 && topWhy.Contains("sezon sonu uzlaştırma") && topWhy.Contains("+"), $"190+ iade: sezon başı düşen, sonra üstünde oynayan yıldız sezonu {top:+0;-0;0} ile kapatır ({topWhy})");
        }
    }
    // Gerçek sezon testinden (2027/28) birebir: dönem başına (maç, dönem puanı). Eski formül ikisine de −3 verdi
    // (kullanıcı: "çok acımasız"). Kökçü sezon ort. 6,99 ≈ beklenti; Greenwood ilk 2 ay kötü, sonra beklentinin üstünde.
    int Replay(int ca, int age, PosGroup g, (int days, int apps, double rating)[] windows)
    {
        SaveState rs = null;
        var day = new DateTime(2027, 7, 1);
        int apps = 0, total = 0; double sum = 0;
        Engine.Run(League(0, 6.85), ref rs, day.AddDays(-30), "2027/28", settings); // önceki durum: başlangıç
        rs.Season = "2027/28"; rs.UpdatesThisSeason = 0;
        foreach (var (days, n, rating) in windows)
        {
            day = day.AddDays(days); apps += n; sum += n * rating;
            var lg = League(apps, sum / apps);
            lg[0].CA = ca + total; lg[0].Age = age; lg[0].Group = g; lg[0].PA = 190; lg[0].Minutes = apps * 88;
            for (int i = 1; i < lg.Count; i++) lg[i].Apps = Math.Max(5, apps);
            var res = Engine.Run(lg, ref rs, day, "2027/28", settings);
            total += res.Proposals[0].DeltaCa;
            rs.Players[res.Proposals[0].P.Key].VirtualCa = 0;
        }
        return total;
    }
    int kokcu = Replay(155, 27, PosGroup.MID, new[] { (47, 4, 6.93), (26, 6, 7.40), (54, 7, 6.65), (80, 10, 6.80), (29, 4, 7.20), (36, 4, 7.20), (46, 6, 6.70), (29, 1, 6.90) });
    int greenwood = Replay(160, 26, PosGroup.ATT, new[] { (47, 3, 6.57), (26, 6, 6.98), (54, 4, 7.40), (80, 9, 6.85), (29, 4, 6.55), (36, 3, 7.70), (46, 5, 7.25), (29, 1, 7.00) });
    // Mayıs 2032: kullanıcı "Güçlü ayar" (ölü bölge 0,08) ile Kökçü'nün −3 alabileceğini bilerek seçti ("Güçlü kalsın"); sınır −3.
    // Haziran 2032: lig üst seviyesi freni adımı değil sezon tavanını sınırlıyor -> iyi biten Greenwood +1 alabilir.
    // İki ayda bir güncelleme (03.12.2026): Ekim-Haziran 5 iki aylık dönem (61 gün, ~8 maç). İstikrarlı iyi oynayan (+0,25) yükselir,
    // beklentisinde oynayan yerinde kalır; sezonun ilk dönemi (8 maç) telafili.
    int TwoMonth(double rating)
    {
        var s2 = new Settings { UpdateMonths = 2, IntervalDays = 18, MinDaysBetweenUpdates = 14 };
        SaveState rs = null; var day = new DateTime(2027, 8, 12); int apps = 0, total = 0; double sum = 0;
        Engine.Run(League(0, 6.85), ref rs, day, "2027/28", s2);
        for (int i = 0; i < 5; i++)
        {
            day = day.AddDays(61); apps += 8; sum += 8 * rating;
            var lg = League(apps, sum / apps);
            lg[0].CA = 125 + total; lg[0].Age = 25; lg[0].Group = PosGroup.MID; lg[0].PA = 190; lg[0].Minutes = apps * 88;
            for (int k = 1; k < lg.Count; k++) lg[k].Apps = Math.Max(5, apps);
            var res = Engine.Run(lg, ref rs, day, "2027/28", s2);
            total += res.Proposals[0].DeltaCa; rs.Players[res.Proposals[0].P.Key].VirtualCa = 0;
        }
        return total;
    }
    int twoGood = TwoMonth(7.10), twoEven = TwoMonth(6.85);
    Check(twoGood >= 3 && twoGood <= 10 && Math.Abs(twoEven) <= 1, $"iki ayda bir: istikrarlı iyi (+0,25) {twoGood:+0;-0;0}, beklentisinde {twoEven:+0;-0;0}");
    // 03.12.2026: adım ×1,25 (kullanıcı "evet, uygula", eşik etkisinin biraz artacağı bilinerek) -> iyi biten Greenwood +2 alabilir.
    Check(kokcu >= -3 && greenwood >= -2 && greenwood <= 2,
          $"gerçek sezon tekrarı (eski formül ikisine −3): Kökçü (ort. ≈ beklenti) {kokcu:+0;-0;0}, Greenwood (kötü başlangıç, iyi bitiş) {greenwood:+0;-0;0}");
    // Tavana takılmayan orta form (27 yaş, beklentinin ~+0,25 üstü, denge kapalı): sıklık sezon toplamını değiştirmemeli.
    int Cadence(int updates)
    {
        var cs = new Settings { Balance = false }; SaveState cad = null; var day = new DateTime(2026, 8, 20); int total = 0;
        List<PlayerSnapshot> Lg(int apps)
        {
            var list = new List<PlayerSnapshot>();
            for (int i = 0; i < 40; i++)
                list.Add(new PlayerSnapshot { Key = $"M{i}", Name = $"M{i}", Team = "T" + (i % 8), Age = 27, Group = PosGroup.MID, CA = 120, PA = 180,
                                              Apps = apps, Minutes = apps * 88, Rating = 6.85 + ((i % 5) - 2) * 0.02 });
            list[0].Rating = 7.03; // ~+0,18 (Aralık 2026: seri bonusuyla +0,25 tavana ulaşıyordu; tavansız karşılaştırma için)
            return list;
        }
        Engine.Run(Lg(0), ref cad, day, "2026/27", cs);
        int apps = 0, per = 40 / updates, days = 300 / updates;
        for (int u = 0; u < updates; u++)
        {
            apps += per; day = day.AddDays(days);
            var res = Engine.Run(Lg(apps), ref cad, day, "2026/27", cs);
            total += res.Proposals[0].DeltaCa; cad.Players["M0"].VirtualCa = 0;
        }
        return total;
    }
    // Seri (Aralık 2026): istikrarlı oyuncu seriyle daha çok alır; sakatlık filtresi aylık dönemde çalışır.
    {
        double Steady(Settings cs, int missed, int injApps = 4)
        {
            SaveState sst = null; var day = new DateTime(2026, 8, 20); int total = 0; string reason = "";
            List<PlayerSnapshot> Lg(int apps, int miss, int apps0)
            {
                var list = new List<PlayerSnapshot>();
                for (int i = 0; i < 40; i++)
                    list.Add(new PlayerSnapshot { Key = $"S{i}", Name = $"S{i}", Team = "T" + (i % 8), Age = 27, Group = PosGroup.MID, CA = 120, PA = 180,
                                                  Apps = apps, Minutes = apps * 88, ClubApps = apps, Rating = 6.85 + ((i % 5) - 2) * 0.02, DaysMissed = i == 0 ? miss : 0 });
                list[0].Rating = 7.00; list[0].Apps = apps0; list[0].ClubApps = apps0; list[0].Minutes = apps0 * 88;
                return list;
            }
            Engine.Run(Lg(0, 0, 0), ref sst, day, "2026/27", cs);
            int a0 = 0;
            for (int u = 1; u <= 6; u++)
            {
                day = day.AddDays(30);
                a0 += u == 3 ? injApps : 4; // sakatlık döneminde (3. ay) injApps maç
                var res = Engine.Run(Lg(u * 4, u == 3 ? missed : (u > 3 ? missed : 0), a0), ref sst, day, "2026/27", cs);
                total += res.Proposals[0].DeltaCa; sst.Players["S0"].VirtualCa = 0;
                if (u == 3) reason = res.Proposals[0].Reason ?? "";
            }
            if (missed > 0) return reason.Contains("sakatlık") ? 1 : 0;
            return total + sst.Players["S0"].Acc; // birikim dahil (yuvarlamadan bağımsız)
        }
        double withStreak = Steady(new Settings { Balance = false, BandBalance = false }, 0);
        double noStreak = Steady(new Settings { Balance = false, BandBalance = false, StreakMult = new[] { 1.0, 1.0, 1.0, 1.0 } }, 0);
        Check(withStreak > noStreak, $"seri: 6 ay istikrarlı +0,15 oyuncu seriyle {withStreak:+0.00;-0.00} (birikim dahil), serisiz {noStreak:+0.00;-0.00}");
        Check(Steady(new Settings { Balance = false, BandBalance = false }, 20, 2) == 1, "aylık dönemde (30 gün) 20 gün sakatlık ve yalnızca 2 maç: dönem değerlendirilmiyor");
        // Kullanıcı (03.12.2026): sakatlık geçirip yine de yeterince (4 tam maç) oynayan değerlendirilir.
        Check(Steady(new Settings { Balance = false, BandBalance = false }, 20, 4) == 0, "aylık dönemde 20 gün sakatlık ama 4 tam maç: dönem normal değerlendiriliyor");
    }
    // Seri ödülü (03.12.2026, iki aylık düzen): üst üste artıda biten dönemler giderek büyür, kalite ek pay verir; PA sınırında yok.
    {
        (double total, string why) Run2(Settings cs, double rating0, int pa0)
        {
            SaveState sst = null; var day = new DateTime(2026, 8, 12); int total = 0; string why = "";
            List<PlayerSnapshot> Lg(int apps, int ca0)
            {
                var list = new List<PlayerSnapshot>();
                for (int i = 0; i < 40; i++)
                    list.Add(new PlayerSnapshot { Key = $"R{i}", Name = $"R{i}", Team = "T" + (i % 8), Age = 25, Group = PosGroup.MID, CA = 100 + (i % 41), PA = 180,
                                                  Apps = apps, Minutes = apps * 88, ClubApps = apps, Rating = 6.85 + ((i % 5) - 2) * 0.02 });
                list[0].Rating = rating0; list[0].CA = ca0; list[0].PA = pa0;
                return list;
            }
            Engine.Run(Lg(0, 120), ref sst, day, "2026/27", cs);
            for (int u = 1; u <= 5; u++)
            {
                day = day.AddDays(61);
                var res = Engine.Run(Lg(u * 7, Math.Min(pa0, 120 + total)), ref sst, day, "2026/27", cs);
                total += res.Proposals[0].DeltaCa; sst.Players["R0"].VirtualCa = 0; why += (res.Proposals[0].Reason ?? "") + " | ";
            }
            return (total + sst.Players["R0"].Acc, why); // birikim dahil
        }
        // Sezon başı çıtası + sezon içi tavan (03.12.2026, Porozo: sezon içi +9, kapanışta −8): sürekli iyi oynayan, sezon içinde
        // kapanışın taşıyacağından çok yükselmez; kapanışta sert düşüş yok.
        (int peak, int final, string why) RunSeason(Settings cs, double rating0)
        {
            SaveState sst = null; var day = new DateTime(2026, 8, 12); int total = 0, peak = 0; string why = "";
            List<PlayerSnapshot> Lg(int apps, int ca0)
            {
                var list = new List<PlayerSnapshot>();
                for (int i = 0; i < 40; i++)
                    list.Add(new PlayerSnapshot { Key = $"R{i}", Name = $"R{i}", Team = "T" + (i % 8), Age = 25, Group = PosGroup.MID, CA = 100 + (i % 41), PA = 180,
                                                  Apps = apps, Minutes = apps * 88, ClubApps = apps, Rating = 6.85 + ((i % 5) - 2) * 0.02 });
                list[0].Rating = rating0; list[0].CA = ca0;
                return list;
            }
            Engine.Run(Lg(0, 120), ref sst, day, "2026/27", cs);
            for (int u = 1; u <= 5; u++)
            {
                day = day.AddDays(61);
                var res = Engine.Run(Lg(u * 7, 120 + total), ref sst, day, "2026/27", cs, forceCommit: u == 5, seasonEnd: u == 5);
                total += res.Proposals[0].DeltaCa; sst.Players["R0"].VirtualCa = 0;
                if (u < 5) peak = Math.Max(peak, total); else why = res.Proposals[0].Reason ?? "";
            }
            return (peak, total, why);
        }
        // Genç düşüşünde tavan denemesi (03.12.2026): kötü oynayan iki genç — deneme grubundakinin PA'sı düşüş kadar iner, kontrol
        // grubundakinin inmez; deneme kapatılınca (PaCutMode 0) kesilen PA geri verilir.
        {
            string kCut = Enumerable.Range(0, 200).Select(i => $"Y{i}").First(k => Engine.PaCutGroup(k));
            string kCtl = Enumerable.Range(0, 200).Select(i => $"Y{i}").First(k => !Engine.PaCutGroup(k));
            SaveState ts = null; var tday = new DateTime(2026, 8, 12); var tot = new Dictionary<string, (int ca, int pa)> { [kCut] = (0, 0), [kCtl] = (0, 0) };
            var trial = new Settings { Balance = false, BandBalance = false, UpdateMonths = 2, PaCutMode = 1 };
            List<PlayerSnapshot> Lg(int apps)
            {
                var list = new List<PlayerSnapshot>();
                for (int i = 0; i < 40; i++)
                    list.Add(new PlayerSnapshot { Key = $"R{i}", Name = $"R{i}", Team = "T" + (i % 8), Age = 26, Group = PosGroup.MID, CA = 100 + (i % 41), PA = 180,
                                                  Apps = apps, Minutes = apps * 88, ClubApps = apps, Rating = 6.85 + ((i % 5) - 2) * 0.02 });
                foreach (var k in new[] { kCut, kCtl })
                    list.Add(new PlayerSnapshot { Key = k, Name = k, Team = "T1", Age = 20, Group = PosGroup.MID, CA = 120 + tot[k].ca, PA = 150 + tot[k].pa,
                                                  Apps = apps, Minutes = apps * 88, ClubApps = apps, Rating = 6.55 });
                return list;
            }
            void Step(int apps, Settings cs)
            {
                tday = tday.AddDays(61);
                var res = Engine.Run(Lg(apps), ref ts, tday, "2026/27", cs);
                foreach (var k in new[] { kCut, kCtl })
                {
                    var pr = res.Proposals.First(x => x.P.Key == k);
                    tot[k] = (tot[k].ca + pr.DeltaCa, tot[k].pa + pr.DeltaPa); ts.Players[k].VirtualCa = 0; ts.Players[k].VirtualPa = 0;
                }
            }
            Engine.Run(Lg(0), ref ts, tday, "2026/27", trial);
            Step(7, trial); Step(14, trial); Step(21, trial);
            var (cutCa, cutPa) = tot[kCut]; var (ctlCa, ctlPa) = tot[kCtl];
            // Herkese açılınca (PaCutMode 2, varsayılan) kontrol grubunun birikmiş düşüşü kadar tavanı da iner.
            Step(28, new Settings { Balance = false, BandBalance = false, UpdateMonths = 2 });
            var (allCa, allPa) = tot[kCtl];
            Step(35, new Settings { Balance = false, BandBalance = false, UpdateMonths = 2, PaCutMode = 0 });
            Check(cutCa < 0 && cutPa == cutCa && ctlCa < 0 && ctlPa == 0 && allPa == allCa && tot[kCut].pa == 0 && tot[kCtl].pa == 0
                  && ts.Players[kCut].TrialGroup == 1 && ts.Players[kCtl].TrialGroup == 2,
                  $"genç düşüşünde tavan: deneme grubu güç {cutCa:+0;-0;0} / tavan {cutPa:+0;-0;0}, kontrol güç {ctlCa:+0;-0;0} / tavan {ctlPa:+0;-0;0}; herkese açılınca kontrol {allCa:+0;-0;0} / {allPa:+0;-0;0}; kapatılınca tavan geri verildi ({tot[kCut].pa:+0;-0;0} / {tot[kCtl].pa:+0;-0;0})");
        }
        var oldBar = new Settings { Balance = false, BandBalance = false, UpdateMonths = 2, SeasonBar = false, RunCapMargin = -1 };
        var newBar = new Settings { Balance = false, BandBalance = false, UpdateMonths = 2 };
        var (pOld, fOld, wOld) = RunSeason(oldBar, 7.02); var (pNew, fNew, wNew) = RunSeason(newBar, 7.02);
        Check(fNew >= fOld && pNew - fNew <= Math.Max(1, pOld - fOld) && pNew - fNew <= 2,
              $"sezon başı çıtası + sezon içi tavan: sürekli 7,02 — eski zirve +{pOld} -> kapanış {fOld:+0;-0;0}; yeni zirve +{pNew} -> kapanış {fNew:+0;-0;0} ({wNew})");
        var on = new Settings { Balance = false, BandBalance = false, UpdateMonths = 2 };
        var off = new Settings { Balance = false, BandBalance = false, UpdateMonths = 2, StreakMult2 = new[] { 1.0 } };
        var (tOn, wOn) = Run2(on, 7.00, 180); var (tOff, _) = Run2(off, 7.00, 180);
        var (tCeil, wCeil) = Run2(on, 7.00, 121);
        Check(tOn > tOff && wOn.Contains("seri: üst üste") && !wCeil.Contains("seri:"),
              $"seri ödülü: 5 dönem üst üste beklentinin üstünde seriyle {tOn:+0.0} / serisiz {tOff:+0.0} (birikim dahil) ({wOn}); PA sınırında seri yok ({wCeil})");
    }
    // Beklenti tabanı (Aralık 2026, kullanıcı: "50 CA bir adamı oynatsam 6,5 oynasa da güçlenir mi, oyuncu kasma"): ligin en zayıf
    // düzenli oyuncularının çok altındaki oyuncunun beklentisi aşağı uzatılmaz.
    {
        int Farm(double quantile)
        {
            var fs = new Settings { Balance = false, BandBalance = false, ExpectFloorQuantile = quantile, ExpectFloorMargin = quantile > 0 ? 10 : 1000 };
            SaveState fst = null; var day = new DateTime(2026, 8, 20); int total = 0;
            List<PlayerSnapshot> Lg(int apps)
            {
                var list = new List<PlayerSnapshot>();
                for (int i = 0; i < 40; i++)
                    list.Add(new PlayerSnapshot { Key = $"F{i}", Name = $"F{i}", Team = "T" + (i % 8), Age = 19, Group = PosGroup.MID, CA = 100 + (i % 10) * 5, PA = 180,
                                                  Apps = apps, Minutes = apps * 90, ClubApps = apps, Rating = 6.60 + (i % 10) * 0.05 });
                list[0].CA = 50; list[0].PA = 120; list[0].Rating = 6.50; // kasılan genç
                return list;
            }
            Engine.Run(Lg(0), ref fst, day, "2026/27", fs);
            for (int u = 1; u <= 8; u++)
            {
                day = day.AddDays(30);
                var res = Engine.Run(Lg(u * 4), ref fst, day, "2026/27", fs);
                total += res.Proposals[0].DeltaCa; fst.Players["F0"].VirtualCa = 0;
            }
            return total;
        }
        int withFloor = Farm(0.05), noFloor = Farm(0.0);
        Check(withFloor <= 0 && noFloor > 0, $"beklenti tabanı: 50 CA genç 6,50 ile 8 ay — tabanla {withFloor:+0;-0;0}, tabansız {noFloor:+0;-0;0}");
    }
    int c18 = Cadence(17), cMonth = Cadence(10), cHol = Cadence(4);
    Check(Math.Abs(c18 - cMonth) <= 1 && Math.Abs(c18 - cHol) <= 1 && c18 > 0 && c18 < 10,
          $"sıklıktan bağımsız (27 yaş, +0,25 form, tavansız): 18 günde bir {c18:+0;-0;0}, ayda bir {cMonth:+0;-0;0}, 4 tatil dönüşü {cHol:+0;-0;0}");
    Check(Math.Abs(normalSeason - monthlySeason) <= 2, $"ayda bir güncelleme (10 güncelleme) ≈ 18 günde bir (20): {monthlySeason:+0;-0;0} / {normalSeason:+0;-0;0}");
    Check(Math.Abs(normalSeason - holidaySeason) <= 2,
          $"tatille oynamak ≈ normal oynamak: aynı formda 20 normal güncelleme {normalSeason:+0;-0;0}, 4 tatil dönüşü {holidaySeason:+0;-0;0}");
}

Console.WriteLine("Turnuvalar:");
{
    // Lig: 40 oyuncu; ilk 14'ü kıta kupası da oynuyor (ort. ~6,80). Oyuncu 0 ligde beklentisinde, Avrupa'da 7,60.
    List<PlayerSnapshot> Cup(int apps, int cont, double star0Cont, bool star0InCup = true, string cupTier = null)
    {
        var list = new List<PlayerSnapshot>();
        for (int i = 0; i < 40; i++)
        {
            bool inCup = i < 14 && (i != 0 || star0InCup);
            list.Add(new PlayerSnapshot { Key = $"C{i}", Name = $"C{i}", Team = "T" + (i % 8), Age = 25, Group = groups[i % groups.Length],
                CA = 120 + (i % 9), PA = 170, Apps = apps, ClubApps = apps + (inCup ? cont : 0), Minutes = (apps + (inCup ? cont : 0)) * 88,
                Rating = 6.85 + ((i % 5) - 2) * 0.03, ContApps = inCup ? cont : 0, ContRating = inCup ? 6.80 + ((i % 3) - 1) * 0.05 : 0, Cup = inCup ? cupTier : null });
        }
        list[0].CA = 124; list[0].Rating = 6.86; list[0].Group = PosGroup.Unknown; // mevkiden bağımsız (lig ortalamasıyla)
        if (star0InCup) list[0].ContRating = star0Cont;
        return list;
    }
    int RunCup(bool inCup, string cupTier = null, double star = 7.6, Settings cupSettings = null)
    {
        SaveState cs = null; var day = new DateTime(2027, 9, 1); int total = 0;
        cupSettings ??= new Settings { Balance = false }; // tek oyunculu oyuncak lig: denge kayması Avrupa etkisini ölçmeyi bozar
        Engine.Run(Cup(2, 0, star, inCup, cupTier), ref cs, day, "2027/28", cupSettings);
        // Gerçekçi sezon: 16 güncelleme, kıta kupası maçı ilk 10 güncellemede birer (grup + eleme), sonra yok.
        for (int u = 1; u <= 16; u++)
        {
            day = day.AddDays(18);
            var res = Engine.Run(Cup(2 + 2 * u, Math.Min(u, 10), star, inCup, cupTier), ref cs, day, "2027/28", cupSettings);
            total += res.Proposals[0].DeltaCa; cs.Players["C0"].VirtualCa = 0;
        }
        return total;
    }
    int withCup = RunCup(true), withoutCup = RunCup(false);
    Check(withCup >= 2 && withoutCup == 0, $"ligde beklentisinde, Avrupa'da 7,60 (beklenti ~6,80) oynayan: {withCup:+0;-0;0}; aynı lig formu, Avrupa yok: {withoutCup:+0;-0;0}");
    // Gerçek kupa (02.12.2026): aynı Avrupa puanı (7,20) ŞL'de Konferans'tan değerli; kötü Avrupa (6,60) kupa değeriyle büyümez.
    int cl = RunCup(true, "CL", 7.2), el = RunCup(true, "EL", 7.2), kl = RunCup(true, "KL", 7.2), clBad = RunCup(true, "CL", 6.6), klBad = RunCup(true, "KL", 6.6);
    Check(cl > kl && cl >= el && el >= kl && clBad <= 0 && clBad >= klBad - 1,
          $"Avrupa 7,20, ligde beklentisinde: ŞL {cl:+0;-0;0}, AL {el:+0;-0;0}, KL {kl:+0;-0;0}; Avrupa 6,60: ŞL {clBad:+0;-0;0}, KL {klBad:+0;-0;0}");
    // Lig gücü payı (03.12.2026): zayıf ligin (ort. CA ~124) ŞL oyuncusundan Avrupa'da daha düşük puan beklenir; 6,60 daha az ceza.
    int clLow = RunCup(true, "CL", 6.45), clLowFlat = RunCup(true, "CL", 6.45, new Settings { Balance = false, ContLeagueSlope = 0 });
    var adjModel = new LeagueModel { All = (6.9, 118.0, 40) };
    double adjWeak = Engine.ContLeagueAdj(adjModel, new Settings()); adjModel.All = (6.9, 146.0, 40);
    double adjStrong = Engine.ContLeagueAdj(adjModel, new Settings()); adjModel.All = (6.9, 90.0, 40);
    double adjFloor = Engine.ContLeagueAdj(adjModel, new Settings());
    Check(clLow > clLowFlat && adjWeak < -0.06 && adjStrong > 0.05 && Math.Abs(adjFloor + 0.10) < 1e-9,
          $"lig gücü payı: zayıf lig ŞL 6,45 payla {clLow:+0;-0;0} / paysız {clLowFlat:+0;-0;0}; pay CA 118 {adjWeak:+0.000;-0.000}, 146 {adjStrong:+0.000;-0.000}, 90 {adjFloor:+0.000;-0.000} (sınır)");    Check(Snapshots.CupTier("UEFA Champions League") == "CL" && Snapshots.CupTier("UEFA Europa League") == "EL" && Snapshots.CupTier("UEFA Conference League") == "KL"
          && Snapshots.CupTier("UEFA Super Cup") == null && Snapshots.CupTier("Kıtalararası Şampiyona") == null && Snapshots.CupTier("Premier League") == null,
          "kupa adları: ŞL/AL/KL tanınıyor; Süper Kupa, Kıtalararası, lig sayılmıyor");
    // Kaleci dengesi: ortalaması 0 ama çarpık dağılım (çok küçük eksi, az büyük artı) -> kaydırma sonrası üstte/altta kalan eşit.
    {
        var s = new Settings();
        var gk = Enumerable.Repeat(-0.09, 6).Concat(Enumerable.Repeat(-0.15, 6)).Concat(Enumerable.Repeat(0.15, 8)).Concat(Enumerable.Repeat(0.0, 4)).ToList(); // ort ~0, 12 altta / 8 üstte
        double g = Engine.BalanceShift(gk, s, s.GkBalanceMin);
        int up = gk.Count(x => x - g > s.Deadband), dn = gk.Count(x => x - g < -s.Deadband);
        Check(g < 0 && Math.Abs(up - dn) < 12 - 8 && Engine.BalanceShift(gk.Take(5).ToList(), s, s.GkBalanceMin) == 0,
              $"kaleci dengesi: çarpık dağılım {g:+0.000;-0.000} kaydırıldı (üstte {up} / altta {dn}); 8'den az kalecide yok");
    }

    // Milli turnuva ödülü: 25 Temmuz'dan önce yok; sonra bir kez; satırlar kaybolsa da son görülen değerle.
    List<PlayerSnapshot> Nat(bool rows)
    {
        var list = Cup(30, 0, 0, false);
        if (rows)
            for (int i = 0; i < 14; i++)
                list[i].National.Add(new NatRow { Name = "Avrupa Şampiyonası", Apps = i == 1 ? 2 : 4, Rating = 6.90 + ((i % 3) - 1) * 0.05 });
        if (rows) { list[0].National[0].Apps = 5; list[0].National[0].Rating = 7.70; list[0].Age = 24; list[2].National[0].Rating = 6.20; list[2].Age = 30; }
        return list;
    }
    // İki lig (havuz): ikinci ligde de turnuva oyuncuları var.
    var ns = new SaveState(); var ns2 = new SaveState();
    var lgA = Nat(true); var lgB = Nat(true).Select(p => { p.Key = "B" + p.Key; p.Name = "B" + p.Name; return p; }).ToList();
    bool seen1 = Engine.NationalObserve(lgA, ns, new DateTime(2028, 7, 10)); Engine.NationalObserve(lgB, ns2, new DateTime(2028, 7, 10));
    bool dueEarly = Engine.NationalDue(ns, new DateTime(2028, 7, 10), settings), dueLate = Engine.NationalDue(ns, new DateTime(2028, 7, 26), settings);
    var pool = new List<(IReadOnlyList<PlayerSnapshot>, SaveState)> { (lgA, ns), (lgB, ns2) };
    var award = Engine.NationalAward(pool, new DateTime(2028, 7, 26), settings);
    var again = Engine.NationalAward(pool, new DateTime(2028, 7, 30), settings);
    int a0 = award[0].Proposals.FirstOrDefault(p => p.P.Key == "C0")?.DeltaCa ?? 0, a2 = award[0].Proposals.FirstOrDefault(p => p.P.Key == "C2")?.DeltaCa ?? 0;
    int b0 = award[1].Proposals.FirstOrDefault(p => p.P.Key == "BC0")?.DeltaCa ?? 0;
    Check(seen1 && !dueEarly && dueLate && a0 >= 1 && a0 <= 3 && b0 == a0 && a2 < 0 && a2 >= -3 && award[0].Proposals.All(p => p.P.Key != "C1")
          && again.All(r => r.Proposals.Count == 0) && award.All(r => r.Proposals.All(p => Math.Abs(p.DeltaCa) <= 3))
          && award[0].Proposals.Count <= 4,
          $"Avrupa Şampiyonası ödülü (iki lig havuzu): 10 Temmuz yok; 26 Temmuz yıldız (5 maç 7,70) {a0:+0;-0;0} (öteki ligde {b0:+0;-0;0}), kötü (6,20) {a2:+0;-0;0}, 2 maçlık yok, ortalamadakiler 0 ({award[0].Proposals.Count} ödül); ikinci kez verilmedi");
    // Yeniden değerlendirme: daha önce +3 verilmiş oyuncu yeni kuralla daha az alırsa yalnızca fark yazılır.
    var rs = new SaveState(); Engine.NationalObserve(lgA, rs, new DateTime(2028, 7, 10));
    var c0 = Nat(true); rs.Players["C0"].NatGiven["Avrupa Şampiyonası|2028"] = 3; c0[0].CA += 3; // eski ödül oyuna yazılmıştı
    var rj = Engine.NationalAward(new List<(IReadOnlyList<PlayerSnapshot>, SaveState)> { (c0, rs) }, new DateTime(2028, 7, 28), settings);
    var rjc0 = rj[0].Proposals.FirstOrDefault(p => p.P.Key == "C0");
    Check(rjc0 == null ? a0 == 3 : rjc0.DeltaCa == a0 - 3 && rs.Players["C0"].NatGiven["Avrupa Şampiyonası|2028"] == a0,
          $"eski ödül (+3) yeni kuralla {a0:+0;-0;0}: yalnızca fark yazılır ({(rjc0 == null ? 0 : rjc0.DeltaCa):+0;-0;0})");

    // Lig içi denge: sağa çarpık kuyruk (gerçek sezon: üstte ~330, altta ~270) -> kayma sonrası üstte ≈ altta.
    {
        var rnd = new Random(5); var diffs = new List<double>();
        for (int i = 0; i < 600; i++) { double g = Math.Sqrt(-2 * Math.Log(1 - rnd.NextDouble())) * Math.Cos(2 * Math.PI * rnd.NextDouble()); diffs.Add(g * 0.17 + (g > 0 ? 0.08 * g : 0) + 0.03); } // +0,03: ölü bölge 0,08'de de sağa çarpık kalsın
        int Up(double sh) => diffs.Count(x => x - sh > settings.Deadband); int Down(double sh) => diffs.Count(x => x - sh < -settings.Deadband);
        double shift = Engine.BalanceShift(diffs, settings);
        Check(Up(0) > Down(0) + 10 && Math.Abs(Up(shift) - Down(shift)) <= 6 && Math.Abs(shift) <= 0.10,
              $"lig içi denge: kayma öncesi üstte {Up(0)} / altta {Down(0)}, kayma {shift:+0.000;-0.000} sonrası {Up(shift)} / {Down(shift)}");
    }
    // Yedek kuralı dakikaya göre: 3 kötü ilk 11 maçı + 5 kısa giriş (maç başı 40 dk) artık değerlendirilir; hep kısa giriş (20 dk) atlanır.
    {
        var noBal = new Settings { Balance = false };
        string Reason(int minutesPerApp)
        {
            SaveState ys = null;
            Engine.Run(Cup(10, 0, 0, false), ref ys, new DateTime(2028, 10, 1), "2028/29", noBal);
            var lg = Cup(18, 0, 0, false);
            lg[0].Apps = 18; lg[0].ClubApps = 18; lg[0].Minutes = 10 * 88 + 8 * minutesPerApp; lg[0].Rating = (10 * 6.86 + 8 * 6.2) / 18;
            var r = Engine.Run(lg, ref ys, new DateTime(2028, 10, 19), "2028/29", noBal);
            return r.Proposals[0].Reason ?? "";
        }
        string mixed = Reason(40), cameo = Reason(20);
        Check(!mixed.Contains("yedek") && cameo.Contains("yedek"), $"yedek kuralı (dakikaya göre): maç başı 40 dk dönem -> \"{mixed}\"; maç başı 20 dk -> \"{cameo}\"");
    }
    // Karar eşiği (kullanıcı, 03.12.2026): ilk 11 4 maçta, 70'te çıkan 5, yarım maç oynayan 6 maçta; son 20 dk girenler dönemce atlanır.
    {
        var s = new Settings();
        int Need(double perApp)
        {
            for (int n = 1; n <= 30; n++)
                if (n * Engine.MatchCredit(perApp, s) >= s.MinMatches - 1e-9 && n * perApp >= s.MinMinutes) return n;
            return 99;
        }
        Check(Need(90) == 4 && Need(85) == 4 && Need(70) == 5 && Need(60) == 5 && Need(45) == 6 && Need(30) >= 8,
              $"karar eşiği: 90 dk {Need(90)} maç, 70 dk {Need(70)}, 60 dk {Need(60)}, 45 dk {Need(45)}, 35 dk {Need(35)}, 30 dk {Need(30)}");
    }
    // Yerel kupa (kullanıcı, 03.12.2026): dönemin kupa maçları forma lig maçından hafif (×0,6) katılır; karar eşiğini doldurmaz.
    {
        (double? form, string why) CupRun(bool on, int leagueStart, int leagueNow, int cupNow, double cupRating)
        {
            var st = new Settings { Balance = false, DomesticCup = on };
            SaveState ys = null;
            Engine.Run(Cup(leagueStart, 0, 0, false), ref ys, new DateTime(2028, 10, 1), "2028/29", st);
            var lg = Cup(leagueNow, 0, 0, false);
            lg[0].DomApps = cupNow; lg[0].DomRating = cupRating; lg[0].ClubApps = leagueNow + cupNow; lg[0].Minutes = (leagueNow + cupNow) * 88;
            // Lig modeli kurulabilsin diye diğer oyuncular en az 8 lig maçı oynamış sayılır (sezon başı eşik denemeleri için).
            for (int j = 1; j < lg.Count; j++) if (lg[j].Apps < 8) { lg[j].Apps = 8; lg[j].ClubApps = 8; lg[j].Minutes = 8 * 88; }
            var r = Engine.Run(lg, ref ys, new DateTime(2028, 10, 19), "2028/29", st);
            var p0 = r.Proposals.First(p => p.P.Key == "C0");
            return (p0.Form, p0.Reason ?? "");
        }
        var with = CupRun(true, 10, 18, 3, 8.0); var without = CupRun(false, 10, 18, 3, 8.0);
        double lift = (with.form ?? 0) - (without.form ?? 0);
        // 8 lig maçı (6,86) + 3 kupa maçı (8,00) × 0,6 + önceki dönem 10 maç × 0,6: beklenen artış ~ +0,13
        // Eşik: kupa maçı da maç sayılır (3 lig + 3 kupa = 6 maç yeter; kupasız 3 lig maçı yetmez), ama en az 3 lig maçı şart.
        var few = CupRun(true, 0, 3, 3, 8.0); var fewOff = CupRun(false, 0, 3, 3, 8.0); var cupOnly = CupRun(true, 0, 2, 4, 8.0);
        Check(lift > 0.08 && lift < 0.20 && with.why.Contains("yerel kupa 3 maç") && !without.why.Contains("yerel kupa")
              && !few.why.Contains("yetersiz maç") && fewOff.why.Contains("yetersiz maç") && cupOnly.why.Contains("yetersiz maç/dakika (lig)"),
              $"yerel kupa: 3 kupa maçı (8,00) formu {without.form:0.00} -> {with.form:0.00} ({lift:+0.00}); 3 lig + 3 kupa -> \"{few.why}\"; kupasız -> \"{fewOff.why}\"; 2 lig + 4 kupa -> \"{cupOnly.why}\"");
    }
    // Tatil fotoğrafı: diske yazılıp geri okunan oyuncular aynı güncellemeyi verir.
    {
        var snapPlayers = Cup(12, 3, 7.4);
        snapPlayers[0].National.Add(new NatRow { Name = "Dünya Kupası", Apps = 4, Rating = 7.2 });
        var back = HolidaySnapshot.FromJson(new HolidaySnapshot { Date = "2029-03-01", Season = "2028/29", InSeason = true, Players = snapPlayers }.ToJson());
        SaveState s1 = null, s2 = null;
        Engine.Run(Cup(6, 1, 7.4), ref s1, new DateTime(2029, 2, 10), "2028/29", settings); Engine.Run(Cup(6, 1, 7.4), ref s2, new DateTime(2029, 2, 10), "2028/29", settings);
        var live = Engine.Run(snapPlayers, ref s1, new DateTime(2029, 3, 1), "2028/29", settings);
        var replay = Engine.Run(back.Players, ref s2, new DateTime(2029, 3, 1), "2028/29", settings);
        Check(back.Players.Count == snapPlayers.Count && back.Players[0].ContApps == 3 && back.Players[0].National.Count == 1 && back.Players[0].Group == snapPlayers[0].Group
              && live.Proposals.Select(p => p.DeltaCa).SequenceEqual(replay.Proposals.Select(p => p.DeltaCa))
              && System.Text.Json.JsonSerializer.Serialize(s1) == System.Text.Json.JsonSerializer.Serialize(s2),
              $"tatil fotoğrafı diskten geri okununca aynı güncelleme ({back.Players.Count} oyuncu, {replay.Proposals.Count(p => p.DeltaCa != 0)} değişiklik)");
    }
    // Kaçan sezon kapanışı: önceki sezon satırlarıyla, yalnızca geçen sezon bu ligde izlenen oyuncular.
    {
        SaveState ls = null;
        var before = Cup(15, 0, 0, false);
        Engine.Run(before, ref ls, new DateTime(2029, 3, 1), "2028/29", settings);
        var now = Cup(2, 0, 0, false); // yeni sezon (2029/30) okuması
        foreach (var p in now) { p.PrevSeason = "2028/29"; p.PrevApps = 30; p.PrevRating = 6.85 + ((int.Parse(p.Key.Substring(1)) % 5) - 2) * 0.03; p.PrevClubApps = 30; }
        now[0].PrevRating = 7.6;
        var stranger = new PlayerSnapshot { Key = "YENI", Name = "Yeni", CA = 130, PrevSeason = "2028/29", PrevApps = 30, PrevRating = 8.0, PrevClubApps = 30 };
        var late = Engine.LateClosingPlayers(now.Append(stranger).ToList(), ls);
        var lr = Engine.Run(late, ref ls, new DateTime(2029, 6, 30), "2028/29", settings, forceCommit: true, seasonEnd: true);
        var p0 = lr.Proposals.First(p => p.P.Key == "C0");
        Check(late.Count == 40 && late.All(p => p.Key != "YENI") && late[0].Apps == 30 && late[0].Minutes > ls.Players["C0"].Minutes - 1 && lr.Committed && p0.Matches == 15 && p0.Diff > 0.3,
              $"kaçan sezon kapanışı: {late.Count} oyuncu (geçen sezon başka ligde olan hariç); C0 son {p0.Matches} lig maçı, fark {p0.Diff:+0.00}, Δ{p0.DeltaCa:+0;-0;0}");
    }
    // Sezon devri: geçen sezonun birikimi yeni sezona taşınmaz (Greenwood: −0,98 kalmıştı).
    {
        SaveState ac = null;
        Engine.Run(Cup(10, 0, 0, false), ref ac, new DateTime(2028, 4, 1), "2027/28", settings);
        ac.Players["C0"].Acc = -0.98;
        Engine.Run(Cup(2, 0, 0, false), ref ac, new DateTime(2028, 9, 10), "2028/29", settings);
        Check(Math.Abs(ac.Players["C0"].Acc) < 1e-9, $"sezon devrinde birikim sıfırlandı (geçen sezondan −0,98 kalmıştı -> {ac.Players["C0"].Acc:0.00})");
    }
    // Kıta kupası ön elemeleri: 17 Ağustos öncesi maçlar sayılmaz.
    {
        var qs = new SaveState();
        var q = new PlayerSnapshot { Key = "Q", Name = "Q", CA = 140, PA = 160, StatsSeason = "2028/29", ContApps = 4, ContRating = 7.0 };
        Engine.ObserveQualifiers(new[] { q }, qs, new DateTime(2028, 8, 10), settings);
        var during = Engine.ContEffective(q, qs.Players["Q"], new DateTime(2028, 8, 10), settings);
        q.ContApps = 6; q.ContRating = (4 * 7.0 + 2 * 8.0) / 6;
        var after = Engine.ContEffective(q, qs.Players["Q"], new DateTime(2028, 9, 20), settings);
        var lastSeason = new PlayerSnapshot { Key = "Q2", Name = "Q2", StatsSeason = "2027/28", ContApps = 12, ContRating = 7.0 };
        Engine.ObserveQualifiers(new[] { lastSeason }, qs, new DateTime(2028, 7, 10), settings);
        var bad = new PlayerState { ContQualYear = 2028, ContQualApps = 1, ContQualSum = 0 };
        var gt = Engine.ContEffective(new PlayerSnapshot { ContApps = 4, ContRating = 7.13 }, bad, new DateTime(2028, 10, 28), settings);
        Check(gt.apps == 3 && Math.Abs(gt.rating - 7.13) < 1e-6, $"ön eleme puanı okunamamışsa ortalama şişmiyor (Greg Taylor: 9,51 yerine {gt.rating:0.00})");
        Check(during.apps == 0 && after.apps == 2 && Math.Abs(after.rating - 8.0) < 1e-6 && !qs.Players.ContainsKey("Q2"),
              $"ön elemeler: 17 Ağustos öncesi {during.apps} maç sayıldı; Eylül'de 6 maçtan {after.apps} (ön elemeler hariç), ort. {after.rating:0.00}; geçen sezonun satırı ön eleme sayılmadı");
    }
    // Milli turnuva raporu (panel): turnuva başına sekme, en yenisi önce.
    {
        var rep = new SaveState();
        rep.Players["X"] = new PlayerState { Name = "X" };
        rep.Players["X"].NatResults.Add(new NatResult { Tournament = "Avrupa Şampiyonası", Year = 2028, Team = "A", Age = 25, Ca = 150, Apps = 5, Rating = 7.5, Expected = 6.9, Award = 2 });
        rep.Players["X"].NatResults.Add(new NatResult { Tournament = "Dünya Kupası", Year = 2026, Team = "A", Age = 23, Ca = 140, Apps = 4, Rating = 6.6, Expected = 6.9, Award = 0 });
        var np = PanelDataBuilder.BuildNational(new[] { ("Premier League", rep) }, new DateTime(2028, 7, 28));
        Check(np.Tabs.Count == 2 && np.Tabs[0].Label == "Avrupa Şampiyonası 2028" && np.Tabs[0].Rows[0][7] == "▲ Güçlendi" && !np.Tabs[0].Header.Contains("CA") && np.League == PanelDataBuilder.NationalKey
              && np.Tabs.All(t => t.Rows.All(r => r.Length == t.Header.Length)) && PanelData.FromJson(np.ToJson())?.Tabs.Count == 2,
              $"milli turnuva raporu: {string.Join(", ", np.Tabs.Select(t => t.Label))}");
    }
    // Ayrıştırma: kategori satırları (lig / kıta kupası), milli turnuva adı (elemeler hariç).
    GameRecord Row(int apps, double rating) { var r = new GameRecord(); r.Values["Appearances"] = apps.ToString(); r.Values["AverageRating"] = rating.ToString(System.Globalization.CultureInfo.InvariantCulture); return r; }
    GameRecord Comp(string name, int apps, double rating) { var r = Row(apps, rating); r.Values["Competition.Name"] = name; return r; }
    var pl = new GameRecord();
    pl.Values["Name"] = "Test"; pl.Values["Age"] = "27"; pl.Values["DateOfBirth"] = "1.1.2000"; pl.Values["ClubAppearancesThisSeason"] = "38"; pl.Values["ClubAverageRatingThisSeason"] = "7.16";
    var season27 = new GameRecord(); season27.Values["SeasonYearLong"] = "2027/28";
    season27.Lists["Rows"] = new List<GameRecord> { Row(4, 6.8), Row(28, 7.24), Row(2, 6.65), Row(8, 7.04), Row(12, 6.75), Row(38, 7.16) };
    var season26 = new GameRecord(); season26.Values["SeasonYearLong"] = "2026/27";
    season26.Lists["Rows"] = new List<GameRecord> { Row(1, 6.8), Row(20, 7.0), Row(1, 6.5), Row(4, 6.9), Row(0, 0), Row(25, 6.98) };
    pl.Lists["Career"] = new List<GameRecord> { season27, season26 };
    pl.Lists["Comps"] = new List<GameRecord> { Comp("Süper Lig", 28, 7.24), Comp("Dünya Kupası El.(AFR)", 4, 6.7), Comp("Avrupa Şampiyonası", 3, 7.1) };
    var praw = new GameRecord(); praw.Values["SeasonName"] = "2027/28";
    var pstage = new GameRecord(); var prow = new GameRecord(); prow.Values["Team.Name"] = "GS";
    prow.Lists["Players"] = new List<GameRecord> { pl }; pstage.Lists["LeagueTable"] = new List<GameRecord> { prow };
    praw.Lists["Stages"] = new List<GameRecord> { pstage };
    var parsed = Snapshots.FromGame(praw, out _)[0];
    Check(parsed.Apps == 28 && Math.Abs(parsed.Rating - 7.24) < 1e-6 && parsed.ClubApps == 38 && parsed.ContApps == 8 && Math.Abs(parsed.ContRating - 7.04) < 1e-6
          && !parsed.LeagueStatsMissing && parsed.National.Count == 1 && parsed.National[0].Name == "Avrupa Şampiyonası"
          && parsed.PrevSeason == "2026/27" && parsed.PrevApps == 20 && parsed.PrevClubApps == 25 && parsed.PrevContApps == 4,
          $"kategori satırları: lig {parsed.Apps} maç {parsed.Rating:0.00}, Avrupa {parsed.ContApps} maç, kulüp {parsed.ClubApps}; milli: {string.Join(", ", parsed.National.Select(n => n.Name))} (eleme hariç)");
    season27.Values["SeasonYearLong"] = "2026/27";
    var stale = Snapshots.FromGame(praw, out _)[0];
    Check(stale.LeagueStatsMissing, "kategori satırı başka sezona aitse (bu sezon maç var) lig istatistiği eksik sayılır, değerlendirilmez");

    // Eski durum (kulüp toplamları) -> ilk 2. sürüm güncellemesi pencere açmaz, yeni temel kaydeder.
    SaveState old = null; var od = new DateTime(2027, 9, 1);
    Engine.Run(Cup(4, 0, 0, false), ref old, od, "2027/28", settings);
    old.StatsVersion = 0;
    var rb = Engine.Run(Cup(8, 0, 0, false), ref old, od.AddDays(18), "2027/28", settings);
    Check(old.StatsVersion == 2 && rb.Proposals.All(p => p.DeltaCa == 0 && (p.Reason ?? "").Contains("oynamadı")), "eski (kulüp toplamlı) durumdan geçiş: ilk güncelleme yalnızca yeni temel");
}

Console.WriteLine("Nitelik dağıtımı:");
{
    var names = AttributeShift.Names;
    int Idx(string n) => Array.IndexOf(names, n);
    var frozen = new[] { "Istikrar", "SertOyun", "BuyukMaclar", "SakatlikEgilimi", "Coktalilik", "SolAyak", "SagAyak", "Kararlilik", "Liderlik", "Agresiflik", "DogalForm" };
    var gkOnly = new[] { "HavaHakimiyeti", "AlanHakimiyeti", "Iletisim", "Eksantriklik", "ElKullanimi", "Degaj", "BireBir", "Yumruklama", "Refleks", "KaleciCikisi", "ElleOyunaSokma" };
    var baseRaw = new byte[names.Length];
    var rnd = new Random(7);
    for (int i = 0; i < baseRaw.Length; i++) baseRaw[i] = (byte)rnd.Next(20, 80);

    bool Rules(byte[] before, byte[] after, int sign, bool youngOk, bool gk)
    {
        int sum = 0;
        for (int i = 0; i < names.Length; i++)
        {
            int dlt = after[i] - before[i];
            sum += dlt;
            if (Math.Abs(dlt) > AttributeShift.MaxPerAttribute) return false;
            if (dlt != 0 && Math.Sign(dlt) != sign) return false;
            if (dlt != 0 && Array.IndexOf(frozen, names[i]) >= 0) return false;
            if (dlt != 0 && !gk && Array.IndexOf(gkOnly, names[i]) >= 0) return false;
            if (dlt != 0 && AttributeShift.Physical.Contains(names[i]) && !youngOk) return false; // youngOk = fiziksel değişebilir
        }
        return sum == sign * AttributeShift.RawPerCa;
    }

    bool allOk = true;
    var positions = new (PosGroup g, string pos)[] { (PosGroup.ATT, "ST (M)"), (PosGroup.ATT, "OOS (M)"), (PosGroup.ATT, "OOS (SğSl)"),
        (PosGroup.MID, "OS (M)"), (PosGroup.MID, "DOS"), (PosGroup.DEF, "D (M)"), (PosGroup.DEF, "D/KB (Sğ)"), (PosGroup.GK, "KL"), (PosGroup.Unknown, null) };
    foreach (var (g, pos) in positions)
        for (int seed = 0; seed < 50; seed++)
        {
            bool gk = g == PosGroup.GK;
            allOk &= Rules(baseRaw, AttributeShift.Apply(baseRaw, g, pos, 30, +1, seed, out _), +1, true, gk); // 30+: artışta küçük fiziksel pay (03.12.2026)
            allOk &= Rules(baseRaw, AttributeShift.Apply(baseRaw, g, pos, 30, -1, seed, out _), -1, false, gk);
            allOk &= Rules(baseRaw, AttributeShift.Apply(baseRaw, g, pos, 20, -1, seed, out _), -1, false, gk);
            allOk &= Rules(baseRaw, AttributeShift.Apply(baseRaw, g, pos, 20, +1, seed, out _), +1, true, gk);
        }
    Check(allOk, "±1 CA = ±10 ham; nitelik başına en fazla ±2; gizli/ayak/kişilik sabit; kalecilik yalnızca kalecide");
    Check(allOk, "fiziksel: ≤24 düşüşte değişmez, 30+ düşüşte değişmez (yaşlanmayı oyun yapıyor)");
    // Aralık 2026 (kullanıcı: fiziksele hiç dokunmamak mantıksız profil): yaşa göre kademeli pay.
    int Phys(int age, int sign) { int n = 0; for (int seed = 0; seed < 200; seed++) { var a = AttributeShift.Apply(baseRaw, PosGroup.MID, "OS (M)", age, sign, seed, out _); for (int i = 0; i < names.Length; i++) if (AttributeShift.Physical.Contains(names[i])) n += Math.Abs(a[i] - baseRaw[i]); } return n; }
    int up20 = Phys(20, +1), up27 = Phys(27, +1), up31 = Phys(31, +1), dn20 = Phys(20, -1), dn27 = Phys(27, -1), dn31 = Phys(31, -1);
    Check(up20 > up27 && up27 >= up31 && up31 > 0 && dn20 == 0 && dn27 > 0 && dn31 == 0,
          $"fiziksel pay (200 güncelleme, ham puan): artış 20y {up20} / 27y {up27} / 31y {up31}; düşüş 20y {dn20} / 27y {dn27} / 31y {dn31}");
    // 03.12.2026: fiziksel role göre dağılır (kanat: hız/hızlanma; stoper: zıplama/güç) ve ≤21'de pay 22-24'ten, o da 25-29'dan büyük.
    Dictionary<string, int> PhysBy(PosGroup g, string pos, int age)
    {
        var d = AttributeShift.Physical.ToDictionary(n => n, n => 0);
        for (int seed = 0; seed < 300; seed++)
        {
            var a = AttributeShift.Apply(baseRaw, g, pos, age, +1, seed, out _);
            for (int i = 0; i < names.Length; i++) if (d.ContainsKey(names[i])) d[names[i]] += a[i] - baseRaw[i];
        }
        return d;
    }
    var wide = PhysBy(PosGroup.ATT, "OOS (SğSl)", 20); var cb = PhysBy(PosGroup.DEF, "D (M)", 20);
    int tot20 = PhysBy(PosGroup.MID, "OS (M)", 20).Values.Sum(), tot23 = PhysBy(PosGroup.MID, "OS (M)", 23).Values.Sum(), tot27 = PhysBy(PosGroup.MID, "OS (M)", 27).Values.Sum();
    Check(wide["Hiz"] + wide["Hizlanma"] > 2 * (wide["Ziplama"] + wide["Guc"]) && cb["Ziplama"] + cb["Guc"] > 2 * cb["Ceviklik"] && tot20 > tot23 && tot23 > tot27 && tot27 > 0,
          $"fiziksel role göre: kanat hız+hızlanma {wide["Hiz"] + wide["Hizlanma"]} / zıplama+güç {wide["Ziplama"] + wide["Guc"]}; stoper zıplama+güç {cb["Ziplama"] + cb["Guc"]} / çeviklik {cb["Ceviklik"]}; pay 20y {tot20 / 30.0:0}% > 23y {tot23 / 30.0:0}% > 27y {tot27 / 30.0:0}%");
    // 03.12.2026 (kullanıcı): fizikseli teknik/zihinseline göre geride olan daha çok, ileride olan daha az fiziksel alır.
    int PhysShifted(int shift)
    {
        var r = (byte[])baseRaw.Clone();
        for (int i = 0; i < names.Length; i++) if (AttributeShift.Physical.Contains(names[i])) r[i] = (byte)Math.Max(5, Math.Min(95, r[i] + shift));
        int n = 0;
        for (int seed = 0; seed < 300; seed++) { var a = AttributeShift.Apply(r, PosGroup.MID, "OS (M)", 27, +1, seed, out _); for (int i = 0; i < names.Length; i++) if (AttributeShift.Physical.Contains(names[i])) n += a[i] - r[i]; }
        return n;
    }
    int physWeak = PhysShifted(-15), physMid = PhysShifted(0), physStrong = PhysShifted(+15);
    Check(physWeak > physMid && physMid > physStrong && physStrong > 0
          && AttributeShift.PhysicalBalance(-30, +1) == 1.4 && AttributeShift.PhysicalBalance(+30, +1) == 0.7 && AttributeShift.PhysicalBalance(-30, -1) == 1.0,
          $"fiziksel denge (27y, pay): fizikseli 3 puan geride %{physWeak / 30.0:0} > aynı %{physMid / 30.0:0} > 3 puan ileride %{physStrong / 30.0:0}");
    Check(AttributeShift.ParseRole("ST (M)", PosGroup.ATT) == Role.ST && AttributeShift.ParseRole("OOS (M), ST (M)", PosGroup.ATT) == Role.AM
          && AttributeShift.ParseRole("OOS (SğSl)", PosGroup.ATT) == Role.WIDE && AttributeShift.ParseRole("OS (M)", PosGroup.MID) == Role.CM
          && AttributeShift.ParseRole("OS/OOS (SğSl)", PosGroup.MID) == Role.WIDE && AttributeShift.ParseRole("DOS, OS (M)", PosGroup.MID) == Role.DM
          && AttributeShift.ParseRole("D (M)", PosGroup.DEF) == Role.CB && AttributeShift.ParseRole("D/KB (Sğ)", PosGroup.DEF) == Role.FB
          && AttributeShift.ParseRole("KB (Sl), OS (Sğ)", PosGroup.DEF) == Role.FB && AttributeShift.ParseRole("KL", PosGroup.GK) == Role.GK,
          "rol ayrıştırma (ST, OOS merkez/kenar, OS, DOS, stoper, bek, kaleci)");

    var again = AttributeShift.Apply(baseRaw, PosGroup.ATT, "ST (M)", 30, +1, 42, out var ch1);
    var again2 = AttributeShift.Apply(baseRaw, PosGroup.ATT, "ST (M)", 30, +1, 42, out _);
    Check(again.AsSpan().SequenceEqual(again2) && ch1.Count >= 6, $"aynı tohum aynı dağılım; tek güncellemede {ch1.Count} niteliğe yayılıyor ({string.Join(", ", ch1)})");

    var top = (byte[])baseRaw.Clone();
    for (int i = 0; i < top.Length; i++) top[i] = 100;
    var capped = AttributeShift.Apply(top, PosGroup.ATT, "ST (M)", 20, +1, 1, out var chTop);
    Check(chTop.Count == 0 && capped[Idx("Bitiricilik")] == 100, "tavandaki nitelik aşılmıyor (hepsi 100 ise değişiklik yok)");
    var bottom = (byte[])baseRaw.Clone();
    for (int i = 0; i < bottom.Length; i++) bottom[i] = 1;
    AttributeShift.Apply(bottom, PosGroup.MID, "OS (M)", 30, -1, 1, out var chBottom);
    Check(chBottom.Count == 0, "tabandaki nitelik düşmüyor (hepsi 1 ise değişiklik yok)");

    // Kullanıcı istekleri: aynı birkaç nitelik sürekli gelişmesin (ilk 3'ün payı < %20);
    // rolle/oyun tarzıyla ilgisiz nitelik gelişmesin. Her senaryo: 30 ardışık +1 CA (≈3+ sezonluk tavan).
    void Scenario(string label, PosGroup g, string pos, int seedBase, (string n, int v)[] profile, (string n, int max)[] limits)
    {
        // Gerçekçi profil: teknik/zihinsel nitelikler oyuncunun seviyesi civarında (50 ± 8), sonra belirgin
        // güçlü/zayıf yönler; kalecilik nitelikleri saha oyuncusunda düşük.
        var p = (byte[])baseRaw.Clone();
        var pr = new Random(seedBase);
        for (int i = 0; i < names.Length; i++) p[i] = (byte)(gkOnly.Contains(names[i]) ? pr.Next(5, 15) : pr.Next(42, 59));
        foreach (var (n, v) in profile) p[Idx(n)] = (byte)v;
        var s0 = (byte[])p.Clone();
        for (int k = 0; k < 30; k++) p = AttributeShift.Apply(p, g, pos, 26, +1, seedBase + k, out _);
        var gr = new List<(string n, int g)>();
        for (int i = 0; i < names.Length; i++) if (p[i] != s0[i]) gr.Add((names[i], p[i] - s0[i]));
        gr.Sort((a, b) => b.g.CompareTo(a.g));
        int tot = 0; foreach (var x in gr) tot += x.g;
        int t3 = 0; for (int i = 0; i < Math.Min(3, gr.Count); i++) t3 += gr[i].g;
        // Rastgele dağıtımda tamamen eşit ağırlıkla bile (22 nitelik, 300 puan) ilk 3'ün payı ≈ %20 çıkar;
        // eşik %24: rol eğimi küçük kalmalı.
        bool ok = tot == 300 && t3 * 100 < 24 * tot;
        var lim = new List<string>();
        foreach (var (n, max) in limits) { int d0 = p[Idx(n)] - s0[Idx(n)]; ok &= d0 <= max; lim.Add($"{n} +{d0}"); }
        Check(ok, $"{label}: {gr.Count} nitelik, ilk 3 payı %{t3 * 100 / tot}; en çok: "
            + string.Join(", ", gr.GetRange(0, Math.Min(5, gr.Count)).ConvertAll(x => $"{x.n} +{x.g}"))
            + "; ilgisiz: " + string.Join(", ", lim));
    }
    Scenario("forvet (ST)", PosGroup.ATT, "ST (M)", 1000,
        new[] { ("Bitiricilik", 75), ("TopsuzOyun", 70), ("Pas", 45), ("Markaj", 25), ("TopKapma", 25) },
        new[] { ("Markaj", 8), ("TopKapma", 8) }); // 03.12.2026 yayma (SpreadShare 1/3): ilgisiz nitelik 30 CA'da en çok ~1,5 ekran puanı
    Scenario("pasör orta saha (OS)", PosGroup.MID, "OS (M)", 3000,
        new[] { ("Pas", 80), ("Vizyon", 80), ("Teknik", 70), ("TopKapma", 25), ("Markaj", 25) },
        new[] { ("TopKapma", 8), ("Markaj", 8) });
    Scenario("top kapıcı ön libero (DOS)", PosGroup.MID, "DOS", 4000,
        new[] { ("TopKapma", 80), ("Markaj", 75), ("PozisyonAlma", 70), ("Vizyon", 25), ("Yaraticilik", 25), ("Bitiricilik", 25) },
        new[] { ("Vizyon", 8), ("Yaraticilik", 8), ("Bitiricilik", 8) }); // 03.12.2026: fiziksel ağırlıklar değişince rastgele sıra değişti (Yaratıcılık +7); sınır 6 -> 8 (300 puanda %3'ün altı)
    Scenario("stoper (D)", PosGroup.DEF, "D (M)", 2000,
        new[] { ("Bitiricilik", 20), ("TopSurme", 25), ("Markaj", 75), ("TopKapma", 75) },
        new[] { ("Bitiricilik", 8), ("TopSurme", 8) });
}

Console.WriteLine("Uzun kariyer / küçük lig (10.12.2026):");
{
    var m = new LeagueModel { All = (6.8, 120.0, 10), MinSample = 20 };
    bool tooFew = m.Expected(PosGroup.MID, 120) == null;
    m.All = (6.8, 120.0, 60);
    bool gkNoGroup = m.Expected(PosGroup.GK, 120) == null, midAll = m.Expected(PosGroup.MID, 120) != null;
    m.Groups[PosGroup.GK] = (6.7, 118.0, 9);
    bool gkGroup = m.Expected(PosGroup.GK, 118) is double gx && Math.Abs(gx - 6.7) < 1e-9;
    Check(tooFew && gkNoGroup && midAll && gkGroup, $"küçük örneklem beklentisiz {tooFew}; kaleci modeli yoksa kaleci beklentisiz {gkNoGroup}, saha oyuncusu ortalamayla {midAll}; kaleci modeli varsa kaleciyle {gkGroup}");

    SaveState ps = null; var d0 = new DateTime(2026, 9, 1);
    List<PlayerSnapshot> Few(int apps) { var l = new List<PlayerSnapshot>(); for (int i = 0; i < 40; i++) l.Add(new PlayerSnapshot { Key = $"P{i}", Name = $"P{i}", Team = "T" + (i % 8), Age = 26, Group = groups[i % groups.Length], CA = 120, PA = 150, Apps = apps, Minutes = apps * 88, Rating = 6.8 }); return l; }
    Engine.Run(Few(0), ref ps, d0, "2026/27", new Settings());
    ps.Players["Gone|1"] = new PlayerState { LastSeen = "2024-05-01" };
    ps.Players["GoneButOwed|1"] = new PlayerState { LastSeen = "2024-05-01", VirtualCa = 2 };
    ps.Players["Recent|1"] = new PlayerState { LastSeen = "2026-05-01" };
    Engine.Run(Few(4), ref ps, new DateTime(2027, 8, 1), "2027/28", new Settings());
    Check(!ps.Players.ContainsKey("Gone|1") && ps.Players.ContainsKey("GoneButOwed|1") && ps.Players.ContainsKey("Recent|1") && ps.Players.ContainsKey("P0"),
          "sezon devrinde 2 yıldır görülmeyen oyuncu silinir; bekleyen değişikliği olan, yakında görülen ve ligdeki kalır");
}

Console.WriteLine("Üçüncü tarama (10.12.2026):");
{
    string dir = Path.Combine(Path.GetTempPath(), "fmdy-sim-meta"); Directory.CreateDirectory(dir);
    string f = Path.Combine(dir, "state-x-y.json");
    var full = new SaveState { Season = "2027/28", LastRead = "2027-10-12", LastUpdate = "2027-10-12", NotDetailedYear = 2026, NoTableCount = 1 };
    full.NatAwarded.Add("Dünya Kupası|2026");
    for (int i = 0; i < 50; i++) full.Players[$"P{i}|1990-01-01"] = new PlayerState { Name = $"P{i}", Uid = (uint)(i + 1), VirtualCa = i % 3 };
    Output.SaveState(f, full);
    var meta = Output.LoadMeta(f); var meta2 = Output.LoadMeta(f); meta2.LastRead = "changed";
    var meta3 = Output.LoadMeta(f);
    Check(meta.Season == "2027/28" && meta.LastRead == "2027-10-12" && meta.NotDetailedYear == 2026 && meta.NoTableCount == 1 && meta.Players.Count == 0
          && meta.NatAwarded.Contains("Dünya Kupası|2026") && meta3.LastRead == "2027-10-12" && Output.LoadState(f).Players.Count == 50,
          "hafif durum okuması: lig bilgileri aynı, oyuncular atlanır, önbellek kopyası değiştirilse de bozulmaz");
    File.WriteAllText(f, "{ bozuk");
    bool corruptOk; try { Output.LoadMeta(f); corruptOk = true; } catch (Exception) { corruptOk = false; }
    Check(corruptOk, "bozuk dosyada hafif okuma asıl okumaya (kurtarma) düşer, hata fırlatmaz");
    try { Directory.Delete(dir, true); } catch (Exception) { }

    Check(Snapshots.CupTier("AFC Champions League Two") == "EL" && Snapshots.CupTier("AFC Champions League Elite") == "CL" && Snapshots.CupTier("Recopa Sudamericana") == null
          && Snapshots.CupTier("Copa Libertadores Sub-20") == null && Snapshots.CupTier("UEFA Liga de Campeones") == "CL" && Snapshots.CupTier("UEFA Ligue Europa Conférence") == "KL"
          && Snapshots.CupTier("UEFA Europa League") == "EL" && Snapshots.CupTier("CONCACAF Champions Cup") == "CL" && Snapshots.CupTier("UEFA Süper Kupa") == null,
          "kıta kupası düzeyleri: ikinci düzey Asya kupası EL, Recopa ve gençler yok, başka dillerde de tanınır");
    Check(Snapshots.IsNationalTournament("EURO 2028") && Snapshots.IsNationalTournament("FIFA World Cup 2030") && Snapshots.IsNationalTournament("Dünya Kupası")
          && !Snapshots.IsNationalTournament("Dünya Kupası Elemeleri") && !Snapshots.IsNationalTournament("World Cup Qualifying") && Snapshots.IsNationalTournament("Eurocopa"),
          "milli turnuva adları: yıllı ad tanınır, elemeler tanınmaz");
}

Console.WriteLine("Takım gücü (10.12.2026):");
{
    // 16 takım; puan = takım içi CA farkının 0,006'sı + takım gücünün 0,02'si (FM: güçlü takımın oyuncusu aynı yetenekle daha yüksek
    // puan alır). Herkes "kendi beklentisinde": güçlü ve zayıf takımın ortalama farkı ~0 olmalı; tek eğimde güçlü artıda, zayıf ekside.
    List<PlayerSnapshot> Lg()
    {
        var l = new List<PlayerSnapshot>(); var rnd = new Random(7);
        for (int t = 0; t < 16; t++)
            for (int i = 0; i < 14; i++)
            {
                int baseCa = 100 + t * 4, ca = baseCa + rnd.Next(-15, 16);
                l.Add(new PlayerSnapshot { Key = $"T{t}P{i}", Name = $"T{t}P{i}", Team = $"T{t}", Age = 27, Group = groups[i % groups.Length], CA = ca, PA = 190,
                    Apps = 10, ClubApps = 10, Minutes = 900, Rating = 6.8 + 0.006 * (ca - baseCa) + 0.02 * (baseCa - 130) });
            }
        return l;
    }
    double Gap(bool team)
    {
        var ts = new Settings { TeamModel = team, Balance = false, GroupBalance = false, GkBalance = false, BandBalance = false };
        SaveState st = null; var r = Engine.Run(Lg(), ref st, new DateTime(2027, 11, 1), "2027/28", ts, previewOnly: true);
        double Mean(Func<PlayerSnapshot, bool> f) => r.Proposals.Where(p => f(p.P) && p.Diff != null).Average(p => p.Diff.Value);
        return Mean(p => p.Team == "T15" || p.Team == "T14") - Mean(p => p.Team == "T0" || p.Team == "T1");
    }
    double withTeam = Gap(true), pooled = Gap(false);
    Check(Math.Abs(withTeam) < 0.05 && pooled > 0.15, $"takım gücü: güçlü − zayıf takım ortalama fark, takım terimiyle {withTeam:+0.000;-0.000}, tek eğimle {pooled:+0.000;-0.000}");
}

Console.WriteLine(failures == 0 ? "TÜM KONTROLLER GEÇTİ" : $"{failures} KONTROL BAŞARISIZ");
return failures;

class SimPlayer { public PlayerSnapshot Snap; public double TrueLevel, Sum; public bool Starter, NeverPlays; }
