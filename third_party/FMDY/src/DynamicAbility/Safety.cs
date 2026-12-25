using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace DynamicAbility
{
    /// <summary>
    /// Asıl kariyere geçiş güvenlikleri (kullanıcı, 01.12.2026: "dördünü de yap"):
    /// 1) seçili kariyer yazma modu (OnCatalog), 2) yazmadan önce kayıt yedeği, 3) yüklemede son yazılanları bellekten doğrulama
    /// (güncelleme günü otomatik kaydına dönüş), 4) tanınmayan oyun sürümünde açık uyarı (canlı durum + bildirim).
    /// </summary>
    internal sealed partial class Controller
    {
        private const int BackupKeep = 3;          // kariyer başına saklanan otomatik yedek
        private const int BackupEveryDays = 120;   // sezonda ~2 yedek
        private readonly HashSet<string> _verified = new HashSet<string>();
        private readonly HashSet<string> _inactiveNotified = new HashSet<string>();

        /// <summary>Canlı durum için: açık kariyer (önek), kayıt adı ve FMDY'nin bu kariyerde başlatılıp başlatılmadığı.</summary>
        internal static string CurrentCareer { get; private set; }
        internal static string CurrentCareerName { get; private set; }
        internal static bool? CareerActive { get; private set; }

        /// <summary>Kariyer bellekten çıktı (ana menü / başka kayıt yükleniyor).</summary>
        private static void ForgetCareer() { CurrentCareer = null; CurrentCareerName = null; CareerActive = null; BackupWarning = null; }
        private bool _versionWarned;

        /// <summary>Canlı durumdaki uyarı (uygulama gösterir); yoksa null.</summary>
        internal static string WriteWarning { get; private set; }

        /// <summary>Kayıt yedeği alınamadığı için bu kariyerde yazma kapalı (uygulama "All good" yerine bunu gösterir); İngilizce.</summary>
        internal static string BackupWarning { get; private set; }

        internal static string SavesFolder() =>
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Sports Interactive", "Football Manager 27", "games");

        private static bool InList(string list, string save) =>
            !string.IsNullOrWhiteSpace(list) && list.Split(',').Any(x => string.Equals(x.Trim(), save, StringComparison.Ordinal));

        /// <summary>Oyun sürümü tanınmıyorsa yazma kapalıdır: kullanıcı oyunda ve uygulamada açıkça uyarılır (oturumda bir kez bildirim).</summary>
        private void WarnVersion(string buildError)
        {
            WriteWarning = "Oyun güncellenmiş olabilir: FMDY bu FM sürümünü tanımıyor. Oyunu bozmamak için FMDY duraklatıldı "
                           + "(okuma, oyun içi görünüm ve oyuncu değişikliği kapalı; verin korunuyor). FMDY'nin bu sürüme uyarlanması gerekiyor.";
            if (_versionWarned) return;
            _versionWarned = true;
            Plugin.L.LogWarning("Güvenli mod (tanınmayan sürüm): " + buildError);
            _panel.ShowSummaryToast("FMDY: the game seems to have been updated and FMDY doesn't recognise this FM version yet. To keep your game safe, FMDY is paused (no reading, no in-game display, no player changes; your data is kept). Watch for an FMDY update.", important: true);
        }

        /// <summary>Tanınmayan oyun sürümünde güvenli mod: otomatik/elle okuma, portal sekmesi ve profil bölümü çalışmaz.</summary>
        private bool SafeMode()
        {
            if (Plugin.NamesMigrationFailed)
            {
                WriteWarning = "Some FMDY files couldn't be renamed (another program may be using them), so FMDY is paused this session to keep your "
                               + "data safe. Restart the game.";
                if (!_versionWarned) { _versionWarned = true; _panel.ShowSummaryToast("FMDY: " + WriteWarning, important: true); }
                return true;
            }
            if (!GameMemory.IsUnknownBuild(out var error)) return false;
            WarnVersion(error);
            return true;
        }

        /// <summary>
        /// Yazmadan önce kayıt yedeği: kariyerin son yedeği yoksa ya da 120 oyun gününden eskiyse (ya da kayıt geri alınmışsa)
        /// Belgeler\Sports Interactive\Football Manager 27\games\&lt;kayıt&gt;.fm -> DynamicAbility\kayit-yedekleri\&lt;önek&gt;\.
        /// Yedek alınamadıysa hata metni (asıl kariyer modlarında yazma yapılmaz), alındıysa ya da gerekmiyorsa null.
        /// </summary>
        /// <summary>
        /// 10.12.2026 denetim: yeni kariyer kaydedilmeden önce oyun önceki kaydın adını taşır; yedek o (başka kariyerin) dosyası
        /// oluyordu ve yeni kariyere yedeksiz yazılıyordu. Aynı kayıt adı başka bir kariyerde kayıtlıysa ve kayıt dosyası bu kariyer
        /// ilk görüldüğünden beri hiç yazılmadıysa kariyer kaydedilmemiştir.
        /// </summary>
        private static bool UnsavedNewCareer(string save, string rawSave, string src)
        {
            try
            {
                string map = Path.Combine(Plugin.OutputFolder(), DataNames.CareersFile);
                if (!File.Exists(map)) return false;
                var entries = File.ReadAllLines(map).Select(l => l.Split(';')).Where(f => f.Length >= 4).ToList();
                var mine = entries.FirstOrDefault(f => f[1] == save);
                if (mine == null || mine.Length < 6) return false; // eski kayıt: ilk görülme zamanı bilinmiyor
                if (!entries.Any(f => f[1] != save && f[3] == rawSave)) return false;
                if (!DateTime.TryParseExact(mine[5], "yyyyMMdd-HHmmss", System.Globalization.CultureInfo.InvariantCulture,
                        System.Globalization.DateTimeStyles.AssumeUniversal | System.Globalization.DateTimeStyles.AdjustToUniversal, out var firstSeen)) return false;
                return File.GetLastWriteTimeUtc(src) < firstSeen;
            }
            catch (Exception) { return false; }
        }

        private string EnsureBackup(string save, string rawSave, DateTime date)
        {
            try
            {
                string src = Path.Combine(SavesFolder(), rawSave + ".fm");
                // Kayıt "games" altındaki bir klasördeyse orada aranır (10.12.2026 denetim).
                if (!File.Exists(src) && Directory.Exists(SavesFolder()))
                    try { src = new DirectoryInfo(SavesFolder()).EnumerateFiles(rawSave + ".fm", SearchOption.AllDirectories).OrderByDescending(f => f.LastWriteTimeUtc).FirstOrDefault()?.FullName ?? src; } catch (Exception) { } // aynı ad birden çok yerde: en son kaydedilen
                if (!File.Exists(src)) return $"kayıt dosyası bulunamadı ({src}); yedek alınamadığı için oyuna yazılmadı";
                if (UnsavedNewCareer(save, rawSave, src))
                    return $"bu yeni kariyer henüz kaydedilmemiş (oyun önceki kaydın adını, \"{rawSave}\", gösteriyor); yedek alınamadığı için oyuna yazılmadı. Kariyeri bir kez kaydet";
                string dir = Path.Combine(Plugin.OutputFolder(), DataNames.SaveBackups, save);
                Directory.CreateDirectory(dir);
                // Yalnızca bu kayıt adının yedekleri (yeni kariyer önce önceki kaydın adını taşır; kaydedilince yeni adla yeniden yedeklenir).
                var existing = Directory.GetFiles(dir, $"* {rawSave}.fm").OrderByDescending(f => Path.GetFileName(f), StringComparer.Ordinal).ToList();
                DateTime? latest = existing.Select(f => ParseDate(Path.GetFileName(f).Length >= 10 ? Path.GetFileName(f).Substring(0, 10) : null))
                                           .FirstOrDefault(d => d != null);
                if (latest != null && latest.Value <= date && (date - latest.Value).TotalDays < BackupEveryDays) return null;
                // 10.12.2026 denetim: kayıt o zamandan beri yeniden kaydedilmediyse aynı dosya yeniden kopyalanıp daha eski (farklı)
                // yedekler siliniyordu. File.Copy değişiklik zamanını korur: boyut ve zaman aynıysa yeni yedek gerekmez.
                var srcInfo = new FileInfo(src);
                if (existing.Select(f => new FileInfo(f)).Any(f => f.Length == srcInfo.Length && f.LastWriteTimeUtc == srcInfo.LastWriteTimeUtc)) return null;
                string dest = Path.Combine(dir, $"{date.Iso()} {rawSave}.fm");
                File.Copy(src, dest, true);
                // Yeni alınan yedek asla silinmez. 03.12.2026: kayıt geri alınınca (2aytest 15.06.2027 -> 13.07.2026) eski ilerleyişin
                // yedekleri ada göre "daha yeni" sayılıyor, yeni alınan en eski görünüp hemen siliniyordu -> "kayıt yedeği alınamadı"
                // (asıl kariyer modlarında yazmayı da durdururdu) ve her döngüde yeniden kopyalanıyordu. Önce bu ilerleyişin
                // (tarihi oyun tarihinden sonra olmayan) yedekleri, sonra ilerideki tarihliler; toplam BackupKeep.
                var others = Directory.GetFiles(dir, "*.fm").Where(f => !string.Equals(f, dest, StringComparison.OrdinalIgnoreCase))
                    .Select(f => (f, d: ParseDate(Path.GetFileName(f).Length >= 10 ? Path.GetFileName(f).Substring(0, 10) : null)))
                    .OrderByDescending(x => x.d != null && x.d.Value <= date).ThenByDescending(x => Path.GetFileName(x.f), StringComparer.Ordinal).ToList();
                foreach (var old in others.Skip(Math.Max(0, BackupKeep - 1)))
                    try { File.Delete(old.f); } catch (Exception) { }
                string msg = $"FMDY: \"{rawSave}\" kaydının yedeği alındı ({new FileInfo(dest).Length / (1024 * 1024)} MB, son kaydedilen hali).";
                Plugin.L.LogInfo(msg + " " + dest);
                _panel.Notify($"FMDY: backed up \"{rawSave}\" ({new FileInfo(dest).Length / (1024 * 1024)} MB, last saved state).");
                return null;
            }
            catch (Exception e)
            {
                return "kayıt yedeği alınamadı (" + e.Message + "); oyuna yazılmadı";
            }
        }

        /// <summary>
        /// Kayıt geri alma (araştırma 01.12.2026: güncelleme günü otomatik kaydına dönülünce FMDY yazdığını sanıyordu): kariyer yüklenip
        /// döngü başladığında, son güncellemede yazılan oyuncuların CA'sı bellekten okunur. Çoğu yazılmadan önceki değerindeyse kayıt
        /// yazmadan önceye dönmüştür: farklar yeniden yazılmak üzere bekleyene alınır ve lig bu döngüde okunup yazılır.
        /// Yalnızca son güncellemeden en fazla 45 gün sonra (oyunun kendi gelişimi karışmasın); her güncelleme için oturumda bir kez.
        /// </summary>
        private void VerifyWrites(Cycle c)
        {
            if (!c.CanWrite) return;
            foreach (var info in c.Chosen)
            {
                string path = StatePath(c, info);
                var st = Output.LoadState(path);
                if (st?.LastUpdate == null || !(ParseDate(st.LastUpdate) is DateTime last)) continue;
                if (c.Date < last || (c.Date - last).TotalDays > 45) continue;
                string key = $"{c.Save}|{info.Slug}|{st.LastUpdate}";
                if (!_verified.Add(key)) continue;
                var written = st.Players.Values.Where(p => p.LastWritten != 0 && p.Uid != 0 && p.LastCa != null).ToList();
                if (written.Count < 3) continue;
                var found = PlayerMemory.Find(written.Select(p => p.Uid).ToList(), out _);
                int kept = 0, lost = 0;
                var lostList = new List<PlayerState>();
                foreach (var p in written)
                {
                    if (!found.TryGetValue(p.Uid, out long address) || address == 0) continue;
                    int mem = PlayerMemory.ReadCa(address);
                    if (mem == p.LastCa.Value + p.LastWritten) kept++;
                    else if (mem == p.LastCa.Value) { lost++; lostList.Add(p); }
                }
                if (lost < 3 || lost < 0.8 * (kept + lost)) continue;
                foreach (var p in lostList) { p.VirtualCa += p.LastWritten; p.LastWritten = 0; }
                Output.SaveState(path, st);
                c.FlushNow.Add(info.Slug);
                string msg = $"FMDY: {info.Name} — kayıt son güncellemeden ({last.Dmy()}) önceki haline dönmüş; {lost} oyuncunun değişikliği yeniden yazılıyor.";
                Plugin.L.LogInfo(msg + $" (yazılmış görünen {kept})");
                c.Notes.Add($"{info.Name}: {lost} oyuncunun kaybolan değişikliği yeniden yazıldı");
                _panel.Notify($"FMDY: {info.Name} — the save is back to its state before the last update ({last.Dmy()}); re-applying changes for {lost} players.");
            }
        }
    }
}
