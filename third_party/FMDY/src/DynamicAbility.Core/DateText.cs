using System;
using System.Globalization;

namespace DynamicAbility
{
    /// <summary>
    /// Tarih metinleri her zaman Gregoryen/değişmez kültürle: dosyaya yazılan ve geri okunan tarihler bilgisayarın bölge
    /// ayarına bağlı olmasın (Tay/Budist takviminde "yyyy" 2569 verir; okuma döngüsü durur, yedek her seferinde alınırdı).
    /// </summary>
    internal static class DateText
    {
        public static string Iso(this DateTime d) => d.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        public static string IsoMonth(this DateTime d) => d.ToString("yyyy-MM", CultureInfo.InvariantCulture);
        public static string Dmy(this DateTime d) => d.ToString("dd.MM.yyyy", CultureInfo.InvariantCulture);
        public static string Stamp(this DateTime d) => d.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
        public static string IsoTime(this DateTime d) => d.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
        public static string Dmy(this DateTime? d) => d?.Dmy() ?? "?";
    }
}
