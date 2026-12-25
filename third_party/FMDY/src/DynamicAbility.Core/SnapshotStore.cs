using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Geçmiş kopyaları sıkıştırılmış tutar (kullanıcı, 07.12.2026: "diski gereksiz doldurmayalım"). Ölçüm: Corum_test'te 3. sezonun
    /// bir kopyası 83 MB, sıkıştırınca ~8 MB; 3 yıllık kariyerde gecmis ~1 GB -> ~100 MB. Dosya başına gzip ("durum-....json.gz"):
    /// tek dosya geri yüklenebilir, eski (sıkıştırılmamış) kopyalar da okunmaya devam eder.
    /// </summary>
    internal static class SnapshotStore
    {
        public const string Ext = ".gz";

        /// <summary>Arka plan sıkıştırması ile geri yükleme aynı anda aynı dosyaya dokunmasın.</summary>
        public static readonly object Gate = new object();

        /// <summary>Kopyadaki dosyanın asıl adı ("durum-x.json.gz" -> "durum-x.json").</summary>
        public static string LogicalName(string path)
        {
            string n = Path.GetFileName(path);
            return n.EndsWith(Ext, StringComparison.OrdinalIgnoreCase) ? n.Substring(0, n.Length - Ext.Length) : n;
        }

        /// <summary>Dosyayı kopya klasörüne sıkıştırarak yazar (önce geçici dosya: yarım kopya kalmaz).</summary>
        public static void Save(string source, string dir)
        {
            string dest = Path.Combine(dir, Path.GetFileName(source) + Ext);
            string tmp = dest + ".tmp";
            using (var input = new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
            using (var output = new FileStream(tmp, FileMode.Create, FileAccess.Write))
            using (var gz = new GZipStream(output, CompressionLevel.Fastest))
                input.CopyTo(gz);
            File.Move(tmp, dest, true);
            string plain = Path.Combine(dir, Path.GetFileName(source));
            if (File.Exists(plain)) File.Delete(plain); // aynı günün eski biçimdeki kopyası
        }

        /// <summary>Kopyadaki dosyayı (sıkıştırılmış ya da değil) hedefe açar.</summary>
        public static void Restore(string snapshotFile, string destination)
        {
            if (!snapshotFile.EndsWith(Ext, StringComparison.OrdinalIgnoreCase)) { File.Copy(snapshotFile, destination, true); return; }
            string tmp = destination + ".tmp";
            using (var input = new FileStream(snapshotFile, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (var gz = new GZipStream(input, CompressionMode.Decompress))
            using (var output = new FileStream(tmp, FileMode.Create, FileAccess.Write))
                gz.CopyTo(output);
            File.Move(tmp, destination, true);
        }

        public static string ReadText(string path)
        {
            using var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            if (!path.EndsWith(Ext, StringComparison.OrdinalIgnoreCase)) using (var r = new StreamReader(input, Encoding.UTF8)) return r.ReadToEnd();
            using var gz = new GZipStream(input, CompressionMode.Decompress);
            using var sr = new StreamReader(gz, Encoding.UTF8);
            return sr.ReadToEnd();
        }

        /// <summary>
        /// Klasördeki sıkıştırılmamış veri dosyalarını (json/csv/txt) sıkıştırır; eski sürümün kopyaları ve geri alma arşivleri için.
        /// Her dosya ayrı: önce .gz yazılır, sonra asıl silinir (yarıda kesilirse ikisi birden kalır, veri kaybolmaz). Kazanılan bayt.
        /// </summary>
        public static long CompressFolder(string dir, Func<bool> keepGoing = null)
        {
            long saved = 0;
            if (!Directory.Exists(dir)) return 0;
            foreach (var f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories).ToList())
            {
                if (keepGoing != null && !keepGoing()) break;
                string ext = Path.GetExtension(f).ToLowerInvariant();
                if (ext != ".json" && ext != ".csv" && ext != ".txt") continue;
                try
                {
                    lock (Gate)
                    {
                        if (!File.Exists(f)) continue;
                        long before = new FileInfo(f).Length;
                        Save(f, Path.GetDirectoryName(f)); // Save asıl dosyayı da siler
                        saved += before - new FileInfo(f + Ext).Length;
                    }
                }
                catch (Exception) { /* kilitli ya da silinmiş: sonra yeniden denenir */ }
            }
            return saved;
        }
    }
}
