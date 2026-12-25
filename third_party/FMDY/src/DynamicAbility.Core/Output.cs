using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace DynamicAbility
{
    /// <summary>Durum dosyası (kayıt başına bir JSON) ve öneri raporları.</summary>
    internal static class Output
    {
        private static readonly JsonSerializerOptions Json = new() { WriteIndented = true };

        public static string SafeName(string text)
        {
            if (string.IsNullOrWhiteSpace(text)) return "kayit";
            var clean = new string(text.Select(c => char.IsLetterOrDigit(c) || c == '-' || c == '_' ? c : '_').ToArray());
            return clean.Length > 60 ? clean.Substring(0, 60) : clean;
        }

        /// <summary>
        /// Durum dosyası; yoksa null. Denetim (05.12.2026): her hata null dönüyordu, çağıran da boş durumu dosyanın üstüne
        /// yazıyordu (antivirüs/eşitleme kilidi ya da bozuk dosya = bütün geçmiş, sezon toplamı ve bekleyen farklar silinir).
        /// Artık kilitliyse birkaç kez denenir, olmazsa IOException fırlar (o lig bu döngüde atlanır, dosyaya dokunulmaz);
        /// bozuksa dosya yedek/'e kopyalanır ve gecmis/'teki en son sağlam kopya geri yüklenir (yoksa null: sıfırdan).
        /// </summary>
        public static SaveState LoadState(string path)
        {
            if (!File.Exists(path)) return null;
            string text = null;
            for (int attempt = 0; ; attempt++)
            {
                try { text = File.ReadAllText(path); break; }
                catch (IOException) when (attempt < 3) { System.Threading.Thread.Sleep(80); }
                catch (UnauthorizedAccessException) when (attempt < 3) { System.Threading.Thread.Sleep(80); }
            }
            try { return JsonSerializer.Deserialize<SaveState>(text); }
            catch (Exception e) when (e is JsonException || e is NotSupportedException || e is ArgumentException)
            {
                return RecoverState(path, e.Message);
            }
        }

        private static readonly Dictionary<string, (DateTime stamp, long size, SaveState meta)> MetaCache = new(StringComparer.OrdinalIgnoreCase);

        /// <summary>
        /// Durum dosyasının yalnızca lig bilgileri (oyuncular boş): son okuma/güncelleme, sezon, işaretler. 10.12.2026 denetim: bir
        /// kontrolde aynı 6–8 MB dosyalar ana iş parçacığında ~100 kez baştan okunuyordu, çoğu yalnızca bir tarih için. Oyuncu listesi
        /// ayrıştırılmadan atlanır; dosya değişmedikçe (yazma zamanı ve boyutu) sonuç önbellekten gelir. Her çağrıya yeni kopya
        /// döner (değiştirilse de önbellek bozulmaz). Okunamazsa ya da bozuksa LoadState'e düşer (kurtarma aynen çalışır).
        /// </summary>
        public static SaveState LoadMeta(string path)
        {
            if (!File.Exists(path)) return null;
            try
            {
                var fi = new FileInfo(path);
                (DateTime stamp, long size, SaveState meta) hit;
                lock (MetaCache)
                    if (MetaCache.TryGetValue(path, out hit) && hit.stamp == fi.LastWriteTimeUtc && hit.size == fi.Length) return Copy(hit.meta);
                byte[] bytes;
                using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                {
                    bytes = new byte[fs.Length];
                    int read = 0;
                    while (read < bytes.Length) { int n = fs.Read(bytes, read, bytes.Length - read); if (n <= 0) break; read += n; }
                    if (read != bytes.Length) return LoadState(path);
                }
                var reader = new Utf8JsonReader(bytes, new JsonReaderOptions { CommentHandling = JsonCommentHandling.Skip });
                long start = -1, end = -1;
                if (!reader.Read() || reader.TokenType != JsonTokenType.StartObject) return LoadState(path);
                while (reader.Read() && reader.TokenType == JsonTokenType.PropertyName)
                {
                    bool players = reader.ValueTextEquals("Players");
                    reader.Read();
                    if (players) start = reader.TokenStartIndex;
                    reader.Skip();
                    if (players) end = reader.BytesConsumed;
                }
                SaveState meta;
                if (start >= 0 && end > start)
                {
                    var trimmed = new byte[bytes.Length - (end - start) + 2];
                    Array.Copy(bytes, 0, trimmed, 0, start);
                    trimmed[start] = (byte)'{'; trimmed[start + 1] = (byte)'}';
                    Array.Copy(bytes, end, trimmed, start + 2, bytes.Length - end);
                    meta = JsonSerializer.Deserialize<SaveState>(trimmed);
                }
                else meta = JsonSerializer.Deserialize<SaveState>(bytes);
                if (meta == null) return LoadState(path);
                meta.Players = new Dictionary<string, PlayerState>();
                lock (MetaCache) MetaCache[path] = (fi.LastWriteTimeUtc, fi.Length, meta);
                return Copy(meta);
            }
            catch (Exception e) when (e is JsonException || e is NotSupportedException || e is ArgumentException || e is InvalidOperationException
                                      || e is IOException || e is UnauthorizedAccessException)
            {
                return LoadState(path); // kilitli/bozuk: asıl okuma (yeniden deneme, bozuk dosya kurtarma) aynen
            }
        }

        private static SaveState Copy(SaveState m)
        {
            var c = (SaveState)typeof(SaveState).GetMethod("MemberwiseClone", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic).Invoke(m, null);
            c.Players = new Dictionary<string, PlayerState>();
            c.NatAwarded = new List<string>(m.NatAwarded ?? new List<string>());
            c.NatReportOnly = new List<string>(m.NatReportOnly ?? new List<string>());
            return c;
        }

        private static SaveState RecoverState(string path, string error)
        {
            string folder = Path.GetDirectoryName(path), name = Path.GetFileName(path);
            try
            {
                string bad = Path.Combine(folder, DataNames.Backup, DataNames.Corrupt);
                Directory.CreateDirectory(bad);
                File.Copy(path, Path.Combine(bad, $"{DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture)}-{name}"), true);
            }
            catch (Exception) { }
            string hist = Path.Combine(folder, DataNames.History);
            if (Directory.Exists(hist))
                lock (SnapshotStore.Gate)
                foreach (var copy in Directory.GetFiles(hist, name, SearchOption.AllDirectories)
                                              .Concat(Directory.GetFiles(hist, name + SnapshotStore.Ext, SearchOption.AllDirectories))
                                              .OrderByDescending(f => Path.GetFileName(Path.GetDirectoryName(f)), StringComparer.Ordinal))
                {
                    try
                    {
                        var st = JsonSerializer.Deserialize<SaveState>(SnapshotStore.ReadText(copy));
                        if (st == null) continue;
                        SnapshotStore.Restore(copy, path);
                        Warn?.Invoke($"Durum dosyası bozuktu ({name}: {error}); {copy} kopyası geri yüklendi, bozuk dosya backup/corrupt klasöründe.");
                        return st;
                    }
                    catch (Exception) { }
                }
            Warn?.Invoke($"Durum dosyası bozuktu ({name}: {error}) ve sağlam kopyası yok; bu lig sıfırdan başlıyor. Bozuk dosya backup/corrupt klasöründe.");
            return null;
        }

        /// <summary>Eklentinin günlüğüne uyarı (Core günlüğe doğrudan erişemez; eklenti bağlar).</summary>
        public static Action<string> Warn;

        public static void SaveState(string path, SaveState state)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            var temp = path + ".tmp";
            string json = JsonSerializer.Serialize(state, Json);
            // 10.12.2026 denetim: durum çoğu yerde oyuna yazdıktan sonra kaydedilir; antivirüs/bulut eşitleme kilidiyle kaydedilemezse
            // sonraki döngü aynı değişikliği yeniden yazardı -> kısa aralıklarla yeniden denenir.
            for (int attempt = 0; ; attempt++)
            {
                try
                {
                    File.WriteAllText(temp, json, new UTF8Encoding(false));
                    File.Move(temp, path, true);
                    return;
                }
                catch (IOException) when (attempt < 5) { System.Threading.Thread.Sleep(150); }
                catch (UnauthorizedAccessException) when (attempt < 5) { System.Threading.Thread.Sleep(150); }
            }
        }

        /// <summary>Excel'in Türkçe ayarlarla doğrudan açtığı CSV (; ayırıcı, UTF-8 BOM, ondalık virgül).</summary>
        public static string Csv(UpdateResult r)
        {
            string N(double? v) => v == null ? "" : v.Value.ToString("0.00", CultureInfo.InvariantCulture).Replace('.', ',');
            var sb = new StringBuilder();
            sb.AppendLine("Oyuncu;Takım;Yaş;Mevki;Grup;Maç(sezon);Dakika(sezon);Puan(sezon);Form maçı;Form;Beklenti;Fark;CA;PA;ΔCA;ΔPA;Yeni CA;Yeni PA;Birikim;Açıklama;Oyunun gelişimi;Yazma");
            foreach (var p in Sorted(r))
            {
                var s = p.P;
                sb.AppendLine(string.Join(";", new[]
                {
                    Cell(s.Name), Cell(s.Team), s.Age.ToString(), Cell(s.PositionRaw), s.Group.ToString(),
                    s.Apps.ToString(), s.Minutes.ToString(), N(s.Rating), p.Matches.ToString(),
                    N(p.Form), N(p.Expected), N(p.Diff),
                    p.Ca?.ToString() ?? "", p.Pa?.ToString() ?? "",
                    Signed(p.DeltaCa), Signed(p.DeltaPa), p.NewCa?.ToString() ?? "", p.NewPa?.ToString() ?? "",
                    N(p.Acc), Cell(p.Reason),
                    p.GameDelta == null ? "" : Signed(p.GameDelta.Value), Cell(p.Written),
                }));
            }
            return sb.ToString();
        }

        public static string Summary(UpdateResult r, string club, string division, string source, bool dryRun,
            string writeNote = null, IList<string> writeLines = null)
        {
            var sb = new StringBuilder();
            var all = r.Proposals;
            sb.AppendLine($"FMDY (FM Dinamik Yetenek) — {(dryRun ? "KURU ÇALIŞTIRMA (oyuna hiçbir şey yazılmadı)" : "GÜNCELLEME (oyuna yazıldı)")}");
            if (writeNote != null) sb.AppendLine($"Yazma: {writeNote}");
            sb.AppendLine($"Oyun tarihi: {r.Date.Dmy()}   Sezon: {r.Season}   Kulüp: {club}   Lig: {division}");
            sb.AppendLine(r.Committed
                ? $"Bu sezonun {r.UpdateNumber}. güncellemesi olarak kaydedildi."
                : $"ÖNİZLEME: durum ilerletilmedi ({r.NotCommittedReason}).");
            if (r.SeasonRolledOver) sb.AppendLine("Yeni sezon algılandı: sezon toplamları sıfırlandı, kötü sezon sayaçları işlendi.");
            if (r.PaReviewed) sb.AppendLine("Bu güncellemede PA değerlendirmesi yapıldı.");
            sb.AppendLine();

            sb.AppendLine($"Kaynak: {source}");
            sb.AppendLine($"Okunan oyuncu: {all.Count}   CA okunan: {all.Count(p => p.P.CA != null)}   PA okunan: {all.Count(p => p.P.PA != null)}" +
                          $"   maçı olan: {all.Count(p => p.P.Apps > 0)}   dakikası okunan: {all.Count(p => p.P.Minutes > 0)}");
            if (all.Count > 0 && all.All(p => p.P.CA == null))
                sb.AppendLine("UYARI: hiçbir oyuncunun CA'sı okunamadı. 'PlayerCurrentAbility' / 'CurrentAbility' bu sürümde PersonReference üzerinde yanıt vermiyor olabilir; ozellikler.txt dosyasına bak.");
            sb.AppendLine("Mevki metni örnekleri: " + string.Join(" | ",
                all.Select(p => p.P.PositionRaw ?? "(yok)").Distinct().Take(15)));
            sb.AppendLine("Mevki grupları: " + string.Join(", ",
                all.GroupBy(p => p.P.Group).OrderBy(g => g.Key).Select(g => $"{g.Key}={g.Count()}")));
            sb.AppendLine();

            var m = r.Model;
            sb.AppendLine($"Lig modeli: {m.Players} oyuncu, eğim {m.Slope.ToString("0.0000", CultureInfo.InvariantCulture)} puan/CA " +
                          (m.SlopeFitted ? "(ligden hesaplandı)" : "(varsayılan; örneklem küçük)"));
            if (m.TeamFitted)
                sb.AppendLine($"Takım gücü: takım içi eğim {m.SlopeIn.ToString("0.0000", CultureInfo.InvariantCulture)}, takımlar arası {m.SlopeTeam.ToString("0.0000", CultureInfo.InvariantCulture)} puan/CA ({m.TeamMean.Count} takım)");
            foreach (var g in m.Groups.OrderBy(g => g.Key))
                sb.AppendLine($"  {g.Key,-4} n={g.Value.n,-4} ort. puan {g.Value.rating:0.00}   ort. CA {g.Value.ca:0.0}");
            if (m.All.n > 0) sb.AppendLine($"  TÜMÜ n={m.All.n,-4} ort. puan {m.All.rating:0.00}   ort. CA {m.All.ca:0.0}");
            sb.AppendLine();

            var changed = Sorted(r).Where(p => p.DeltaCa != 0 || p.DeltaPa != 0).ToList();
            sb.AppendLine($"Değişiklik önerisi: {changed.Count(p => p.DeltaCa > 0)} artış, {changed.Count(p => p.DeltaCa < 0)} düşüş, {changed.Count(p => p.DeltaPa != 0)} PA değişimi");
            foreach (var p in changed)
                sb.AppendLine($"  {p.P.Name,-28} {p.P.Team,-22} {p.P.Age,2}y  form {p.Form:0.00} / beklenti {p.Expected:0.00} ({p.Matches} maç)" +
                              $"  CA {p.Ca}→{p.NewCa}  PA {p.Pa}→{p.NewPa}  {p.Reason}");
            sb.AppendLine();

            if (writeLines != null && writeLines.Count > 0)
            {
                sb.AppendLine($"Oyuna yazılanlar ({writeLines.Count}):");
                foreach (var line in writeLines) sb.AppendLine(line);
                sb.AppendLine();
            }
            var notWritten = all.Where(p => p.Written != null && !p.Written.StartsWith("yazıldı", StringComparison.Ordinal)).ToList();
            if (notWritten.Count > 0)
            {
                sb.AppendLine($"Yazılamayan / bekleyen ({notWritten.Count}):");
                foreach (var p in notWritten) sb.AppendLine($"  {p.P.Name,-28} {p.P.Team,-22} {p.Written}");
                sb.AppendLine();
            }

            // Yaş grubuna göre: bizim verdiğimiz net CA ve oyunun kendi gelişiminin verdiği net CA (son güncellemeden bu yana).
            sb.AppendLine("Yaş grubuna göre CA değişimi (bu güncelleme):");
            sb.AppendLine("  grup     oyuncu   bizim (artış/düşüş/net)   oyunun kendi gelişimi (net, ölçülen oyuncu)");
            foreach (var (label, lo, hi) in new[] { ("≤21", 0, 21), ("22-24", 22, 24), ("25-29", 25, 29), ("30+", 30, 99) })
            {
                var g = all.Where(p => p.P.Age >= lo && p.P.Age <= hi).ToList();
                int ups = g.Count(p => p.DeltaCa > 0), downs = g.Count(p => p.DeltaCa < 0);
                var measured = g.Where(p => p.GameDelta != null).ToList();
                int game = measured.Sum(p => p.GameDelta.Value);
                sb.AppendLine($"  {label,-7} {g.Count,6}   +{ups} / -{downs} / {Signed(g.Sum(p => p.DeltaCa)),-5}             "
                              + (measured.Count > 0 ? $"{Signed(game)} ({measured.Count} oyuncu)" : "- (ilk ölçüm)"));
            }
            sb.AppendLine();
            sb.AppendLine("Karar dağılımı:");
            foreach (var g in all.GroupBy(p => p.Reason ?? "-").OrderByDescending(g => g.Count()))
                sb.AppendLine($"  {g.Count(),4}  {g.Key}");
            return sb.ToString();
        }

        /// <summary>Tanı için ham okuma: üst düzey değerler, liste notları ve her listeden ilk birkaç kayıt.</summary>
        public static string Raw(GameRecord record, int itemsPerList = 2, int maxDepth = 4)
        {
            var sb = new StringBuilder();
            WriteRaw(sb, record, "", itemsPerList, 0, maxDepth);
            return sb.ToString();
        }

        private static void WriteRaw(StringBuilder sb, GameRecord record, string indent, int itemsPerList, int depth, int maxDepth)
        {
            foreach (var v in record.Values.OrderBy(v => v.Key, StringComparer.Ordinal))
                sb.AppendLine($"{indent}{v.Key} = {(v.Value == null ? "(yanıt yok)" : GameText.StripLink(v.Value).Replace('\n', ' '))}");
            foreach (var note in record.ListNotes.OrderBy(n => n.Key, StringComparer.Ordinal))
                sb.AppendLine($"{indent}[{note.Key}] {note.Value}");
            if (depth >= maxDepth) return;
            foreach (var list in record.Lists.OrderBy(l => l.Key, StringComparer.Ordinal))
                for (int i = 0; i < Math.Min(itemsPerList, list.Value.Count); i++)
                {
                    sb.AppendLine($"{indent}{list.Key}[{i}] ({list.Value.Count} öğe)");
                    WriteRaw(sb, list.Value[i], indent + "    ", itemsPerList, depth + 1, maxDepth);
                }
        }

        private static IEnumerable<Proposal> Sorted(UpdateResult r) =>
            r.Proposals.OrderByDescending(p => p.DeltaCa != 0 || p.DeltaPa != 0)
                .ThenByDescending(p => Math.Abs(p.Diff ?? 0)).ThenBy(p => p.P.Team).ThenBy(p => p.P.Name);

        private static string Signed(int v) => v > 0 ? "+" + v : v.ToString();

        private static string Cell(string text) =>
            text == null ? "" : text.IndexOfAny(new[] { ';', '"', '\n' }) < 0 ? text : "\"" + text.Replace("\"", "\"\"") + "\"";
    }
}
