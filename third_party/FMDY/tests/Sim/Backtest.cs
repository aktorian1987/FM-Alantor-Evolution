using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using DynamicAbility;

/// <summary>
/// Gerçek oyun verisiyle geriye dönük test: eklentinin her güncellemede yazdığı oneriler-*.csv (decisions-*.csv) dosyalarından oyuncuları
/// yeniden kurar, güncel formülden geçirir ve eski formülün gerçekte verdiğiyle (CSV'deki ΔCA) karşılaştırır.
/// Kullanım: dotnet run --project tests/Sim -- backtest "BepInEx/DynamicAbility" "Super_Lig_test"
/// </summary>
internal static class Backtest
{
    private sealed class Row
    {
        public string Name, Team, Position, Reason, GameDev;
        public int Age, Apps, Minutes, Ca, Pa, OldDelta;
        public double Rating;
        public PosGroup Group;
    }

    public static int Run(string folder, string save, string[] options = null)
    {
        var files = Directory.GetFiles(folder, $"{DataNames.Decisions}-{save}-*.csv")
            .Where(f => !f.Contains("-preview.")).OrderBy(f => f).ToList();
        if (files.Count == 0) { Console.WriteLine("CSV bulunamadı."); return 1; }

        // Canlı eklentiyle aynı: iki ayda bir güncelleme (LeagueCycle.NewSettings).
        var settings = new Settings { UpdateMonths = 2 };
        // Seçenekler: Settings'in herhangi bir sayısal alanı, ör. StepScale=1.5 ReconcileRampStep=0.015 Up30=0.5
        foreach (var opt in options ?? Array.Empty<string>())
        {
            var kv = opt.Split('=');
            if (kv.Length == 2 && kv[0] == "dump") { _dump = kv[1]; continue; }
            if (kv.Length != 2 ||!double.TryParse(kv[1], NumberStyles.Float, CultureInfo.InvariantCulture, out var v)) continue;
            var f = typeof(Settings).GetField(kv[0], System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.IgnoreCase);
            if (f == null) { Console.WriteLine($"Bilinmeyen ayar: {kv[0]}"); return 1; }
            if (f.FieldType == typeof(double)) f.SetValue(settings, v);
            else if (f.FieldType == typeof(int)) f.SetValue(settings, (int)v);
            else { Console.WriteLine($"Sayısal olmayan ayar: {kv[0]}"); return 1; }
            Console.WriteLine($"Ayar: {f.Name} = {f.GetValue(settings)}");
        }
        SaveState state = null;
        var newTotal = new Dictionary<string, int>();   // sezon içi, yeni formül
        var oldTotal = new Dictionary<string, int>();   // sezon içi, eski formül (gerçekte yazılan)
        var newCum = new Dictionary<string, int>();     // kariyer boyu (CA düzeltmesi için)
        var oldCum = new Dictionary<string, int>();
        var gameDev = new Dictionary<string, int>();    // sezon içi oyunun kendi gelişimi (CSV)
        var lastRow = new Dictionary<string, Row>();
        string currentSeason = null;

        foreach (var file in files)
        {
            var date = DateTime.ParseExact(Path.GetFileNameWithoutExtension(file).Substring(Path.GetFileNameWithoutExtension(file).Length - 10),
                                           "yyyy-MM-dd", CultureInfo.InvariantCulture);
            int y = date.Month >= 7 ? date.Year : date.Year - 1;
            string season = $"{y}/{(y + 1) % 100:00}";
            var summary = file.Replace(DataNames.Decisions + "-", DataNames.Summary + "-").Replace(".csv", ".txt");
            bool closing = File.Exists(summary) && File.ReadAllText(summary).Contains("Sezon sonu (kapanış)");

            if (currentSeason != null && season != currentSeason) Report(currentSeason, newTotal, oldTotal, gameDev, lastRow);
            if (season != currentSeason) { newTotal.Clear(); oldTotal.Clear(); gameDev.Clear(); currentSeason = season; }

            var rows = Read(file);
            var players = new List<PlayerSnapshot>();
            var seen = new HashSet<string>();
            foreach (var r in rows)
            {
                if (!seen.Add(r.Name)) continue;
                int ca = r.Ca - Get(oldCum, r.Name) + Get(newCum, r.Name);
                bool outside = r.Reason != null && r.Reason.Contains("lig dışında kiralık");
                players.Add(new PlayerSnapshot
                {
                    Key = r.Name, Name = r.Name, Team = r.Team, Age = r.Age, PositionRaw = r.Position, Group = r.Group,
                    CA = Math.Max(1, Math.Min(200, ca)), PA = Math.Max(ca, r.Pa), Apps = r.Apps, Minutes = r.Minutes, Rating = r.Rating,
                    OutsideLeague = outside, LoanTo = outside ? r.Team : null,
                });
                oldCum[r.Name] = Get(oldCum, r.Name) + r.OldDelta;
                oldTotal[r.Name] = Get(oldTotal, r.Name) + r.OldDelta;
                if (int.TryParse((r.GameDev ?? "").Replace("+", ""), out int gd)) gameDev[r.Name] = Get(gameDev, r.Name) + gd;
                lastRow[r.Name] = r;
            }

            var result = Engine.Run(players, ref state, date, season, settings, forceCommit: closing, seasonEnd: closing);
            foreach (var p in result.Proposals)
            {
                newCum[p.P.Key] = Get(newCum, p.P.Key) + p.DeltaCa;
                newTotal[p.P.Key] = Get(newTotal, p.P.Key) + p.DeltaCa;
                var st = state.Players[p.P.Key];
                st.LastWritten += st.VirtualCa; st.VirtualCa = 0; st.VirtualPa = 0;
            }
        }
        Report(currentSeason, newTotal, oldTotal, gameDev, lastRow);
        return 0;
    }

    private static string _dump;

    private static int Get(Dictionary<string, int> d, string k) => d.TryGetValue(k, out var v) ? v : 0;

    private static void Report(string season, Dictionary<string, int> nw, Dictionary<string, int> old,
                               Dictionary<string, int> game, Dictionary<string, Row> last)
    {
        Console.WriteLine($"=== {season} ===");
        // Döküm (dump=dosya): sezonun her oyuncusu için gerçekte yazılan ve yeni formülün toplamı, son satırdaki CA/PA.
        if (_dump != null)
        {
            var sb = new StringBuilder();
            if (!File.Exists(_dump)) sb.AppendLine("Season;Name;Team;Age;Ca;Pa;Apps;Rating;Old;New;Game");
            foreach (var kv in last.Where(kv => old.ContainsKey(kv.Key) || nw.ContainsKey(kv.Key)))
            {
                var r = kv.Value;
                sb.AppendLine(string.Join(";", season, r.Name, r.Team, r.Age, r.Ca, r.Pa, r.Apps, r.Rating.ToString(CultureInfo.InvariantCulture),
                                          Get(old, kv.Key), Get(nw, kv.Key), Get(game, kv.Key)));
            }
            File.AppendAllText(_dump, sb.ToString(), new UTF8Encoding(false));
        }
        foreach (var (label, d) in new[] { ("eski formül (gerçekte)", old), ("yeni formül", nw) })
        {
            var ch = d.Where(kv => kv.Value != 0).ToList();
            Console.WriteLine($"  {label,-24} değişen {ch.Count,3}  artan {ch.Count(kv => kv.Value > 0),3}  düşen {ch.Count(kv => kv.Value < 0),3}  "
                              + $"net {ch.Sum(kv => kv.Value),4}  dağılım: " + string.Join(" ", ch.GroupBy(kv => kv.Value).OrderBy(g => g.Key).Select(g => $"{g.Key:+0;-0}:{g.Count()}")));
        }
        {
            var ch = nw.Values.Where(v => v != 0).ToList();
            var top = nw.Where(kv => kv.Value > 0 && last.TryGetValue(kv.Key, out var lr) && lr.Ca >= 150).Sum(kv => kv.Value);
            Console.WriteLine($"  ÖZET oyuncu {last.Count} değişen {ch.Count} |ort| {(ch.Count > 0 ? ch.Average(v => Math.Abs(v)) : 0):0.00} "
                + $"3+ {ch.Count(v => v >= 3)} 6+ {ch.Count(v => v >= 6)} 10+ {ch.Count(v => v >= 10)} "
                + $"-3 {ch.Count(v => v <= -3)} -6 {ch.Count(v => v <= -6)} -10 {ch.Count(v => v <= -10)} "
                + $"artı {ch.Where(v => v > 0).Sum()} eksi {ch.Where(v => v < 0).Sum()} net {ch.Sum()} ca150+artı {top}");
        }
        Console.WriteLine("  yeni formül, en çok artan: " + string.Join(", ", nw.Where(kv => kv.Value > 0).OrderByDescending(kv => kv.Value).Take(8).Select(kv => $"{kv.Key} {kv.Value:+0}")));
        Console.WriteLine("  yeni formül, en çok düşen: " + string.Join(", ", nw.Where(kv => kv.Value < 0).OrderBy(kv => kv.Value).Take(8).Select(kv => $"{kv.Key} {kv.Value:+0;-0}")));
        foreach (var who in new[] { "Mohamed Salah", "Kelechi Iheanacho", "Teboho Mokoena", "Mason Greenwood", "Orkun Kökçü", "Victor Osimhen", "Arsenii Batahov", "Sékou Koïta", "Juan Santos" })
            if (old.ContainsKey(who) || nw.ContainsKey(who)) Console.WriteLine($"    {who}: eski {Get(old, who):+0;-0;0}, yeni {Get(nw, who):+0;-0;0}");

        Console.WriteLine("  Yaşa göre (sezon sonundaki yaş; puan/CA: sezonda 10+ maç oynayanlar):");
        Console.WriteLine("    yaş     oyuncu  10+maç  ort.puan  ort.CA  oyunun gelişimi  eski(bizim)  yeni(bizim)");
        foreach (var (lab, lo, hi) in new[] { ("≤19", 0, 19), ("20-21", 20, 21), ("22-23", 22, 23), ("24-25", 24, 25), ("26-27", 26, 27),
                                             ("28-29", 28, 29), ("30-31", 30, 31), ("32-33", 32, 33), ("34+", 34, 99) })
        {
            var names = last.Where(kv => kv.Value.Age >= lo && kv.Value.Age <= hi && (old.ContainsKey(kv.Key) || nw.ContainsKey(kv.Key))).Select(kv => kv.Key).ToList();
            var regulars = names.Where(n => last[n].Apps >= 10).ToList();
            double rating = regulars.Count > 0 ? regulars.Average(n => last[n].Rating) : 0;
            double ca = regulars.Count > 0 ? regulars.Average(n => (double)last[n].Ca) : 0;
            Console.WriteLine($"    {lab,-6} {names.Count,6} {regulars.Count,7}  {rating,8:0.00}  {ca,6:0.0}  {names.Sum(n => Get(game, n)),15:+0;-0;0}  "
                              + $"{names.Sum(n => Get(old, n)),11:+0;-0;0}  {names.Sum(n => Get(nw, n)),11:+0;-0;0}");
        }
    }

    private static List<Row> Read(string file)
    {
        var lines = File.ReadAllLines(file, Encoding.UTF8);
        var head = Split(lines[0]);
        int I(string name) => Array.IndexOf(head, name);
        int cName = I("Oyuncu"), cTeam = I("Takım"), cAge = I("Yaş"), cPos = I("Mevki"), cGroup = I("Grup"), cApps = I("Maç(sezon)"),
            cMin = I("Dakika(sezon)"), cRating = I("Puan(sezon)"), cCa = I("CA"), cPa = I("PA"), cDelta = I("ΔCA"), cReason = I("Açıklama"),
            cGame = I("Oyunun gelişimi");
        var rows = new List<Row>();
        foreach (var line in lines.Skip(1))
        {
            var c = Split(line);
            if (c.Length < head.Length || !int.TryParse(c[cCa], out int ca)) continue;
            rows.Add(new Row
            {
                Name = c[cName], Team = c[cTeam], Age = int.Parse(c[cAge]), Position = c[cPos],
                Group = Enum.TryParse<PosGroup>(c[cGroup], out var g) ? g : PosGroup.Unknown,
                Apps = int.Parse(c[cApps]), Minutes = int.Parse(c[cMin]),
                Rating = double.Parse(c[cRating].Replace(',', '.'), CultureInfo.InvariantCulture),
                Ca = ca, Pa = int.TryParse(c[cPa], out int pa) ? pa : ca,
                OldDelta = int.TryParse(c[cDelta].Replace("+", ""), out int dlt) ? dlt : 0,
                Reason = c[cReason], GameDev = cGame >= 0 ? c[cGame] : null,
            });
        }
        return rows;
    }

    private static string[] Split(string line)
    {
        var cells = new List<string>();
        var sb = new StringBuilder();
        bool quoted = false;
        for (int i = 0; i < line.Length; i++)
        {
            char ch = line[i];
            if (quoted)
            {
                if (ch == '"' && i + 1 < line.Length && line[i + 1] == '"') { sb.Append('"'); i++; }
                else if (ch == '"') quoted = false;
                else sb.Append(ch);
            }
            else if (ch == '"') quoted = true;
            else if (ch == ';') { cells.Add(sb.ToString()); sb.Clear(); }
            else sb.Append(ch);
        }
        cells.Add(sb.ToString());
        return cells.ToArray();
    }
}
