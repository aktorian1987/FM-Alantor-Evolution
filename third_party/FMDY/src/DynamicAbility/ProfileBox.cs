using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Il2CppInterop.Runtime;
using SI.Bindable;
using UnityEngine;
using UnityEngine.UIElements;

namespace DynamicAbility
{
    /// <summary>
    /// Oyuncu profilinde FMDY bilgisi (kullanıcı, 04.12.2026: "oyuncu profillerinde form durumu görünsün, CA/PA belli etmeden; sene boyu
    /// aşırı formdaysa ona göre bilgi olacak"). İlk deneme (sürüm 17–19: etiket + kutucukların üstünde büyük "FMDY FORMU" kutusu) için
    /// kullanıcı: "çok büyük olmuş, oyun arayüzüyle alakası yok; küçük bir yere az bilgiyle kompakt yapsaydın" -> yalnızca isim satırında,
    /// oyuncunun adının yanında, oyunun kendi yazısıyla aynı yazı tipi/boyut/renkte küçük bir işaret: renkli nokta + seviye ("Good", "Career season";
    /// −4..+4, İngilizce — kullanıcı: "uygulamayı full İngilizce yapalım"). Sürüm 22–24 başlığın sağındaki (gözlemci) boşluktaydı; kullanıcı
    /// istemedi. Sürüm 25: nitelik bloğunda ayak bölümünün altında, onun eşi bir bölüm; isim satırındaki etiket yalnızca orada yer yoksa.
    /// Güç (CA) ve potansiyel (PA) gösterilmez. Ekrandaki oyuncu bağlama ağacından: "PlayerReportHeaderRemapper* > objectID" = UniqueId.
    /// Veri kariyerin durum dosyalarından arka planda (oyuncu başına Uid), dosyalar değişince yeniden. Oyunun öğeleri değiştirilmez;
    /// yalnızca kendi küçük öğemiz eklenir, ekran yeniden çizilince yeniden eklenir, yeniden yüklemede kaldırılır.
    /// </summary>
    internal sealed partial class Controller
    {
        private const string BadgeName = "FMDY-ProfilEtiket";

        private sealed class ProfileInfo
        {
            public string Name;
            public int Apps;
            public double? Rating, Expected;
        }

        private readonly System.Diagnostics.Stopwatch _profileClock = System.Diagnostics.Stopwatch.StartNew();
        private double _profileTickAt, _profileFilesAt;
        private Dictionary<uint, ProfileInfo> _profileIndex;
        private string _profileIndexCareer;
        private DateTime _profileIndexStamp;
        private Task<(Dictionary<uint, ProfileInfo> index, string career, DateTime stamp, string error)> _profileLoad;
        private VisualElement _badge;
        private uint _shownUid;
        private const string SectionName = "FMDY-BaslikBolumu";
        private VisualElement _section, _feetBlock;
        private uint _noRoomUid;
        private uint _sectionUid;
        private string _sectionKey;
        private bool _profileFailed;
        private int _profileErrors;

        private static readonly Color Flat = new Color(0.70f, 0.72f, 0.76f, 1f);

        /// <summary>Her karede çağrılır; işi saniyede iki kez yapar.</summary>
        private void TickProfile()
        {
            if (_profileFailed) return;
            if (!Plugin.InGameDisplay.Value || SafeMode()) { if (_badge != null || _section != null) RemoveProfileElements(); return; } // kapalı / tanınmayan sürüm
            double now = _profileClock.Elapsed.TotalSeconds;
            if (now - _profileTickAt < 0.5) return;
            _profileTickAt = now;
            try
            {
                PollProfileIndex(now);
                if (_reader.Busy && _cycle != null && !_cycle.Chunked) return; // kilitli güncellemede dokunma
                UpdateProfile();
                _profileErrors = 0; // üst üste hata sayılır; arada başarılı tur sıfırlar
            }
            catch (Exception e)
            {
                // Oyunun arayüzüne asla istisna sızdırma; üst üste hatada özellik bu oturumda kapanır.
                if (++_profileErrors >= 5) { _profileFailed = true; RemoveProfileElements(); }
                Plugin.L.LogWarning($"Profil etiketi: {e.Message}" + (_profileFailed ? " (bu oturumda kapatıldı)" : ""));
            }
        }

        /// <summary>Yeniden yüklemeden önce: kendi öğemizi oyunun ağacından kaldır.</summary>
        private void RemoveProfileElements()
        {
            try { _badge?.RemoveFromHierarchy(); } catch (Exception) { }
            try { _section?.RemoveFromHierarchy(); } catch (Exception) { }
            _badge = null; _section = null; _shownUid = 0; _sectionUid = 0;
        }

        // ── Veri (arka planda) ───────────────────────────────────────────

        private void PollProfileIndex(double now)
        {
            if (_profileLoad != null)
            {
                if (!_profileLoad.IsCompleted) return;
                var r = _profileLoad.IsFaulted ? (null, null, default, _profileLoad.Exception?.GetBaseException().Message) : _profileLoad.Result;
                _profileLoad = null;
                if (r.error != null) Plugin.L.LogWarning("Profil verisi okunamadı: " + r.error);
                else
                {
                    _profileIndex = r.index; _profileIndexCareer = r.career; _profileIndexStamp = r.stamp; _shownUid = 0; // içerik yenilensin
                    Plugin.L.LogInfo($"Profil etiketi: {r.index.Count} oyuncunun verisi hazır ({r.career}).");
                }
                return;
            }
            string career = CareerActive == true ? CurrentCareer : null;
            if (career == null) { if (_profileIndex != null) { _profileIndex = null; _profileIndexCareer = null; } return; }
            if (career == _profileIndexCareer && now - _profileFilesAt < 10) return;
            _profileFilesAt = now;
            string folder = Plugin.OutputFolder();
            if (!Directory.Exists(folder)) return;
            var files = OwnFiles(folder, DataNames.State, career);
            DateTime stamp = files.Length == 0 ? DateTime.MinValue : files.Max(f => File.GetLastWriteTimeUtc(f));
            if (career == _profileIndexCareer && stamp <= _profileIndexStamp) return;
            _profileLoad = Task.Run(() => BuildProfileIndex(files, career, stamp));
        }

        /// <summary>Arka plan iş parçacığında: oyunun nesnelerine dokunmaz (yalnızca dosya + JSON).</summary>
        private static (Dictionary<uint, ProfileInfo>, string, DateTime, string) BuildProfileIndex(string[] files, string career, DateTime stamp)
        {
            try
            {
                var index = new Dictionary<uint, ProfileInfo>();
                foreach (var file in files)
                {
                    var state = Output.LoadState(file);
                    if (state?.Players == null) continue;
                    foreach (var st in state.Players.Values)
                    {
                        if (st == null || st.Uid == 0) continue;
                        var info = new ProfileInfo
                        {
                            Name = st.Name, Apps = st.SeasonLeagueApps,
                            Rating = st.SeasonLeagueApps > 0 ? st.SeasonLeagueRatingSum / st.SeasonLeagueApps : (double?)null,
                            Expected = st.SeasonExpApps > 0 ? st.SeasonExpSum / st.SeasonExpApps : (double?)null,
                        };
                        // Aynı oyuncu iki ligin dosyasında (transfer): daha çok maçı olan (güncel) kayıt.
                        if (!index.TryGetValue(st.Uid, out var old) || info.Apps > old.Apps) index[st.Uid] = info;
                    }
                }
                return (index, career, stamp, null);
            }
            catch (Exception e) { return (null, career, stamp, e.Message); }
        }

        // ── Ekran ────────────────────────────────────────────────────────

        private void UpdateProfile()
        {
            // Denetim (04.12.2026): veri yokken (FMDY bu kariyerde kapalı / henüz okuma yok) oyunun ağacında arama yapma.
            if (_profileIndex == null || _profileIndex.Count == 0) { if (_badge != null || _section != null) RemoveProfileElements(); return; }
            var root = MainRoot();
            var report = root == null ? null : FindByName(root, "PlayerReport", 6000);
            var nameText = root == null ? null : FindByName(root, "PlayerName", 3000);
            uint uid = _profileIndex == null || report == null || nameText == null ? 0 : ViewedPlayerUid(StripTags((nameText.TryCast<TextElement>())?.text));
            if (uid == 0 || !_profileIndex.TryGetValue(uid, out var info)) { if (_badge != null || _section != null) RemoveProfileElements(); return; }

            // Önce nitelik bloğunda ayak bölümünün altı (kullanıcı, 04.12.2026: "oyunun arayüzüyle iç içe, sanki hep varmış gibi"; başlıktaki
            // gözlemci yeri değil). Olmazsa (yer yok, yapı farklı) isim satırındaki küçük etiket.
            if (ShowFormSection(report, uid, info)) return;
            try { _section?.RemoveFromHierarchy(); } catch (Exception) { }
            _section = null;

            var verdict = Verdict(info);
            if (verdict == null) { if (_badge != null) RemoveProfileElements(); return; } // az maç: etiket yok

            // İsim satırında (gezinme çubuğu, SISafeAreaElement) adın bölümünden hemen sonra.
            VisualElement child = nameText, row = nameText.parent;
            for (int i = 0; i < 8 && row != null && TypeName(row) != "SISafeAreaElement"; i++) { child = row; row = row.parent; }
            if (row == null || TypeName(row) != "SISafeAreaElement") { RemoveProfileElements(); return; }
            if (_badge == null || !Same(_badge.parent, row) || uid != _shownUid)
            {
                RemoveStray(row, BadgeName);
                try { _badge?.RemoveFromHierarchy(); } catch (Exception) { }
                _badge = MakeBadge(verdict.Value, nameText.TryCast<TextElement>());
                row.Insert(row.IndexOf(child) + 1, _badge);
                _shownUid = uid;
            }
        }

        /// <summary>
        /// Sezonun beklentiye göre seviyesi −4..+4 (kullanıcı, 04.12.2026: "normal, good, excellent, muhteşem, kariyer sezonu gibi; 4 iyi
        /// 4 kötü sınıflandırma"; arayüz İngilizce). Fark = sezon lig ortalama puanı − FMDY sezon beklentisi; az maçta sıfıra çekilir
        /// (× maç/(maç+5)). Eşikler 2aytest 2026/27 dağılımından (4097 oyuncu, 5+ maç: %70'i ±0,06 içinde, %1–%99 = −0,27..+0,38):
        /// ±0,05 / ±0,10 / ±0,16 / ±0,24 -> Normal ~%40, ±1 ~%15, ±2 ~%8, ±3 ~%4, ±4 ~%1–2. 5'ten az lig maçında etiket gösterilmez.
        /// </summary>
        internal static int SeasonLevel(int apps, double? rating, double? expected)
        {
            if (apps < 5 || rating == null || expected == null) return int.MinValue;
            double d = (rating.Value - expected.Value) * apps / (apps + 5.0);
            double a = Math.Abs(d);
            int level = a >= 0.24 ? 4 : a >= 0.16 ? 3 : a >= 0.10 ? 2 : a >= 0.05 ? 1 : 0;
            return d < 0 ? -level : level;
        }

        private static readonly string[] LevelText = { "Nightmare season", "Terrible", "Poor", "Below par", "Normal", "Good", "Excellent", "Outstanding", "Career season" };
        // Oyunun ayak çubuğu gibi (kullanıcı, 04.12.2026: "4'ü doluyken sarı değil yemyeşil olsun; ayaktaki gibi, kötüyse kırmızılaşsın,
        // iyiyse daha yeşil"): −4 kırmızı -> turuncu -> sarı | +1 sarımsı yeşil -> +4 parlak yeşil.
        private static readonly Color[] LevelColor =
        {
            Hex(0xE5383B), Hex(0xF0603A), Hex(0xF5963A), Hex(0xF2C94C),
            Flat,
            Hex(0xB8E356), Hex(0x8EE04F), Hex(0x63DD4A), Hex(0x3FE04A),
        };

        private static Color Hex(int v) => new Color(((v >> 16) & 255) / 255f, ((v >> 8) & 255) / 255f, (v & 255) / 255f, 1f);

        private static (string Text, Color Color)? Verdict(ProfileInfo info)
        {
            int level = SeasonLevel(info.Apps, info.Rating, info.Expected);
            if (level == int.MinValue) return null;
            return (LevelText[level + 4], LevelColor[level + 4]);
        }

        /// <summary>Renkli nokta + kısa yazı; yazı tipi, boyut ve renk oyuncunun adından (oyunun kendi stili).</summary>
        private static VisualElement MakeBadge((string Text, Color Color) v, TextElement like)
        {
            var badge = new VisualElement { name = BadgeName };
            badge.pickingMode = PickingMode.Ignore;
            try { badge.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); } catch (Exception) { }
            try { badge.style.alignItems = new StyleEnum<Align>(Align.Center); } catch (Exception) { }
            try { badge.style.alignSelf = new StyleEnum<Align>(Align.Center); } catch (Exception) { }
            badge.style.marginLeft = new StyleLength(10f);
            badge.style.marginRight = new StyleLength(10f);
            badge.style.flexShrink = new StyleFloat(0f);

            var dot = new VisualElement();
            dot.pickingMode = PickingMode.Ignore;
            dot.style.width = new StyleLength(7f); dot.style.height = new StyleLength(7f);
            var r = new StyleLength(3.5f);
            dot.style.borderTopLeftRadius = r; dot.style.borderTopRightRadius = r; dot.style.borderBottomLeftRadius = r; dot.style.borderBottomRightRadius = r;
            dot.style.backgroundColor = new StyleColor(v.Color);
            dot.style.marginRight = new StyleLength(6f);
            badge.Add(dot);

            float size = 13f; Color color = new Color(0.92f, 0.93f, 0.95f, 1f);
            FontDefinition font = default; bool haveFont = false;
            if (like != null)
            {
                try { var s = like.resolvedStyle.fontSize; if (s >= 9 && s <= 24) size = s; } catch (Exception) { }
                try { var c = like.resolvedStyle.color; if (c.a > 0.3f) color = c; } catch (Exception) { }
                try { font = like.resolvedStyle.unityFontDefinition; haveFont = font.fontAsset != null || font.font != null; } catch (Exception) { }
            }
            var label = new Label(v.Text);
            label.enableRichText = false;
            label.pickingMode = PickingMode.Ignore;
            label.style.fontSize = new StyleLength(size);
            label.style.color = new StyleColor(new Color(color.r, color.g, color.b, color.a * 0.85f));
            label.style.marginLeft = new StyleLength(0f); label.style.marginRight = new StyleLength(0f);
            label.style.paddingLeft = new StyleLength(0f); label.style.paddingRight = new StyleLength(0f);
            label.style.paddingTop = new StyleLength(0f); label.style.paddingBottom = new StyleLength(0f);
            if (haveFont) label.style.unityFontDefinition = new StyleFontDefinition(font);
            badge.Add(label);
            return badge;
        }

        // ── Nitelik bloğundaki bölüm ─────────────────────────────────────

        private const float SectionHeight = 70f;        // geniş: ayırıcı 12 + 1 + 13, yan yana iki yarım 40, pay 4
        private const float SectionHeightNarrow = 110f; // dar (sütun < 260 px): ayırıcı 8 + 1 + 8, alt alta iki parça 40 + 8 + 40, pay 5

        /// <summary>
        /// Kullanıcı (04.12.2026, sürüm 24'ün ekran görüntüsünde): "gözlemci yerinin üstüne koymayalım; burası nasıl" -> nitelik bloğunda
        /// Fiziksel sütununun altı, "Sol Ayak / Sağ Ayak"ın altındaki boş alan. Yapı (keşif): Fiziksel sütunu (#Frame, 299 px) >
        /// [Fiziksel | Kalecilik | ayırıcı | #PlayerReportFootednessBlock]; sütun bloğun yüksekliğine uzuyor, ayakların altında ~80 px boş.
        /// Bölümümüz ayak bölümünün eşi: yatay ayırıcı + iki yarım sütun (gri başlık / değer / basamak çubuğu), yazı ve renkler oradaki
        /// öğelerden. Yer yetmezse (kaleci, küçük pencere) eklenmez -> isim satırındaki etiket.
        /// </summary>
        private bool ShowFormSection(VisualElement report, uint uid, ProfileInfo info)
        {
            // Ayak bölümü iki yerleşimde farklı sarılı: geniş pencerede "#PlayerReportFootednessBlock > FootednessExpect", dar pencerede
            // (1024 px) adsız kap. İkisinde de Fiziksel sütunu = FootednessExpect'in "#Frame" adlı, ≥3 çocuklu ilk atası.
            var feetCore = _feetBlock != null && IsInside(_feetBlock, report) ? _feetBlock : null;
            if (feetCore == null) { feetCore = FindDeep(report, "FootednessExpect", 8000); _feetBlock = feetCore; }
            if (feetCore == null || !Shown(feetCore)) return false;
            VisualElement feet = feetCore, column = feetCore.parent;
            for (int i = 0; i < 6 && column != null && !(column.name == "Frame" && column.hierarchy.childCount >= 3); i++) { feet = column; column = column.parent; }
            if (column == null || column.name != "Frame" || !Shown(column)) return false;

            // Kullanılabilir alt sınır: sütun içeriğine göre boyutlanıyorsa (dar yerleşim) aynı x/genişlikteki atanın altı.
            var c = column.worldBound; var f = feet.worldBound;
            if (float.IsNaN(c.yMax) || float.IsNaN(f.yMax) || c.height <= 0 || c.width <= 0) return false; // henüz yerleşmedi
            float limit = c.yMax;
            var up = column.parent;
            for (int i = 0; i < 4 && up != null; i++, up = up.parent)
            {
                var u = up.worldBound;
                if (Math.Abs(u.x - c.x) > 2 || Math.Abs(u.width - c.width) > 2) break;
                limit = Math.Max(limit, u.yMax);
            }
            bool wide = c.width >= 260;
            float need = wide ? SectionHeight : SectionHeightNarrow;

            string key = SectionKey(info) + (wide ? "|w" : "|n");
            bool placed = _section != null && Same(_section.parent, column);
            if (placed && uid == _sectionUid && key == _sectionKey)
            {
                // Yerleşim bir kare sonra hesaplanır: taşarsa bu oyuncuda vazgeç.
                var r = _section.worldBound;
                if (r.height > 0 && r.yMax > limit + 1)
                {
                    try { _section.RemoveFromHierarchy(); } catch (Exception) { }
                    _section = null; NoRoom(uid, $"taştı: bölüm {r.yMin:0}-{r.yMax:0}, sınır {limit:0}", permanent: true);
                    return false;
                }
                RemoveBadgeOnly();
                return true;
            }
            // Yer yoksa 3 sn sonra yeniden bakılır (ekran yeniden kurulurken ölçüler geçici olabilir).
            if (uid == _noRoomUid && (_noRoomPermanent || _profileClock.Elapsed.TotalSeconds - _noRoomAt < 3)) return false;
            if (limit - f.yMax < need) { NoRoom(uid, $"boş {limit - f.yMax:0} px < {need:0} (sütun {c.yMin:0}-{c.yMax:0}, ayak alt {f.yMax:0}, sınır {limit:0})"); return false; }

            for (int i = column.hierarchy.childCount - 1; i >= 0; i--)
            {
                var old = column.hierarchy.ElementAt(i);
                if (old != null && old.name == SectionName) old.RemoveFromHierarchy();
            }
            try { _section?.RemoveFromHierarchy(); } catch (Exception) { }
            _section = MakeFormSection(info, column, feet, wide);
            column.hierarchy.Add(_section);
            _sectionUid = uid; _sectionKey = key;
            RemoveBadgeOnly();
            return true;
        }

        private double _noRoomAt;
        private uint _noRoomLogged;
        private bool _noRoomPermanent; // yerleşince taştı: bu oyuncuda bir daha denenmez (ekle/kaldır titremesi olmasın)

        private void NoRoom(uint uid, string why, bool permanent = false)
        {
            _noRoomUid = uid; _noRoomPermanent = permanent; _noRoomAt = _profileClock.Elapsed.TotalSeconds;
            if (_noRoomLogged != uid) { _noRoomLogged = uid; Plugin.L.LogInfo($"Profil bölümü yerine etiket ({uid}): {why}"); }
        }

        private void RemoveBadgeOnly()
        {
            if (_badge == null) return;
            try { _badge.RemoveFromHierarchy(); } catch (Exception) { }
            _badge = null; _shownUid = 0;
        }

        private static string SectionKey(ProfileInfo i) =>
            FormattableString.Invariant($"{i.Apps}|{i.Rating:0.000}|{i.Expected:0.000}");

        /// <summary>
        /// Ayak bölümünün eşi: ayırıcı, sonra iki 143 px sütun (aralık 12). Sol: "Season Form" / seviye / 4 basamaklı çubuk (dolu basamak =
        /// |seviye|, seviyenin renginde). Sağ: "League Rating" / ortalama + beklenti ve maç. CA/PA yok; yalnızca maç puanı ve beklenti.
        /// </summary>
        private static VisualElement MakeFormSection(ProfileInfo info, VisualElement column, VisualElement feet, bool wide)
        {
            TextElement title = null, value = null;
            var segments = new List<Color>();
            float segRadius = 0f;
            foreach (var e in Descendants(feet, 400))
            {
                if (e.name == "LeftFootText" || e.name == "RightFootText") { title ??= e.TryCast<TextElement>(); continue; }
                if (e.name == "text" && value == null) { value = e.TryCast<TextElement>(); continue; }
                if (e.name == "stepper")
                    for (int i = 0; i < e.hierarchy.childCount; i++)
                    {
                        var s = e.hierarchy.ElementAt(i);
                        try { segments.Add(s.resolvedStyle.backgroundColor); segRadius = s.resolvedStyle.borderTopLeftRadius; } catch (Exception) { }
                    }
            }
            title ??= value; value ??= title;

            // Boş basamak rengi: basamaklar içinde en renksizi (ayakların ikisi de tam doluysa varsayılan).
            Color empty = new Color(1f, 1f, 1f, 0.16f);
            float best = 1f;
            foreach (var s in segments)
            {
                float spread = Mathf.Max(s.r, Mathf.Max(s.g, s.b)) - Mathf.Min(s.r, Mathf.Min(s.g, s.b));
                if (s.a > 0.05f && spread < best) { best = spread; if (spread < 0.12f) empty = s; }
            }

            Color line = new Color(1f, 1f, 1f, 0.12f);
            var sample = FindDeep(column, "layout-divider-solid-horizontal", 600);
            if (sample != null)
                try
                {
                    var bg = sample.resolvedStyle.backgroundColor;
                    if (bg.a > 0.02f) line = bg;
                    else { var b = sample.resolvedStyle.borderTopColor; if (b.a > 0.02f) line = b; }
                }
                catch (Exception) { }

            var section = new VisualElement { name = SectionName };
            section.pickingMode = PickingMode.Ignore;
            section.style.flexShrink = new StyleFloat(0f);
            // Sütun çocuklarını esnetmiyor (sürüm 26'da bölüm 12 px'e çöktü): sütunun tam genişliği.
            try { section.style.alignSelf = new StyleEnum<Align>(Align.Stretch); } catch (Exception) { }
            section.style.width = new StyleLength(Length.Percent(100f));
            try { section.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }

            var divider = new VisualElement();
            divider.pickingMode = PickingMode.Ignore;
            divider.style.height = new StyleLength(1f);
            divider.style.marginTop = new StyleLength(wide ? 12f : 8f);
            divider.style.backgroundColor = new StyleColor(line);
            divider.style.flexShrink = new StyleFloat(0f);
            section.Add(divider);

            var frame = Row();
            frame.style.marginTop = new StyleLength(wide ? 13f : 8f);
            if (wide) frame.style.height = new StyleLength(40f);
            else try { frame.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            try { frame.style.alignItems = new StyleEnum<Align>(Align.FlexStart); } catch (Exception) { }
            section.Add(frame);

            int level = SeasonLevel(info.Apps, info.Rating, info.Expected);
            var left = Half(wide, 0f);
            left.Add(GameLabel("Season Form", title, null));
            left.Add(GameLabel(level == int.MinValue ? "Too few games" : LevelText[level + 4], value, null));
            var stepper = Row();
            stepper.style.marginTop = new StyleLength(1f);
            int filled = level == int.MinValue ? 0 : Math.Abs(level);
            Color fill = level == int.MinValue ? empty : LevelColor[level + 4];
            for (int i = 0; i < 4; i++)
            {
                var seg = new VisualElement();
                seg.pickingMode = PickingMode.Ignore;
                seg.style.width = new StyleLength(10f); seg.style.height = new StyleLength(4f);
                seg.style.marginRight = new StyleLength(3f);
                seg.style.flexShrink = new StyleFloat(0f);
                var rr = new StyleLength(segRadius);
                seg.style.borderTopLeftRadius = rr; seg.style.borderTopRightRadius = rr; seg.style.borderBottomLeftRadius = rr; seg.style.borderBottomRightRadius = rr;
                seg.style.backgroundColor = new StyleColor(i < filled ? fill : empty);
                stepper.Add(seg);
            }
            left.Add(stepper);
            frame.Add(left);

            var right = Half(wide, 12f);
            right.Add(GameLabel("League Rating", title, null));
            var nums = Row();
            nums.Add(GameLabel(info.Rating == null ? "–" : FormattableString.Invariant($"{info.Rating:0.00}"), value, null));
            string extra = info.Expected != null && info.Apps > 0
                ? FormattableString.Invariant($"exp. {info.Expected:0.00} · {info.Apps} apps")
                : $"{info.Apps} apps";
            var more = GameLabel(extra, title, null);
            more.style.marginLeft = new StyleLength(6f);
            nums.Add(more);
            right.Add(nums);
            frame.Add(right);
            return section;
        }

        private static VisualElement Row()
        {
            var row = new VisualElement();
            row.pickingMode = PickingMode.Ignore;
            try { row.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); } catch (Exception) { }
            try { row.style.alignItems = new StyleEnum<Align>(Align.Center); } catch (Exception) { }
            row.style.flexShrink = new StyleFloat(0f);
            return row;
        }

        /// <summary>Geniş: ayak bölümü gibi yan yana iki eşit yarım (aralık 12). Dar: alt alta (aralık 8).</summary>
        private static VisualElement Half(bool wide, float gap)
        {
            var half = new VisualElement();
            half.pickingMode = PickingMode.Ignore;
            if (wide) { half.style.flexGrow = new StyleFloat(1f); half.style.flexBasis = new StyleLength(0f); half.style.marginLeft = new StyleLength(gap); }
            else if (gap > 0) half.style.marginTop = new StyleLength(8f);
            half.style.flexShrink = new StyleFloat(0f);
            try { half.style.flexDirection = new StyleEnum<FlexDirection>(FlexDirection.Column); } catch (Exception) { }
            return half;
        }

        /// <summary>Oyunun yazısıyla aynı yazı tipi, boyut, kalınlık ve renk (renk verilmezse örneğin kendi rengi).</summary>
        private static Label GameLabel(string text, TextElement like, Color? color)
        {
            var label = new Label(text);
            label.enableRichText = false;
            label.pickingMode = PickingMode.Ignore;
            float size = 13f; Color c = new Color(0.92f, 0.93f, 0.95f, 1f);
            if (like != null)
            {
                try { var s = like.resolvedStyle.fontSize; if (s >= 9 && s <= 24) size = s; } catch (Exception) { }
                try { var lc = like.resolvedStyle.color; if (lc.a > 0.3f) c = lc; } catch (Exception) { }
                try
                {
                    var font = like.resolvedStyle.unityFontDefinition;
                    if (font.fontAsset != null || font.font != null) label.style.unityFontDefinition = new StyleFontDefinition(font);
                }
                catch (Exception) { }
                try { label.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(like.resolvedStyle.unityFontStyleAndWeight); } catch (Exception) { }
                try { label.style.letterSpacing = new StyleLength(like.resolvedStyle.letterSpacing); } catch (Exception) { }
            }
            label.style.fontSize = new StyleLength(size);
            label.style.color = new StyleColor(color ?? c);
            label.style.marginLeft = new StyleLength(0f); label.style.marginRight = new StyleLength(0f);
            label.style.marginTop = new StyleLength(0f); label.style.marginBottom = new StyleLength(0f);
            label.style.paddingLeft = new StyleLength(0f); label.style.paddingRight = new StyleLength(0f);
            label.style.paddingTop = new StyleLength(0f); label.style.paddingBottom = new StyleLength(0f);
            label.style.flexShrink = new StyleFloat(1f);
            return label;
        }

        // ── Yardımcılar ─────────────────────────────────────────────────

        /// <summary>
        /// Ada göre arama, şablon çerçevelerinin içi dahil (hierarchy; profil başlığı contentContainer'dan görünmez). Yalnızca
        /// display:none dallara inilmez (visibility:hidden bir kabın çocukları görünür olabilir).
        /// </summary>
        private static VisualElement FindDeep(VisualElement root, string name, int max)
        {
            foreach (var e in Descendants(root, max)) if (e.name == name) return e;
            return null;
        }

        private static IEnumerable<VisualElement> Descendants(VisualElement root, int max)
        {
            var stack = new Stack<VisualElement>();
            stack.Push(root);
            int visited = 0;
            while (stack.Count > 0 && visited++ < max)
            {
                var e = stack.Pop();
                yield return e;
                bool none;
                try { none = e.resolvedStyle.display == DisplayStyle.None; } catch (Exception) { none = true; }
                if (none) continue;
                int count = e.hierarchy.childCount;
                for (int i = count - 1; i >= 0; i--) { var c = e.hierarchy.ElementAt(i); if (c != null) stack.Push(c); }
            }
        }

        /// <summary>Aynı oyun nesnesi mi (IL2CPP sarmalayıcıları her erişimde yeni olabilir: işaretçiyle karşılaştır).</summary>
        private static bool Same(VisualElement a, VisualElement b) => a != null && b != null && a.Pointer == b.Pointer;

        private static bool IsInside(VisualElement e, VisualElement ancestor)
        {
            for (int i = 0; i < 120 && e != null; i++, e = e.parent) if (Same(e, ancestor)) return true;
            return false;
        }

        private static UIDocument _mainDoc;

        /// <summary>Oyunun ana UIDocument'inin kökü (bulunan belge önbellekte; yok olunca yeniden aranır).</summary>
        private static VisualElement MainRoot()
        {
            try { if (_mainDoc != null && _mainDoc.isActiveAndEnabled) return _mainDoc.rootVisualElement; }
            catch (Exception) { }
            _mainDoc = null;
            foreach (var o in UnityEngine.Object.FindObjectsOfType(Il2CppType.Of<UIDocument>()))
            {
                var doc = o.TryCast<UIDocument>();
                if (doc != null && doc.isActiveAndEnabled && doc.gameObject != null && doc.gameObject.name == "MainUIDocument") { _mainDoc = doc; return doc.rootVisualElement; }
            }
            return null;
        }

        /// <summary>Görünür dallarda ada göre arama (gizli dalların içine inilmez).</summary>
        private static VisualElement FindByName(VisualElement root, string name, int max)
        {
            var stack = new Stack<VisualElement>();
            stack.Push(root);
            int visited = 0;
            while (stack.Count > 0 && visited++ < max)
            {
                var e = stack.Pop();
                if (e.name == name) return Shown(e) ? e : null;
                if (!Shown(e)) continue;
                for (int i = e.childCount - 1; i >= 0; i--) stack.Push(e.ElementAt(i));
            }
            return null;
        }

        private static bool Shown(VisualElement e)
        {
            try { return e.resolvedStyle.display == DisplayStyle.Flex && e.resolvedStyle.visibility == Visibility.Visible; }
            catch (Exception) { return false; }
        }

        private static string TypeName(VisualElement e)
        {
            try { return e.GetIl2CppType().Name; } catch (Exception) { return ""; }
        }

        /// <summary>Önceki sürümden kalan kendi öğelerimiz (yeniden yüklemede kaldırılamadıysa; eski büyük kutu dahil).</summary>
        private static void RemoveStray(VisualElement parent, string name)
        {
            for (int i = parent.childCount - 1; i >= 0; i--)
            {
                var c = parent.ElementAt(i);
                if (c.name == name) c.RemoveFromHierarchy();
            }
        }

        private static string StripTags(string s) => s == null ? null : Regex.Replace(s, "<[^>]+>", "").Trim();

        /// <summary>
        /// Ekrandaki oyuncunun kimliği: bağlama ağacında "PlayerReportHeaderRemapper*" düğümünün "objectID" çocuğu. Birden fazla ekran
        /// düğümü varsa (geçmiş ekranlar) isim satırındaki adla ("B. Saka") eşleşen seçilir; eşleşme yoksa hiçbiri.
        /// </summary>
        private uint ViewedPlayerUid(string shownName)
        {
            var bindings = GameReader.TryGetBindings();
            var root = bindings?.m_root;
            if (root == null) return 0;
            var found = new List<uint>();
            var stack = new Stack<(Bindings.Node n, int depth)>();
            for (var top = root.FirstChild; top != null; top = top.NextSibling) stack.Push((top, 1));
            int visited = 0;
            while (stack.Count > 0 && visited++ < 6000)
            {
                var (n, depth) = stack.Pop();
                string name = n.Name;
                if (name == "DynamicAbilityMod") continue;
                if (name != null && name.StartsWith("PlayerReportHeaderRemapper", StringComparison.Ordinal))
                {
                    for (var c = n.FirstChild; c != null; c = c.NextSibling)
                        if (c.Name == "objectID" && uint.TryParse(c.Value?.AsString(), NumberStyles.None, CultureInfo.InvariantCulture, out var u) && u != 0 && !found.Contains(u))
                            found.Add(u);
                    continue;
                }
                if (depth >= 7) continue;
                for (var c = n.FirstChild; c != null; c = c.NextSibling) stack.Push((c, depth + 1));
            }
            if (found.Count == 1) return found[0];
            if (found.Count == 0 || string.IsNullOrEmpty(shownName)) return 0;
            string surname = shownName.Contains('.') ? shownName.Substring(shownName.IndexOf('.') + 1).Trim() : shownName;
            var match = found.Where(u => _profileIndex.TryGetValue(u, out var i) && i.Name != null && i.Name.EndsWith(surname, StringComparison.Ordinal)).ToList();
            return match.Count == 1 ? match[0] : 0;
        }
    }
}
