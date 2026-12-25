using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;

namespace DynamicAbility
{
    /// <summary>
    /// BepInEx\DynamicAbility altındaki dosya ve klasör adları (kullanıcı, 08.12.2026: "türkçe kısım kalmasın, dosya falan filan
    /// İngilizce olsun"). Eklenti ve uygulama aynı adları buradan alır. <see cref="Migrate"/> eski Türkçe adları bir kez yenilerine
    /// taşır: yalnızca yeniden adlandırma, içerik değişmez; hedef zaten varsa eskisi ".duplicate" ekiyle yanında kalır (veri silinmez).
    /// </summary>
    /// <summary>
    /// Ayar dosyasındaki (local.dynamicability.fm27.cfg) değerler İngilizce (08.12.2026). Eski Türkçe değerler okunurken
    /// karşılığına çevrilir: WriteMode Secili/Acik -> Started, Kuru -> WatchOnly; Impact Standart -> Standard, Guclu -> Stronger.
    /// </summary>
    public static class ConfigValues
    {
        public const string Started = "Started", WatchOnly = "WatchOnly", Test = "Test";
        public const string Standard = "Standard", Stronger = "Stronger";

        public static string WriteMode(string value)
        {
            string v = (value ?? "").Trim();
            if (v.Equals("Secili", StringComparison.OrdinalIgnoreCase) || v.Equals("Acik", StringComparison.OrdinalIgnoreCase)
                || v.Equals(Started, StringComparison.OrdinalIgnoreCase)) return Started;
            if (v.Equals("Kuru", StringComparison.OrdinalIgnoreCase) || v.Equals(WatchOnly, StringComparison.OrdinalIgnoreCase)) return WatchOnly;
            return Test;
        }

        public static string Impact(string value)
        {
            string v = (value ?? "").Trim();
            return v.Equals("Guclu", StringComparison.OrdinalIgnoreCase) || v.Equals(Stronger, StringComparison.OrdinalIgnoreCase) ? Stronger : Standard;
        }
    }

    public static class DataNames
    {
        // Klasörler
        public const string History = "history";
        public const string Backup = "backup";
        public const string Corrupt = "corrupt";
        public const string SaveBackups = "save-backups";
        public const string Manual = "manual";
        public const string Rollback = "rollback"; // backup\<önek>-rollback-<zaman>

        // Dosya türleri ("<tür>-<önek>-...")
        public const string State = "state";
        public const string Panel = "panel";
        public const string Decisions = "decisions";
        public const string Written = "written";
        public const string Summary = "summary";
        public const string Data = "data";
        public const string Values = "values";
        public const string TournamentAward = "tournament-award";
        public const string TournamentAward2 = "tournament-award2";
        public const string Holiday = "holiday";
        public const string Leagues = "leagues";
        public const string UiDump = "ui-dump";
        public const string WriteTest = "write-test";
        public const string TeamTest = "team-test";
        public const string Attributes = "attributes";
        public const string Preview = "preview";             // "-preview" eki (yazılmamış okuma)
        public const string International = "international"; // panel-<önek>-international.json (milli turnuvalar)

        // Tek dosyalar
        public const string CareersFile = "careers.txt";
        public const string LiveFile = "live-status.json";
        public const string CommandFile = "command.json";
        public const string AppPathFile = "app-path.txt";
        public const string CatalogFile = "catalog.txt";
        public const string WriteTestReportFile = "write-test-report.txt";
        public const string DiscoveryValuesFile = "discovery8-values.csv";

        // Uygulamanın kendi ayar klasörü (%AppData%)
        public const string AppFolder = "FMDY";
        public const string AppSettingsFile = "settings.json";
        public const string AppWatchlistFile = "watchlist.json";
        public const string AppErrorsFile = "errors.txt";

        private const string Marker = ".names-v2";

        private static readonly (string Old, string New)[] Exact =
        {
            ("kariyerler.txt", CareersFile), ("canli-durum.json", LiveFile), ("komut.json", CommandFile),
            ("uygulama-yolu.txt", AppPathFile), ("katalog.txt", CatalogFile), ("yazma-testi-rapor.txt", WriteTestReportFile),
            ("kesif8-deger.csv", DiscoveryValuesFile), ("ozellikler.txt", "properties.txt"), ("ham-veri.txt", "raw-data.txt"),
        };

        // Sıra önemli: uzun önek önce (milli-odul2- / milli-odul-).
        private static readonly (string Old, string New)[] Prefixes =
        {
            ("durum-", State + "-"), ("oneriler-", Decisions + "-"), ("yazilanlar-", Written + "-"), ("ozet-", Summary + "-"),
            ("veri-", Data + "-"), ("deger-", Values + "-"), ("milli-odul2-", TournamentAward2 + "-"), ("milli-odul-", TournamentAward + "-"),
            ("tatil-", Holiday + "-"), ("ligler-", Leagues + "-"), ("arayuz-dokum-", UiDump + "-"), ("yazma-testi-", WriteTest + "-"),
            ("takim-testi-", TeamTest + "-"), ("nitelikler-", Attributes + "-"), ("kesif-", "discovery-"),
        };

        private static readonly (string Old, string New)[] AppFiles =
        {
            ("ayarlar.json", AppSettingsFile), ("izleme.json", AppWatchlistFile), ("hatalar.txt", AppErrorsFile),
        };

        /// <summary>
        /// Eski klasör adının yeni karşılığı; değişmiyorsa null. Yalnızca FMDY'nin açtığı yerlerde (kariyer önekleri "yedek" gibi
        /// adlar olabilir): üstte gecmis/yedek/kayit-yedekleri, yedek altında bozuk ve geri alma arşivleri, arşivin içinde gecmis,
        /// kayit-yedekleri altında elle. <paramref name="parent"/> üst klasörün (yeni) adı, en üstte null.
        /// </summary>
        public static string NewFolderName(string name, string parent)
        {
            if (parent == null)
                return name == "gecmis" ? History : name == "yedek" ? Backup : name == "kayit-yedekleri" ? SaveBackups : null;
            if (parent == Backup)
            {
                if (name == "bozuk") return Corrupt;
                int i = name.IndexOf("-geri-alma-", StringComparison.Ordinal);
                return i > 0 ? name.Substring(0, i) + "-" + Rollback + "-" + name.Substring(i + "-geri-alma-".Length) : null;
            }
            if (parent.Contains("-" + Rollback + "-") && name == "gecmis") return History;
            if (parent == SaveBackups && name == "elle") return Manual;
            return null;
        }

        /// <summary>Eski (Türkçe) dosya adının yeni karşılığı; değişmiyorsa null.</summary>
        public static string NewFileName(string name)
        {
            string result = name;
            foreach (var (o, n) in Exact) if (result == o) { result = n; break; }
            if (result == name)
                foreach (var (o, n) in Prefixes) if (result.StartsWith(o, StringComparison.Ordinal)) { result = n + result.Substring(o.Length); break; }
            result = result.Replace("-onizleme.", "-" + Preview + ".");
            if (result.StartsWith(Panel + "-", StringComparison.Ordinal))
                result = result.Replace("-milli.json", "-" + International + ".json");
            return result == name ? null : result;
        }

        /// <summary>
        /// BepInEx\DynamicAbility klasöründeki eski adları taşır. Taşınamayan (kilitli) öğelerin sayısını döndürür; 0 = sorun yok.
        /// İlk tam taşımadan sonra yalnızca üst klasöre bakılır (".names-v2" işareti); alt klasörlere eski adlı dosya yazan kod kalmadı.
        /// </summary>
        public static int Migrate(string folder, Action<string> info = null)
        {
            if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder)) return 0;
            int moved = 0, failed = 0;
            _listFailed = 0;
            bool full = !File.Exists(Path.Combine(folder, Marker));
            Walk(folder, null, full, true, ref moved, ref failed);
            // Okunamayan klasör: işaret yazılmaz (sonraki açılışta yeniden bakılır) ama FMDY durdurulmaz.
            if (failed == 0 && _listFailed == 0 && full)
                try { File.WriteAllText(Path.Combine(folder, Marker), DateTime.Now.IsoTime()); } catch (Exception) { }
            if (moved > 0 || failed > 0) info?.Invoke($"Dosya adları İngilizceye taşındı: {moved} öğe" + (failed > 0 ? $", {failed} öğe taşınamadı (kilitli)" : "") + ".");
            return failed;
        }

        /// <summary>%AppData%\DinamikYetenek -> %AppData%\FMDY (ayarlar.json -> settings.json, izleme.json -> watchlist.json).</summary>
        public static void MigrateAppFolder(string appData)
        {
            try
            {
                string oldDir = Path.Combine(appData, "DinamikYetenek"), newDir = Path.Combine(appData, AppFolder);
                if (!Directory.Exists(oldDir)) return;
                Directory.CreateDirectory(newDir);
                foreach (var file in Directory.GetFiles(oldDir))
                {
                    string name = Path.GetFileName(file);
                    string target = Path.Combine(newDir, AppFiles.FirstOrDefault(x => x.Old == name).New ?? name);
                    if (!File.Exists(target)) File.Move(file, target);
                }
                if (!Directory.EnumerateFileSystemEntries(oldDir).Any()) Directory.Delete(oldDir);
            }
            catch (Exception) { }
        }

        /// <param name="parent">Bu klasörün (yeni) adı; en üst klasör için null.</param>
        /// <param name="files">Dosya adları da taşınsın mı (kayıt yedekleri oyuncunun kayıt adlarını taşır: dokunulmaz).</param>
        private static void Walk(string dir, string parent, bool recurse, bool files, ref int moved, ref int failed)
        {
            if (files)
                foreach (var file in SafeList(() => Directory.GetFiles(dir)))
                {
                    string neu = NewFileName(Path.GetFileName(file));
                    if (neu == null) continue;
                    if (Move(file, Path.Combine(dir, neu), false)) moved++; else failed++;
                }
            foreach (var sub in SafeList(() => Directory.GetDirectories(dir)))
            {
                string path = sub, name = Path.GetFileName(sub), neu = NewFolderName(name, parent);
                if (neu != null)
                {
                    string target = Path.Combine(dir, neu);
                    if (Directory.Exists(target)) MergeInto(sub, target, ref moved, ref failed);
                    else if (Move(sub, target, true)) moved++;
                    else { failed++; continue; }
                    path = target; name = neu;
                }
                // Taşınan ya da birleştirilen klasördeki eski adlı dosyalar da taşınsın (işaret varken de).
                if (recurse || neu != null) Walk(path, name, true, files && !(parent == null && name == SaveBackups), ref moved, ref failed);
            }
        }

        /// <summary>Hedef klasör zaten varsa (ör. yeni kod "history" açmış): eski klasörün içeriği taşınır, boşalınca silinir.</summary>
        private static void MergeInto(string from, string into, ref int moved, ref int failed)
        {
            foreach (var file in SafeList(() => Directory.GetFiles(from)))
            {
                string target = Path.Combine(into, Path.GetFileName(file));
                if (Move(file, target, false)) moved++; else failed++;
            }
            foreach (var sub in SafeList(() => Directory.GetDirectories(from)))
            {
                string target = Path.Combine(into, Path.GetFileName(sub));
                if (Directory.Exists(target)) MergeInto(sub, target, ref moved, ref failed);
                else if (Move(sub, target, true)) moved++; else failed++;
            }
            try { if (!Directory.EnumerateFileSystemEntries(from).Any()) Directory.Delete(from); } catch (Exception) { }
        }

        private static bool Move(string from, string to, bool folder)
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                try
                {
                    if (folder) Directory.Move(from, to);
                    else
                    {
                        // Hedef varsa eski dosya silinmez, yanına bırakılır.
                        string target = to;
                        for (int n = 1; File.Exists(target); n++) target = to + ".duplicate" + (n > 1 ? n.ToString() : "");
                        File.Move(from, target);
                    }
                    return true;
                }
                catch (IOException) { Thread.Sleep(300); }
                catch (UnauthorizedAccessException) { Thread.Sleep(300); }
            }
            return false;
        }

        private static int _listFailed;

        private static IEnumerable<string> SafeList(Func<string[]> list)
        {
            try { return list(); } catch (Exception) { _listFailed++; return Array.Empty<string>(); }
        }
    }
}
