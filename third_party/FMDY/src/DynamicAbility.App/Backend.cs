using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace DynamicAbility.App
{
    /// <summary>FM klasörü, eklentinin dosyaları ve uygulamanın kendi ayarı (%AppData%\FMDY\settings.json).</summary>
    internal static class GameFolder
    {
        public const int SteamAppId = 4530370; // Football Manager 27
        private static readonly string SettingsPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), DataNames.AppFolder, DataNames.AppSettingsFile);

        private sealed class AppSettings { public string FmFolder { get; set; } }

        public static string Root { get; private set; }

        public static string BepInEx => Path.Combine(Root, "BepInEx");
        public static string DataFolder => Path.Combine(BepInEx, "DynamicAbility");
        public static string LiveFile => Path.Combine(DataFolder, DataNames.LiveFile);
        public static string CommandFile => Path.Combine(DataFolder, DataNames.CommandFile);
        public static string ConfigFile => Path.Combine(BepInEx, "config", "local.dynamicability.fm27.cfg");
        public static string LogFile => Path.Combine(BepInEx, "LogOutput.log");
        public static string DoorstopFile => Path.Combine(Root, "doorstop_config.ini");

        public static bool IsValid(string folder) => !string.IsNullOrEmpty(folder) && File.Exists(Path.Combine(folder, "fm.exe"));

        /// <summary>Kayıtlı klasör, yoksa Steam kütüphanelerinde "Football Manager 27".</summary>
        public static void Detect()
        {
            // Sürükle-bırak paketi: uygulama FM klasöründeki BepInEx\plugins\DynamicAbility içinde; FM klasörü yukarıda.
            try
            {
                var dir = new DirectoryInfo(AppContext.BaseDirectory);
                for (int i = 0; i < 5 && dir != null; i++, dir = dir.Parent)
                    if (IsValid(dir.FullName)) { Root = dir.FullName; return; }
            }
            catch (Exception) { }
            try
            {
                if (File.Exists(SettingsPath))
                {
                    var s = JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(SettingsPath));
                    if (IsValid(s?.FmFolder)) { Root = s.FmFolder; return; }
                }
            }
            catch (Exception) { }
            foreach (var lib in SteamLibraries())
            {
                string candidate = Path.Combine(lib, "steamapps", "common", "Football Manager 27");
                if (IsValid(candidate)) { Root = candidate; return; }
            }
        }

        public static void Save(string folder)
        {
            Root = folder;
            Directory.CreateDirectory(Path.GetDirectoryName(SettingsPath));
            File.WriteAllText(SettingsPath, JsonSerializer.Serialize(new AppSettings { FmFolder = folder }));
        }

        private static IEnumerable<string> SteamLibraries()
        {
            // Denetim (04.12.2026): Steam başka bir yere kuruluysa kayıt defterindeki yol (HKCU\Software\Valve\Steam\SteamPath).
            string steam = null;
            try { steam = (Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Valve\Steam", "SteamPath", null) as string)?.Replace('/', '\\'); }
            catch (Exception) { }
            if (string.IsNullOrEmpty(steam) || !Directory.Exists(steam)) steam = @"C:\Program Files (x86)\Steam";
            yield return steam;
            string vdf = Path.Combine(steam, "steamapps", "libraryfolders.vdf");
            if (!File.Exists(vdf)) yield break;
            foreach (Match m in Regex.Matches(File.ReadAllText(vdf), "\"path\"\\s+\"([^\"]+)\""))
                yield return m.Groups[1].Value.Replace(@"\\", @"\");
        }

        public static bool FmRunning() => Process.GetProcessesByName("fm").Length > 0;

        public static string SavesFolder =>
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Sports Interactive", "Football Manager 27", "games");
        public static string BackupFolder => Path.Combine(DataFolder, DataNames.SaveBackups);
        public static string CareerMapFile => Path.Combine(DataFolder, DataNames.CareersFile);
    }

    /// <summary>kariyerler.txt: "kimlik;önek;menajer;kayıt adı;ilk görülme" (eklentinin kariyer ayrımı).</summary>
    internal sealed class CareerEntry
    {
        public string Uid, Prefix, Manager, SaveName, FirstSeen;
        public string Display => $"{SaveName}  ·  {Manager}" + (string.IsNullOrEmpty(FirstSeen) ? "" : $"  ·  first seen {FirstSeen}");

        public static List<CareerEntry> Read()
        {
            var list = new List<CareerEntry>();
            try
            {
                if (GameFolder.Root == null || !File.Exists(GameFolder.CareerMapFile)) return list;
                foreach (var line in File.ReadAllLines(GameFolder.CareerMapFile))
                {
                    var f = line.Split(';');
                    if (f.Length < 2) continue;
                    list.Add(new CareerEntry { Uid = f[0], Prefix = f[1], Manager = f.Length > 2 ? f[2] : "", SaveName = f.Length > 3 ? f[3] : f[1].Replace('_', ' '), FirstSeen = f.Length > 4 ? f[4] : "" });
                }
            }
            catch (Exception) { }
            return list;
        }
    }

    /// <summary>Eklentinin ~1,5 sn'de bir yazdığı canlı durum (LiveLink.cs ile aynı alanlar).</summary>
    internal sealed class LiveStatus
    {
        public string Zaman { get; set; }
        public string Surum { get; set; }
        public bool Acik { get; set; }
        public bool KariyerYuklu { get; set; }
        public string Kariyer { get; set; }
        public string OyunTarihi { get; set; }
        public bool Mesgul { get; set; }
        public string Ilerleme { get; set; }
        public string Takvim { get; set; }
        public string SonMesaj { get; set; }
        public string SonMesajZamani { get; set; }
        public string YazmaModu { get; set; }
        public string Uyari { get; set; }
        public string KariyerOnek { get; set; }   // açık kariyerin dosya öneki (kariyer tanındıysa)
        public string KariyerAdi { get; set; }    // kayıt adı
        public bool? KariyerEtkin { get; set; }   // FMDY bu kariyerde başlatıldı mı (null: henüz tanınmadı)
        public long KomutId { get; set; }
        public string KomutSonucu { get; set; }
        public List<LeagueEntry> Ligler { get; set; } // açık kariyerin seçilebilir ligleri (07.12.2026)

        public sealed class LeagueEntry
        {
            public string Anahtar { get; set; }
            public string Ad { get; set; }
            public string Ulke { get; set; }
            public bool Acik { get; set; }
            public bool Kendi { get; set; }
            public bool Oynanmiyor { get; set; }
        }

        /// <summary>Kariyerin lig seçimini eklentinin okuduğu dosyaya yazar (ligler-&lt;önek&gt;.txt; satır başına "Ad (Ülke)").</summary>
        public static void WriteLeagueChoice(string career, IEnumerable<string> keys)
        {
            string path = Path.Combine(GameFolder.DataFolder, $"{DataNames.Leagues}-{career}.txt");
            Directory.CreateDirectory(GameFolder.DataFolder);
            var lines = new List<string> { "# FMDY: bu kariyerde izlenen ligler (Ctrl+F9 ya da FMDY uygulamasından değiştirilir)" };
            lines.AddRange(keys);
            string tmp = path + ".tmp";
            File.WriteAllLines(tmp, lines, new UTF8Encoding(false));
            File.Copy(tmp, path, true);
            File.Delete(tmp);
        }

        /// <summary>Okunamazsa null.</summary>
        public static LiveStatus Read()
        {
            try
            {
                if (GameFolder.Root == null || !File.Exists(GameFolder.LiveFile)) return null;
                using var fs = new FileStream(GameFolder.LiveFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                using var sr = new StreamReader(fs, Encoding.UTF8);
                return JsonSerializer.Deserialize<LiveStatus>(sr.ReadToEnd());
            }
            catch (Exception) { return null; }
        }

        /// <summary>Eklentinin son yazdığından bu yana geçen süre (dosya zamanına göre).</summary>
        public static double AgeSeconds()
        {
            try { return (DateTime.Now - File.GetLastWriteTime(GameFolder.LiveFile)).TotalSeconds; }
            catch (Exception) { return double.MaxValue; }
        }
    }

    internal static class Commands
    {
        public static long Send(string command)
        {
            long id = DateTime.Now.Ticks;
            Directory.CreateDirectory(GameFolder.DataFolder);
            File.WriteAllText(GameFolder.CommandFile, JsonSerializer.Serialize(new { Id = id, Komut = command }));
            return id;
        }
    }

    /// <summary>BepInEx ayar dosyası: "[Bölüm]" altında "Anahtar = değer" satırları; açıklamalar korunur.</summary>
    internal static class CfgFile
    {
        /// <summary>
        /// Oyun (BepInEx) dosyayı her Ctrl+F9 ayar değişikliğinde yeniden yazar; o anda okunursa paylaşım hatası olabilir
        /// (denetim 04.12.2026: açılışta çökme riski) -> paylaşımlı okuma, kısa aralıklarla 5 deneme.
        /// </summary>
        private static string[] ReadLines()
        {
            for (int attempt = 0; ; attempt++)
            {
                try
                {
                    using var fs = new FileStream(GameFolder.ConfigFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                    using var sr = new StreamReader(fs, Encoding.UTF8);
                    var lines = new List<string>();
                    string l;
                    while ((l = sr.ReadLine()) != null) lines.Add(l);
                    return lines.ToArray();
                }
                catch (IOException) when (attempt < 4) { System.Threading.Thread.Sleep(80); }
            }
        }

        public static Dictionary<string, string> Read()
        {
            var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            if (!File.Exists(GameFolder.ConfigFile)) return values;
            string section = "";
            foreach (var raw in ReadLines())
            {
                string line = raw.Trim();
                if (line.StartsWith("[") && line.EndsWith("]")) { section = line.Trim('[', ']'); continue; }
                if (line.Length == 0 || line.StartsWith("#")) continue;
                int eq = line.IndexOf('=');
                if (eq > 0) values[$"{section}.{line.Substring(0, eq).Trim()}"] = line.Substring(eq + 1).Trim();
            }
            return values;
        }

        /// <summary>Verilen "Bölüm.Anahtar" değerlerini değiştirir; dosyada olmayan anahtar bölümünün sonuna eklenir.</summary>
        public static void Write(Dictionary<string, string> changes)
        {
            var lines = ReadLines().ToList();
            string section = "";
            var done = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 0; i < lines.Count; i++)
            {
                string line = lines[i].Trim();
                if (line.StartsWith("[") && line.EndsWith("]")) { section = line.Trim('[', ']'); continue; }
                if (line.Length == 0 || line.StartsWith("#")) continue;
                int eq = line.IndexOf('=');
                if (eq <= 0) continue;
                string key = $"{section}.{line.Substring(0, eq).Trim()}";
                if (changes.TryGetValue(key, out var value)) { lines[i] = $"{line.Substring(0, eq).Trim()} = {value}"; done.Add(key); }
            }
            foreach (var kv in changes.Where(kv => !done.Contains(kv.Key)))
            {
                int dot = kv.Key.IndexOf('.');
                string sec = kv.Key.Substring(0, dot), name = kv.Key.Substring(dot + 1);
                int at = lines.FindIndex(l => l.Trim() == $"[{sec}]");
                if (at < 0) { lines.Add(""); lines.Add($"[{sec}]"); lines.Add(""); lines.Add($"{name} = {kv.Value}"); continue; }
                int end = at + 1;
                while (end < lines.Count && !lines[end].TrimStart().StartsWith("[")) end++;
                lines.Insert(end, $"{name} = {kv.Value}");
                lines.Insert(end + 1, "");
            }
            File.Copy(GameFolder.ConfigFile, GameFolder.ConfigFile + ".app-backup", true);
            File.WriteAllLines(GameFolder.ConfigFile, lines, new UTF8Encoding(true));
        }
    }

    /// <summary>BepInEx'in "Unity Doorstop" ayarı: kapalıysa FM eklentisiz (tamamen normal) açılır.</summary>
    internal static class Doorstop
    {
        public static bool? Enabled()
        {
            if (!File.Exists(GameFolder.DoorstopFile)) return null;
            var m = Regex.Match(File.ReadAllText(GameFolder.DoorstopFile), @"^\s*enabled\s*=\s*(\w+)", RegexOptions.Multiline);
            return m.Success ? m.Groups[1].Value.Equals("true", StringComparison.OrdinalIgnoreCase) : (bool?)null;
        }

        public static void Set(bool on)
        {
            string text = File.ReadAllText(GameFolder.DoorstopFile);
            text = Regex.Replace(text, @"^(\s*enabled\s*=\s*)\w+", "${1}" + (on ? "true" : "false"), RegexOptions.Multiline);
            File.WriteAllText(GameFolder.DoorstopFile, text);
        }
    }

    internal sealed class LogEntry
    {
        public int Line { get; set; }
        public string Level { get; set; }   // Hata / Uyarı / Bilgi (mantık bu değerlere bakar; gösterimde çevrilir)
        public string Text { get; set; }
        public bool Important { get; set; }
        public bool Success { get; set; }
    }

    /// <summary>BepInEx günlüğündeki eklenti satırları (yalnızca okunur, FM açıkken de); kullanıcıya göre sadeleştirilmiş.</summary>
    internal static class LogReader
    {
        private static readonly string[] Keywords =
        {
            "eksik", "atlandı", "yazılamadı", "iptal", "durdu", "hata", "geri alınmış", "başka bir kariyerde", "bitti", "Veri tamlığı",
            "Yeni kariyer", "uygulandı", "Bekleyen", "güncellendi",
        };
        private static readonly string[] SuccessWords = { "bitti", "uygulandı", "güncellendi", "yazıldı" };
        private static readonly string[] SelfHealing =
        {
            "bu durakta tek başına yeniden okunacak", "ertesi gün yeniden", "oyun boşta kalınca yeniden", "Game data read timed out",
        };

        /// <summary>Kullanıcıya gösterilmeyen teknik bilgi satırları (yalnızca "Bilgi" düzeyinde).</summary>
        private static readonly Regex[] Hidden = new[]
        {
            @"^Panel: kendi panel ayarları", @"^Arayüz dökümü:", @"^Keşif\b", @"^Profil bölümü yerine etiket", @"^Profil kutusu: oyunun kutucuk",
            @"^Yazma testi kısayolu: kapalı\.?$",
        }.Select(p => new Regex(p, RegexOptions.Compiled | RegexOptions.CultureInvariant)).ToArray();

        /// <summary>
        /// Uygulama İngilizce (04.12.2026): eklentinin günlük satırları Türkçe kalır (önem ve başarı onlara göre), gösterim için sık
        /// satırlar kalıpla İngilizceye çevrilir. Sırayla uygulanır; her kalıp satırda eşleştiği her yerde değiştirilir.
        /// </summary>
        private static readonly (Regex re, string en)[] Translations = new (string, string)[]
        {
            // Yükleme, kısayollar
            (@"^FMDY yükleyicisi hazır \(oyun açıkken güncellenebilir\)\.?", "FMDY loader ready (it can be updated while the game is running)."),
            (@"^FMDY: kod (?:yeniden )?yüklendi \(sürüm (\d+), [^)]*\)\.?", "FMDY loaded new code (version $1)."),
            (@"^Kısayol: ", "Hotkey: "), (@"^Panel kısayolu: ", "Panel hotkey: "), (@"^Yazma testi kısayolu: ", "Write-test hotkey: "), (@": kapalı\.?$", ": off"),
            (@"^Geçersiz kısayol '([^']*)', (\S+) kullanılıyor\.", "Invalid hotkey '$1', using $2."),
            (@"^Geçersiz panel kısayolu '([^']*)', (\S+) kullanılıyor\.", "Invalid panel hotkey '$1', using $2."),
            (@"^Ctrl\+F9: FMDY açıldı\.", "Ctrl+F9: FMDY turned on."), (@"^Ctrl\+F9: FMDY kapatıldı\.", "Ctrl+F9: FMDY turned off."),
            (@"^Ctrl\+F9: oyun içi görünüm açıldı\.", "Ctrl+F9: in-game display on."), (@"^Ctrl\+F9: oyun içi görünüm kapatıldı\.", "Ctrl+F9: in-game display off."),
            (@"^Ctrl\+F9: FMDY uygulaması açılıyor.*$", "Ctrl+F9: opening the FMDY app."),
            (@"^FMDY uygulaması açılamadı: ", "Could not open the FMDY app: "),
            // Otomatik güncelleme ve döngü
            (@"^Otomatik güncelleme: oyun tarihi .*?izleniyor \(aralık (\d+) gün\)\.?", "Auto update: watching the game date (interval $1 days)."),
            (@"^Otomatik güncelleme: oyun tarihi .*?izleniyor.*$", "Auto update: watching the game date."),
            (@"^Otomatik kontrol: ligler okunuyor\.*", "Automatic check: reading the leagues…"),
            (@"^Otomatik kontrol: tarih işlenemedi: ", "Automatic check: could not process the date: "),
            (@"^Ligler okunuyor\.*", "Reading the leagues…"),
            (@"^Güncelleme döngüsü \(([^)]*)\): (\d+) lig — ", "Update cycle ($1): $2 leagues — "),
            (@" \(kulüp yok: menajer işsiz\)", " (no club: manager unemployed)"),
            (@"^Güncelleme döngüsü durdu: oyun tarihi değişti \(([^)]*)\); oyun boşta kalınca yeniden\.", "Update cycle paused: the game date changed ($1); it resumes when the game is idle."),
            (@"^Güncelleme döngüsü kullanıcı tarafından iptal edildi \((\d+) lig yapılmadı\)\.", "Update cycle cancelled by the user ($1 leagues not done)."),
            (@"^Güncelleme döngüsü hatası: ", "Update cycle error: "),
            (@"^Güncelleme (\d+) dakikayı aştı; kilit kaldırıldı, döngü bırakıldı\.", "The update took over $1 minutes; lock released, cycle abandoned."),
            (@"^FMDY güncellemesi başarısız: ", "FMDY update failed: "),
            (@"^Döngü bitti \(([^)]*)\): güncellenen lig yok; sıradaki kontrol (\S+?)\.(?= |$)", "Cycle done ($1): no league updated; next check $2."),
            (@"^Durum okuması: (\d+) lig tam okunacak", "Status read: $1 leagues will be read in full"),
            (@"^(Status read: .*) \(parçalı\)", "$1 (in parts)"),
            (@"; okunmayan \((\d+)\): ", "; not read ($1): "),
            (@"^Veri tamlığı: tam (\d+), eksik (\d+)", "Data completeness: $1 complete, $2 missing"),
            (@" \(parçalı; dönemde toplam (\d+) lig\)", " (in parts; $1 leagues this period)"),
            // Lig okuma ve yazma
            (@": okuma \((\d+) oyuncu, (\d+) takım[^)]*\)\.", ": reading ($1 players, $2 clubs)."),
            (@": okuma eksik \((\d+) oyuncudan (\d+)'\p{L}+ (?:CA'\p{L}+ yok|verisi eksik)\); ", ": incomplete read ($2 of $1 players missing data); "),
            (@": okuma yine eksik \((\d+) oyuncudan (\d+)'\p{L}+ (?:CA'\p{L}+ yok|verisi eksik)\); ", ": incomplete read again ($2 of $1 players missing data); "),
            (@"bu durakta tek başına yeniden okunacak\.", "it will be re-read on its own at this stop."),
            (@"bu lig atlandı, ertesi gün yeniden\.", "league skipped, retrying the next day."),
            (@": okuma boş döndü; yeniden okunacak \(([\d/]+)\)\.", ": the read came back empty; re-reading ($1)."),
            (@": sezon adı okunamadı\.", ": could not read the season name."),
            (@"^(.+?) okunamadı \(okuyucu başlatılamadı\); döngü durdu\.", "Could not read $1 (the reader did not start); cycle stopped."),
            (@"^(.+?) işlenemedi: ", "$1 could not be processed: "),
            (@": (\d+) oyuncu, lig tablosu \((\d+) takım\)\.", ": $1 players, league table ($2 clubs)."),
            (@"Sezon sonu \(kapanış\) güncellemesi, ", "Season-end (close) update, "),
            (@"oyuna yazılıyor \(mod '([^']*)'[^:]*\): ", "writing to the game (mode '$1'): "),
            (@"(\d+) oyuncu yazıldı, (\d+) atlandı, (\d+) yazılamadı", "$1 players written, $2 skipped, $3 failed"),
            (@"Kaçan sezon kapanışı \(([^,)]+), önceki sezon verisiyle, (\d+) oyuncu\): ", "Missed season close ($1, from last season's data, $2 players): "),
            (@"Kaçan sezon kapanışı", "Missed season close"),
            (@"; (\d+) oyuncu oyuna yazıldı$", "; $1 players written to the game"),
            (@": geriye dönük (.+?) uygulandı: (\d+) oyuncu \(\+(\d+) / (\d+)\), (\d+) atlandı; bu döngüde oyuna yazılır\.",
                ": retroactive $1 applied: $2 players (+$3 / $4), $5 skipped; written to the game in this cycle."),
            (@"^Bekleyen (\d+) yazma tamamlandı \((\d+) bekleyen; (\d+) atlandı\)\.", "Pending writes done: $1 written ($2 pending; $3 skipped)."),
            (@"^Milli turnuva ödülleri \(havuz\) — ", "International tournament boosts (pool) — "),
            (@"^Milli turnuva ödülleri verilemedi: ", "Could not apply international tournament boosts: "),
            (@"^Milli turnuva paneli kaydedilemedi: ", "Could not save the international tournament panel: "),
            // Döngü özeti ("FMDY: bitti")
            (@"^FMDY: bitti — (\d+) lig güncellendi, ", "FMDY: done — $1 leagues updated, "),
            (@" \((\d+) oyuncu oyuna yazıldı\)\.", " ($1 players written to the game)."),
            (@" \(oyuna yazılmadı\)\.", " (nothing written to the game)."),
            (@" Veri tam \((\d+)/(\d+) lig\)\.", " Data complete ($1/$2 leagues)."),
            (@" UYARI: (\d+) lig eksik okundu \(([^)]*)\); ", " WARNING: $1 leagues read incompletely ($2); "),
            (@"yarın yeniden denenecek — (\d+) gün ilerleyip kilit ekranını bekle\.", "will retry tomorrow — advance $1 day and wait for the lock screen."),
            (@"oyun bir gün ilerleyince yeniden denenecek\.", "will retry after the next game day."),
            (@" Sıradaki güncelleme (\S+) \(tatil yapacaksan dönüşü bu tarihe ayarla\)\.", " Next update $1 (going on holiday? set your return to this date)."),
            (@" Devam edebilirsin\.", " You can carry on."),
            (@" Not: ", " Note: "),
            (@": kaçan (\S+?) kapanışı", ": missed $1 season close"),
            (@": okuma eksik, atlandı", ": incomplete read, skipped"),
            (@": okuma boş, atlandı", ": empty read, skipped"),
            (@": katalog sırası değişmiş, atlandı", ": league list order changed, skipped"),
            (@": oynanabilir lig değil, atlandı", ": not a playable league, skipped"),
            (@": bu dönemin güncellemesi yapılmış, önizleme", ": this period's update already done, preview"),
            (@": sezon oynanmıyor, önizleme", ": season not in play, preview"),
            (@": oyuncu okunamadı", ": players could not be read"),
            (@": maç verisi yok \(lig kariyerde yüklenmemiş olabilir\), atlandı", ": no match data (the league may not be loaded in this career), skipped"),
            (@": tatilden (\d+) güncelleme", ": $1 updates from the holiday"),
            (@": milli turnuva (\d+) oyuncu", ": international tournament, $1 players"),
            (@": geriye dönük düzeltme (\d+) oyuncu", ": retroactive correction, $1 players"),
            (@": (\d+) oyuncunun kaybolan değişikliği yeniden yazıldı", ": lost changes re-written for $1 players"),
            (@": hata(?=[;.]|$)", ": error"),
            // Yedek, kariyer, kayıt
            (@"^FMDY: ""(.*)"" kaydının yedeği alındı \((\d+) MB, son kaydedilen hali\)\..*$", "FMDY: backed up \"$1\" ($2 MB, last saved state)."),
            (@"^FMDY: ""(.*)"" kaydının yedeği alındı \(([^)]*)\)\..*$", "FMDY: backed up \"$1\" ($2)."),
            (@"^Kayıt yedeği: ", "Save backup: "),
            (@"^FMDY: kayıt geri alınmış \(eklenti verisi (\S+?)(?: tarihindeydi)?, oyun (\S+?)\)", "FMDY: the save was rolled back (FMDY data was at $1, the game at $2)"),
            (@" Eklenti verisi (\S+) kopyasına döndürüldü; kaldığı yerden devam ediyor\.", " FMDY data restored to the $1 copy; carrying on from there."),
            (@"; uygun kopya yok, bu kariyer için sıfırdan başlanıyor\.", "; no matching copy, starting this career from scratch."),
            (@" Eski veri: .*$", ""),
            (@"^FMDY: daha yeni bir kayda dönülmüş \(eklenti verisi (\S+), oyun (\S+)\); o zaman çizgisinin verisi \((\S+)\) geri yüklendi\..*$",
                "FMDY: you went back to a later save (FMDY data was at $1, the game at $2); FMDY's data from that save ($3) was brought back."),
            (@"^Seçili ligler oyunda bulunamadı \(adı değişmiş ya da oyun dili değişmiş olabilir\): (.*)$",
                "Leagues you follow weren't found in the game (renamed, or the game language changed): $1. Choose them again in Ctrl+F9 > Leagues; their history is kept."),
            (@"^(.+?): ligin adı değişmiş; ""(.+?)"" verisi bu lige taşındı \(oyuncuların %(\d+)'ı aynı\)\.", "$1: the league was renamed; FMDY's data for it carries on ($3% of the players match)."),
            (@"^(.+?): (.+?) lig değiştirmiş; kaydı taşındı \(geçmiş ve sezon bilgisi; .*$", "$1: $2 moved from another league; their FMDY history moved with them."),
            (@"^(.+?): (.+?) lig değiştirmiş; kaydı taşındı \(sezon toplamı; .*$", "$1: $2 moved from another league; their season total moved with them."),
            (@"^FMDY: (.+?) — kayıt son güncellemeden \(([^)]*)\) önceki haline dönmüş; (\d+) oyuncunun değişikliği yeniden yazılıyor\..*$",
                "FMDY: $1 — the save is back to its state before the last update ($2); re-applying changes for $3 players."),
            (@"^FMDY: bu kayıt adı \(""(.*)""\) daha ileri tarihli \(([^)]*)\) başka bir kariyerde kullanılmış\..*$",
                "FMDY: this save name (\"$1\") was used by another career with a later date ($2). Nothing was done so they do not mix. Save this career under a DIFFERENT name (with \"test\" in it)."),
            (@"^FMDY bu kariyerde kapalı \(""(.*)""\)\..*$", "FMDY is off in this career (\"$1\"). To start it, use the start button in the FMDY app."),
            (@"^FMDY: (.+?) oyunda ayrıntılı oynatılmıyor .*$",
                "FMDY: $1 is not played in full detail in this career (not added as a playable league), so it is skipped this season. You can turn it off under Settings > Leagues."),
            (@"^Yeni kariyer kaydedildi: menajer (.*?) \(kimlik [^)]*\), kayıt ""(.*)"" -> dosya öneki ""[^""]*""\.", "New career registered: manager $1, save \"$2\"."),
            // Uyarılar
            (@"^Oyun verisi yok: önce bir kariyer yükle\.", "No game data: load a career first."),
            (@"^Oyun şu an işlem yapıyor ya da maçta; boştayken tekrar dene\.", "The game is busy or in a match; try again when it is idle."),
            (@"^Bellekte yüklü kariyer yok: okuma yapılmadı\.", "No career loaded in memory: nothing was read."),
            (@"^Oyun tarihi okunamadı; güncelleme iptal\.", "Could not read the game date; update cancelled."),
            (@"^Lig kataloğu okunamadı.*$", "Could not read the league list."),
            (@"^Panel kaydedilemedi: ", "Could not save the panel: "),
            (@"^Yazma kapalı: ", "Writing disabled: "),
            (@"^Yazılanlar doğrulanamadı: ", "Could not verify the written changes: "),
            (@"^Durum kopyası alınamadı: ", "Could not copy the state: "),
            (@"^Güncelleme tarihleri gösterilemedi: ", "Could not show the update dates: "),
            (@"^Tatil fotoğrafı hatası: ", "Holiday snapshot error: "),
            (@"^CA/PA bellekten okunamadı: ", "Could not read ability data from memory: "),
            (@"^Oyun içi panel bu oturum için kapatıldı \(([^)]*)\): (.*?)\. Güncellemeler etkilenmez; özet dosyaları yazılmaya devam eder\.",
                "In-game panel turned off for this session ($1): $2. Updates are not affected; summary files are still written."),
            // Oyun içi sayfa ve profil
            (@"^Profil (?:etiketi|kutusu): (\d+) oyuncunun verisi hazır \(([^)]*)\)\.", "Player profiles: data ready for $1 players ($2)."),
            (@"^Profil etiketi: ", "Player profile: "), (@"^Profil verisi okunamadı: ", "Could not read profile data: "),
            (@"^FMDY sayfası açıldı\.", "FMDY page opened."),
            (@"^FMDY sayfası kapandı \(dışarı tıklandı\)\.", "FMDY page closed (clicked outside)."),
            (@"^FMDY sayfası kapandı", "FMDY page closed"), (@"^FMDY sayfası: ", "FMDY page: "),
            (@"^FMDY sekmesi portala eklendi\.", "FMDY tab added to the Portal."), (@"^FMDY sekmesi: ", "FMDY tab: "),
            (@" \(bu oturumda kapatıldı\)", " (turned off for this session)"),
            // 10.12.2026 denetim: çevirisi eksik satırlar
            (@"^Kariyer bilgisi güncellendi: önek ""[^""]*"", kayıt ""(.*)"" -> ""(.*)""\.", "Career details updated: save \"$1\" is now \"$2\"."),
            (@"^Lig seçimi yazılamadı: ", "Could not save the league choice: "),
            (@"^(.+?): Haziran ortası, lig tablosu bitmiş görünmüyor \(play-off aşamaları\); sezon bitti sayıldı\.",
                "$1: mid-June and the table doesn't look finished (play-offs); the season is treated as finished."),
            (@"^(.+?): (.+?) sezonunun kapanışı kaçmış; önceki sezon verisi yetersiz \((\d+) oyuncu\), kapanış atlandı\.",
                "$1: the end of the $2 season was missed and there is too little data from it ($3 players), so the season close was skipped."),
            (@"^Yönetim uygulaması: Ayarlar yeniden yüklendi \(eklenti açık\)\.", "FMDY app: settings reloaded (mod on)."),
            (@"^Yönetim uygulaması: Ayarlar yeniden yüklendi \(eklenti kapalı\)\.", "FMDY app: settings reloaded (mod off)."),
            (@"^Dosya adları İngilizceye taşındı: (\d+) öğe, (\d+) öğe taşınamadı \(kilitli\)\.", "FMDY data files renamed to English: $1 items; $2 could not be moved (in use)."),
            (@"^Dosya adları İngilizceye taşındı: (\d+) öğe\.", "FMDY data files renamed to English: $1 items."),
            (@"^Ayar: (WriteMode|Impact) '([^']*)' -> '([^']*)'\.", "Setting $1 updated: '$2' -> '$3'."),
            (@"^Bazı FMDY dosyaları taşınamadı.*$", "Some FMDY files couldn't be renamed (another program may be using them), so FMDY is paused this session. Restart the game."),
        }.Select(p => (new Regex(p.Item1, RegexOptions.Compiled | RegexOptions.CultureInvariant), p.Item2)).ToArray();

        private static readonly Regex CaPaNumbers = new(@"[+\-−]?\d+\s*(CA|PA)\b|\b(CA|PA)\s*[:=]?\s*[+\-−]?\d|\bPA kesintisi\b|(?i:\bpotansiyel)", RegexOptions.Compiled);

        private static readonly Regex TrDate =new(@"\b(\d{2})\.(\d{2})\.(\d{4})\b", RegexOptions.Compiled);

        private static string WriteMode(string mode) => ConfigValues.WriteMode(mode) switch
        {
            ConfigValues.Started => "all started careers", ConfigValues.WatchOnly => "watch only", _ => "test",
        };

        /// <summary>Teknik ayrıntıları (klasör yolları, eski ad) kullanıcı diline çevirir; gösterilmeyecek satır için null.</summary>
        private static string Friendly(string text, string level)
        {
            text = text.Replace("Dynamic Ability", "FMDY").Replace("Dinamik Yetenek", "FMDY");
            if (level == "Bilgi" && Hidden.Any(h => h.IsMatch(text))) return null;
            // Ürün kuralı: güç/potansiyel sayıları ve ipuçları arayüzde gösterilmez (10.12.2026 denetim: "+5 CA, +3 PA" sızıyordu).
            if (CaPaNumbers.IsMatch(text)) return null;
            text = Regex.Replace(text, @";\s*çıktı:\s*.*\)\s*$", ")");
            text = Regex.Replace(text, @"^FMDY ([\d.]+(?:-\w+)?) (?:yeniden )?yüklendi \(yazma modu: ([^)]*)\)", m => $"FMDY {m.Groups[1].Value} loaded (write mode: {WriteMode(m.Groups[2].Value)})");
            foreach (var (re, en) in Translations) if (re.IsMatch(text)) text = re.Replace(text, en);
            text = Regex.Replace(text, @"(?<![\d.,/])\b1 (league|player|club|update)s\b", "1 $1"); // "1 leagues" -> "1 league"
            // Denetim (04.12.2026): kullanıcıya "CA" jargonu gösterilmez.
            text = Regex.Replace(text, @"\bCA/PA\b|\bCA'(sı|si|ları|leri)\b|\bCA\b", "ability data");
            text = TrDate.Replace(text, m => DateTime.TryParseExact(m.Value, "dd.MM.yyyy", System.Globalization.CultureInfo.InvariantCulture,
                                                                      System.Globalization.DateTimeStyles.None, out var d) ? En.Date(d) : m.Value);
            return En.T(text); // kalan ay adları, ondalık virgül; bilinmeyen metin olduğu gibi
        }

        public static List<LogEntry> Read(int max = 600)
        {
            var list = new List<LogEntry>();
            if (GameFolder.Root == null || !File.Exists(GameFolder.LogFile)) return list;
            string[] lines;
            using (var fs = new FileStream(GameFolder.LogFile, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (var sr = new StreamReader(fs, Encoding.UTF8))
                lines = sr.ReadToEnd().Split('\n');
            for (int i = 0; i < lines.Length; i++)
            {
                string l = lines[i].TrimEnd('\r');
                var m = Regex.Match(l, @"^\[(Info|Warning|Error|Fatal|Message)\s*:\s*(Dynamic Ability[^\]]*)\]\s?(.*)$");
                if (!m.Success) continue;
                string level = m.Groups[1].Value switch { "Error" or "Fatal" => "Hata", "Warning" => "Uyarı", _ => "Bilgi" };
                string raw = m.Groups[3].Value;
                // Kendiliğinden düzelen durumlar uyarı sayılmaz (denetim 04.12.2026: çözülmüş eski uyarı "1 uyarı" diye kalıyordu).
                if (level == "Uyarı" && SelfHealing.Any(k => raw.Contains(k))) level = "Bilgi";
                if (raw.StartsWith("Game data read finished") || raw.StartsWith("Yanıtsız kalanlar")) continue; // teknik okuma ayrıntısı
                string text = Friendly(raw, level);
                if (text == null) continue; // teknik ayrıntı (gösterilmez)
                bool reload = raw.Contains("yeniden yüklendi") || raw.Contains("kod yüklendi") || raw.Contains("kod yeniden");
                list.Add(new LogEntry
                {
                    Line = i + 1, Level = level, Text = text,
                    Important = level != "Bilgi" || (!reload && Keywords.Any(k => raw.IndexOf(k, StringComparison.OrdinalIgnoreCase) >= 0))
                                || (!reload && Regex.IsMatch(raw, @"^Dynamic Ability [\d.]+(?:-\w+)? yüklendi")),
                    Success = level == "Bilgi" && SuccessWords.Any(k => raw.IndexOf(k, StringComparison.OrdinalIgnoreCase) >= 0),
                });
            }
            if (list.Count > max) list = list.Skip(list.Count - max).ToList();
            list.Reverse(); // yeniden eskiye
            return list;
        }
    }
}
