// UI Toolkit host, theme/font lookup, IL2CPP click handlers and the error policy are adapted from
// Season Review's ReportPanel.cs (MIT, https://github.com/fk4pl/fm27-season-review). See THIRD-PARTY-SeasonReview-LICENSE.txt.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using Il2CppInterop.Runtime;
using UnityEngine;
using UnityEngine.UIElements;

namespace DynamicAbility
{
    /// <summary>
    /// Oyun içi arayüz: güncellemeden sonra köşede birkaç saniyelik bildirim, kısayolla (ya da bildirimdeki
    /// "Göster" ile) açılan panel. Yalnızca kendi nesnelerini oluşturur/siler; oyunun hiçbir arayüz öğesini
    /// değiştirmez. İlk beklenmedik hatada bu oturum için kapanır, güncellemeler bundan etkilenmez.
    /// </summary>
    internal sealed class GamePanel
    {
        private const int VkEscape = 0x1B;
        private const string OwnName = "DynamicAbilityPanel";
        private const string ThemeSourceName = "HighlightingLayerSettings";
        private const double ToastSeconds = 10;

        private static readonly Color BoxBg = new Color(0.07f, 0.08f, 0.10f, 1f); // tam opak (oyunda arkası seçiliyordu)
        private static readonly Color TitleBg = new Color(0.12f, 0.24f, 0.20f, 1f);
        private static readonly Color TileBg = new Color(0.12f, 0.14f, 0.19f, 1f);
        private static readonly Color TabBg = new Color(0.14f, 0.16f, 0.21f, 1f);
        private static readonly Color TabActiveBg = new Color(0.18f, 0.45f, 0.36f, 1f);
        private static readonly Color CloseBg = new Color(0.58f, 0.17f, 0.17f, 1f);
        private static readonly Color HeadRowBg = new Color(0.17f, 0.20f, 0.27f, 1f);
        private static readonly Color AltRowBg = new Color(0.10f, 0.115f, 0.145f, 1f);
        private static readonly Color OwnRowBg = new Color(0.13f, 0.22f, 0.17f, 1f);
        private static readonly Color TextColor = new Color(0.93f, 0.93f, 0.93f, 1f);
        private static readonly Color DimColor = new Color(0.66f, 0.70f, 0.76f, 1f);
        private static readonly Color AccentColor = new Color(0.55f, 0.90f, 0.72f, 1f);
        private static readonly Color NoticeColor = new Color(1f, 0.80f, 0.45f, 1f);

        private Hotkey _hotkey;
        private string _hotkeyParsedFrom;
        private bool _disabled, _open, _toastShown, _escWasDown;
        public bool IsOpen => _open;
        private readonly Stopwatch _toastClock = new Stopwatch();

        private GameObject _object;
        private PanelSettings _settings;
        private VisualElement _root, _box, _body, _toast;
        private readonly List<Button> _tabButtons = new List<Button>();
        private readonly List<Il2CppSystem.Action> _handlers = new List<Il2CppSystem.Action>();
        private readonly List<Il2CppSystem.Action> _toastHandlers = new List<Il2CppSystem.Action>();
        private List<Il2CppSystem.Action> _previousHandlers = new List<Il2CppSystem.Action>();
        // Çoklu lig: her ligin son paneli ayrı tutulur; üstteki lig düğmeleriyle seçilir.
        private readonly Dictionary<string, PanelData> _leagues = new Dictionary<string, PanelData>();
        private readonly List<string> _leagueOrder = new List<string>();
        private string _selected;
        private bool _userChoseLeague;
        private PanelData _single; // ligsiz içerik (eski düzen / mesaj)
        private PanelData _data => _selected != null && _leagues.TryGetValue(_selected, out var d) ? d : _single;

        private bool _stylesProbed, _rows, _wrap, _clip, _flexWrap, _fontSearched, _haveFont, _loggedHost;
        private StyleEnum<Overflow> _hidden;
        private StyleEnum<FlexDirection> _rowDirection;
        private StyleEnum<WhiteSpace> _wrapNormal;
        private StyleEnum<Wrap> _wrapRows;
        private FontDefinition _font;

        /// <summary>Bir ligin (ya da ligsiz) son içeriği: panel açılınca seçili lig gösterilir.</summary>
        public void SetData(PanelData data, bool showToast)
        {
            Guarded("data", () =>
            {
                if (data == null) return;
                DataVersion++;
                string key = data.League;
                bool rerender;
                if (key == null) { _single = data; rerender = _selected == null; }
                else
                {
                    bool added = !_leagues.ContainsKey(key);
                    _leagues[key] = data;
                    if (added)
                    {
                        if (data.OwnLeague) _leagueOrder.Insert(0, key); // kendi ligin başta
                        else _leagueOrder.Add(key);
                    }
                    if (_selected == null || (!_userChoseLeague && data.OwnLeague && _selected != key)) { _selected = key; _tabIndex = 0; }
                    rerender = added || _selected == key;
                }
                if (_open) { if (rerender) Render(keepTab: true); }
                else if (showToast && Plugin.ShowToast.Value && !string.IsNullOrEmpty(data.Toast)) ShowToast(data.Toast, withShow: true);
            });
        }

        /// <summary>Döngü sonu özeti: köşede "Göster" düğmeli bildirim.</summary>
        // Yönetim uygulamasına (canlı durum): son bildirim, kilit ekranı metni, takvim satırı.
        public string LastMessage { get; private set; }
        public DateTime LastMessageAt { get; private set; }
        public string BusyText => _busy != null ? _busyText?.text : null;
        public string Schedule => _schedule;

        // important: güvenlik uyarıları (oyun sürümü, yedek alınamadı, kayıt geri alındı…) bildirimler kapalıyken de gösterilir
        // (denetim 05.12.2026: "Bildirimler" kapatılınca bunlar da kayboluyordu; ayar yalnızca güncelleme özetleri için).
        public void ShowSummaryToast(string text, bool important = false)
        {
            LastMessage = text; LastMessageAt = DateTime.Now;
            if (_open && CompactSource != null) { ShowMessage(StripPrefix(text)); return; }
            if (!Plugin.ShowToast.Value && !important) return;
            Guarded("toast", () => { if (!_open) ShowToast(text, withShow: true); });
        }

        private string _status;

        public bool HasData => _data != null;

        public bool HasLeague(string key) => key != null && _leagues.ContainsKey(key);

        /// <summary>Portaldaki FMDY sayfası için: liglerin panelleri (kendi ligin başta) ve her değişiklikte artan sayaç.</summary>
        public List<PanelData> LeaguePanels()
        {
            var list = new List<PanelData>();
            foreach (var k in _leagueOrder) if (_leagues.TryGetValue(k, out var d)) list.Add(d);
            return list;
        }

        public int DataVersion { get; private set; }

        /// <summary>Bütün lig panellerini siler (kariyer değişti ya da kayıt geri alındı: başka kariyerin tabloları görünmesin).</summary>
        public void ClearLeagues()
        {
            Guarded("clear", () =>
            {
                _leagues.Clear(); _leagueOrder.Clear(); _selected = null; _userChoseLeague = false; _single = null; DataVersion++;
                _schedule = null; // 07.12.2026: yeni kariyerde önceki kariyerin "Son/Sıradaki güncelleme"si görünüyordu
                if (_open) Close();
            });
        }

        private void SelectLeague(string key)
        {
            if (!_leagues.ContainsKey(key)) return;
            _userChoseLeague = true;
            _selected = key;
            _tabIndex = 0;
            Render(keepTab: false);
        }

        /// <summary>Güncelleme yokken panelde gösterilecek durum (ör. sıradaki otomatik güncelleme tarihi).</summary>
        public void SetStatus(string text) => _status = text;

        // Kullanıcı (Kasım 2026): "en son güncelleme hangi ay yapıldı yazsa süper olur, Ctrl+F9'da haberim olur" -> başlığın altında.
        private string _schedule;
        public void SetSchedule(string text)
        {
            _schedule = text;
            Guarded("schedule", () => { if (_open) Render(keepTab: true); });
        }

        /// <summary>Köşede kısa bir mesaj (ör. "okunuyor...", uyarılar). Panel açıksa gösterilmez.</summary>
        public void Notify(string text, bool important = false)
        {
            LastMessage = text; LastMessageAt = DateTime.Now;
            // Ctrl+F9 kutusu açıksa mesaj kutunun içinde (denetim 04.12.2026: "Update now" sonucu kayboluyordu).
            if (_open && CompactSource != null) { ShowMessage(StripPrefix(text)); return; }
            if (!Plugin.ShowToast.Value && !important) return;
            Guarded("notify", () => { if (_busy != null) _busyText.text = StripPrefix(text) ?? ""; else if (!_open) ShowToast(text, withShow: false); });
        }

        /// <summary>Her karede çağrılır.</summary>
        public void Tick()
        {
            if (_disabled) return;
            try
            {
                ParseHotkey();
                if (_busyDoneAt >= 0 && BusySeconds - _busyDoneAt > 1.5) HideBusy(); // "Done" görüldü, kilit kalkar
                if (_toastShown && _toastClock.Elapsed.TotalSeconds > ToastSeconds) Guarded("toast", () => HideToast());
                if (_hotkey != null && _hotkey.PressedThisFrame())
                {
                    if (_open) Guarded("close", Close);
                    else if (_busy == null) Guarded("open", Open); // güncelleme sürerken panel açılmaz
                    return;
                }
                if (!_open) return;
                // Ctrl+F9 kutusu açıkken durum canlı (denetim 04.12.2026: açılış anının fotoğrafıydı); yalnızca içerik değişince çizilir.
                if (CompactSource != null && _compactClock.Elapsed.TotalSeconds > 1)
                {
                    _compactClock.Restart();
                    Guarded("render", () => { if (CompactSignature(CompactSource()) != _compactSig) Render(); });
                }
                var escDown = IsDown(VkEscape) && GameHasFocus();
                if (escDown && !_escWasDown) Guarded("close", Close);
                _escWasDown = escDown;
            }
            catch (Exception e) { Disable("keys", e); }
        }

        private void ParseHotkey()
        {
            var text = Plugin.PanelHotkey.Value;
            if (text == _hotkeyParsedFrom) return;
            _hotkeyParsedFrom = text;
            if (!Hotkey.TryParse(text, out _hotkey))
            {
                Plugin.L.LogWarning($"Geçersiz panel kısayolu '{text}', Ctrl+F9 kullanılıyor.");
                Hotkey.TryParse("Ctrl+F9", out _hotkey);
            }
            Plugin.L.LogInfo($"Panel kısayolu: {_hotkey}");
        }

        // ── Aç / kapat ─────────────────────────────────────────────────────

        private void Open()
        {
            HideToast(teardownIfIdle: false);
            EnsureHost();
            _open = true;
            _compactMessage = null;
            _escWasDown = true; // açarken basılı Esc önce bırakılmalı
            Render();
        }

        private void Close()
        {
            _open = false;
            if (_box != null) { try { _box.RemoveFromHierarchy(); } catch (Exception) { } }
            _box = null;
            _body = null;
            _tabButtons.Clear();
            _handlers.Clear();
            if (!_toastShown && _busy == null) Teardown();
        }

        private void ShowToast(string text, bool withShow)
        {
            HideToast(teardownIfIdle: false); // eski bildirim gider; alan silinmez (yenisi hemen eklenecek)
            EnsureHost();
            _toastHandlers.Clear();

            // Oyun görünümü (kullanıcı, 04.12.2026: "güncelleme bildirim ekranı falan hâlâ eski arayüz"): Ctrl+F9 kutusuyla aynı kart.
            _toast = new VisualElement { name = OwnName + "Toast" };
            _toast.pickingMode = PickingMode.Position;
            var s = _toast.style;
            // Konum yalnızca kenar boşluklarıyla (StyleEnum<Position> oyunun derlemesinde olmayabilir): sağ alt köşe.
            s.width = new StyleLength(440f);
            s.flexShrink = new StyleFloat(0f);
            s.marginLeft = new StyleLength(StyleKeyword.Auto);
            s.marginTop = new StyleLength(StyleKeyword.Auto);
            s.marginRight = new StyleLength(28f);
            s.marginBottom = new StyleLength(28f);
            s.backgroundColor = new StyleColor(GmBg);
            Radius(_toast, 8f);
            Border(_toast, 1f, GmLine);
            s.borderLeftWidth = new StyleFloat(3f);
            s.borderLeftColor = new StyleColor(GmAccent);
            if (_clip) s.overflow = _hidden;
            Pad(_toast, 16f, 12f);

            var head = Heading("FMDY · DYNAMIC ABILITY");
            head.style.color = new StyleColor(GmText);
            _toast.Add(head);
            _toast.Add(Text(StripPrefix(text), 14.5f, GmText));
            if (withShow && Plugin.InGameDisplay.Value)
                _toast.Add(Spaced(Text("League tables and player pages: Portal › FMDY tab.", 12.5f, GmDim), 6f, 0f));

            var actions = new VisualElement();
            if (_rows) actions.style.flexDirection = _rowDirection;
            actions.style.marginTop = new StyleLength(12f);
            if (withShow)
            {
                var show = ToastPill("FMDY (" + (_hotkey?.ToString() ?? "Ctrl+F9") + ")", GmAccent, () => Open());
                show.style.marginRight = new StyleLength(8f);
                actions.Add(show);
            }
            actions.Add(ToastPill("Dismiss", GmGhost, () => { HideToast(); if (!_open && _busy == null) Teardown(); }));
            _toast.Add(actions);
            _root.Add(_toast);
            _toastShown = true;
            _toastClock.Restart();
        }

        /// <summary>Kart başlığı zaten "FMDY" diyor: mesajın başındaki "FMDY: " tekrar edilmez.</summary>
        private static string StripPrefix(string text) =>
            text != null && text.StartsWith("FMDY: ", StringComparison.Ordinal) ? text.Substring(6) : text;

        private Button ToastPill(string text, Color background, Action onClick)
        {
            var b = MakeButton(text, background, onClick, _toastHandlers);
            b.style.fontSize = new StyleLength(13.5f);
            b.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
            Border(b, 0f, Clear);
            Radius(b, 14f);
            Pad(b, 16f, 5f);
            b.style.marginLeft = new StyleLength(0f);
            return b;
        }

        private void HideToast(bool teardownIfIdle = true)
        {
            if (_toast != null) { try { _toast.RemoveFromHierarchy(); } catch (Exception) { } }
            _toast = null;
            _toastShown = false;
            _toastClock.Reset();
            if (teardownIfIdle && !_open && _object != null && _box == null && _busy == null) Teardown(); // kilit ekranı açıkken silinmez
        }

        // ── Güncelleme kilidi (kullanıcı, 30.11.2026: "güncelleme bitene kadar ilerlemeye izin verme") ──────────
        // Ekranın tamamını kaplayan yarı saydam katman: oyunun düğmelerine tıklanamaz (Devam/tatil). İlerleme metni ve İptal.
        private VisualElement _busy;
        private Label _busyText;
        private readonly List<Il2CppSystem.Action> _busyHandlers = new List<Il2CppSystem.Action>();
        private readonly Stopwatch _busyClock = new Stopwatch();

        public bool BusyShown => _busy != null;
        public double BusySeconds => _busyClock.Elapsed.TotalSeconds;

        private const float BusyTrackWidth = 520f;
        private VisualElement _busyFill, _busyCancel;
        private Label _busyPercent, _busySub, _busyHint;
        private double _busyProgress, _busyDoneAt = -1;

        /// <summary>Kilit ekranı "bitti" gösteriyor (kısa süre sonra kendiliğinden kalkar).</summary>
        public bool BusyFinishing => _busyDoneAt >= 0;

        /// <summary>Çubuğu 0..1 arasına ayarlar; geri gitmez (okuma sürdükçe istek sayısı artınca oran düşebilir).</summary>
        public void SetBusyProgress(double p)
        {
            if (_busy == null || _busyFill == null) return;
            Guarded("busy", () =>
            {
                p = Math.Max(_busyProgress, Math.Min(1.0, Math.Max(0.0, p)));
                _busyProgress = p;
                _busyFill.style.width = new StyleLength((float)(BusyTrackWidth * p));
                _busyPercent.text = $"{(int)Math.Floor(p * 100)}%";
            });
        }

        /// <summary>Güncelleme bitti: çubuk %100 ve yeşil, "Done"; 1,5 sn sonra kilit kalkar.</summary>
        public void CompleteBusy(string text)
        {
            if (_busy == null) return;
            SetBusyProgress(1.0);
            Guarded("busy", () =>
            {
                _busyFill.style.backgroundColor = new StyleColor(GmOn);
                _busySub.text = "UPDATE DONE";
                _busyText.text = StripPrefix(text) ?? "";
                _busyHint.text = "You can continue now.";
                _busyCancel.style.display = new StyleEnum<DisplayStyle>(DisplayStyle.None);
                _busyDoneAt = BusySeconds;
            });
        }

        public void ShowBusy(string text, Action onCancel)
        {
            Guarded("busy", () =>
            {
                if (_busy != null) { _busyText.text = StripPrefix(text) ?? ""; return; }
                if (_open) Close();
                HideToast(teardownIfIdle: false);
                EnsureHost();
                _busyHandlers.Clear();
                _busy = new VisualElement { name = OwnName + "Busy" };
                _busy.pickingMode = PickingMode.Position; // tıklamaları yutar
                var s = _busy.style;
                // Yüzdeyle boyut bu ortamda güvenilir değil: 1920×1080 ölçeğinin iki katı, sol üstten taşırılarak bütün ekran.
                s.width = new StyleLength(3840f);
                s.height = new StyleLength(2160f);
                s.marginLeft = new StyleLength(-960f);
                s.marginTop = new StyleLength(-540f);
                s.flexShrink = new StyleFloat(0f);
                s.backgroundColor = new StyleColor(new Color(0.02f, 0.02f, 0.04f, 0.72f));
                // Oyun görünümü (kullanıcı, 04.12.2026): Ctrl+F9 kutusuyla aynı kart, başlık şeridi, hap düğme.
                var box = new VisualElement();
                box.style.width = new StyleLength(640f);
                box.style.marginLeft = new StyleLength(StyleKeyword.Auto);
                box.style.marginRight = new StyleLength(StyleKeyword.Auto);
                box.style.marginTop = new StyleLength(StyleKeyword.Auto);
                box.style.marginBottom = new StyleLength(StyleKeyword.Auto);
                box.style.backgroundColor = new StyleColor(GmBg);
                Radius(box, 8f);
                Border(box, 1f, GmLine);
                if (_clip) box.style.overflow = _hidden;

                var bar = new VisualElement();
                bar.style.backgroundColor = new StyleColor(GmHead);
                bar.style.borderBottomWidth = new StyleFloat(1f);
                bar.style.borderBottomColor = new StyleColor(GmLine);
                Pad(bar, 20f, 12f);
                var title = Text("FMDY", 22f, GmText, wrap: false);
                title.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
                title.style.letterSpacing = new StyleLength(1.5f);
                bar.Add(title);
                _busySub = Text("UPDATING PLAYER FORM", 11f, GmDim, wrap: false);
                bar.Add(_busySub);
                box.Add(bar);

                var body = new VisualElement();
                Pad(body, 20f, 16f);
                _busyText = Text(StripPrefix(text), 15.5f, GmText);
                body.Add(_busyText);

                // Yüzde çubuğu (kullanıcı, 04.12.2026: "yüzde dolunca güncelleme bitmiş olsun"). Genişlik piksel: yüzde genişlik bu
                // ortamda güvenilir değil.
                var progress = new VisualElement();
                if (_rows) { progress.style.flexDirection = _rowDirection; progress.style.alignItems = new StyleEnum<Align>(Align.Center); }
                progress.style.marginTop = new StyleLength(14f);
                var track = new VisualElement();
                track.style.width = new StyleLength(BusyTrackWidth);
                track.style.height = new StyleLength(10f);
                track.style.flexShrink = new StyleFloat(0f);
                track.style.backgroundColor = new StyleColor(new Color(1f, 1f, 1f, 0.10f));
                Radius(track, 5f);
                if (_clip) track.style.overflow = _hidden;
                _busyFill = new VisualElement();
                _busyFill.style.width = new StyleLength(0f);
                _busyFill.style.height = new StyleLength(10f);
                _busyFill.style.backgroundColor = new StyleColor(GmAccent);
                Radius(_busyFill, 5f);
                track.Add(_busyFill);
                progress.Add(track);
                _busyPercent = Text("0%", 18f, GmText, wrap: false);
                _busyPercent.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
                _busyPercent.style.marginLeft = new StyleLength(14f);
                progress.Add(_busyPercent);
                body.Add(progress);
                _busyProgress = 0;
                _busyHint = Spaced(Text("The game is paused until the bar is full (usually 2–3 minutes). Please wait. If you cancel, the update starts again on the next free day.", 13f, GmDim), 12f, 14f);
                body.Add(_busyHint);
                var cancel = MakeButton("Cancel", GmGhost, () => onCancel?.Invoke(), _busyHandlers);
                _busyCancel = cancel;
                cancel.style.fontSize = new StyleLength(14f);
                cancel.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
                Border(cancel, 0f, Clear);
                Radius(cancel, 15f);
                Pad(cancel, 22f, 6f);
                cancel.style.marginLeft = new StyleLength(0f);
                cancel.style.alignSelf = new StyleEnum<Align>(Align.FlexStart);
                body.Add(cancel);
                box.Add(body);
                _busy.Add(box);
                _root.Add(_busy);
                _busyClock.Restart();
            });
        }

        public void HideBusy()
        {
            if (_busy == null) return;
            Guarded("busy", () =>
            {
                try { _busy.RemoveFromHierarchy(); } catch (Exception) { }
                _busy = null;
                _busyText = null;
                _busyFill = null; _busyCancel = null; _busyPercent = null; _busySub = null; _busyHint = null;
                _busyProgress = 0; _busyDoneAt = -1;
                _busyClock.Reset();
                if (!_open && !_toastShown) Teardown();
            });
        }

        /// <summary>Yeniden yüklemede: panel ve bildirim kaldırılır.</summary>
        public void Shutdown()
        {
            _open = false;
            try { Teardown(); } catch (Exception) { }
        }

        private void Teardown()
        {
            try { if (_object != null) UnityEngine.Object.Destroy(_object); }
            catch (Exception e) { Plugin.L.LogWarning("Panel: nesnesi silinemedi: " + e.Message); }
            try { if (_settings != null) UnityEngine.Object.Destroy(_settings); }
            catch (Exception e) { Plugin.L.LogWarning("Panel: ayarları silinemedi: " + e.Message); }
            _object = null; _settings = null; _root = null; _box = null; _body = null; _toast = null; _busy = null; _busyText = null;
            _toastShown = false;
            _tabButtons.Clear();
            _handlers.Clear();
            _toastHandlers.Clear();
        }

        // ── Güvenlik ───────────────────────────────────────────────────────

        private void Guarded(string what, Action action)
        {
            if (_disabled) return;
            try { action(); }
            catch (Exception e) { Disable(what, e); }
        }

        private void Disable(string what, Exception e)
        {
            if (_disabled) return;
            _disabled = true;
            _open = false;
            Plugin.L.LogWarning($"Oyun içi panel bu oturum için kapatıldı ({what}): {e.GetType().Name}: {e.Message}. Güncellemeler etkilenmez; özet dosyaları yazılmaya devam eder.");
            Teardown();
        }

        // ── Kendi PanelSettings / GameObject / UIDocument'imiz ────────────

        private void EnsureHost()
        {
            if (_object != null && _root != null) return;

            var gameSettings = Resources.FindObjectsOfTypeAll(Il2CppType.Of<PanelSettings>())
                .Select(o => o.TryCast<PanelSettings>())
                .Where(p => p != null && !p.name.StartsWith(OwnName, StringComparison.Ordinal)).ToList();
            var themeSource = gameSettings.FirstOrDefault(p => p.name == ThemeSourceName && p.themeStyleSheet != null)
                              ?? gameSettings.FirstOrDefault(p => p.themeStyleSheet != null);
            float highestOrder = gameSettings.Count > 0 ? gameSettings.Max(p => p.sortingOrder) : 0f;

            if (!_fontSearched) FindGameFont();
            if (!_stylesProbed) ProbeStyles();

            PanelSettings settings;
            float documentOrder = 0f;
            string how;
            try
            {
                var own = ScriptableObject.CreateInstance(Il2CppType.Of<PanelSettings>()).Cast<PanelSettings>();
                _settings = own;
                own.name = OwnName + "Settings";
                own.hideFlags = HideFlags.HideAndDontSave;
                if (themeSource != null)
                {
                    own.themeStyleSheet = themeSource.themeStyleSheet;
                    own.textSettings = themeSource.textSettings;
                }
                own.scaleMode = PanelScaleMode.ScaleWithScreenSize;
                own.referenceResolution = new Vector2Int(1920, 1080);
                own.screenMatchMode = PanelScreenMatchMode.MatchWidthOrHeight;
                own.match = 0.5f;
                own.sortingOrder = highestOrder + 100f;
                settings = own;
                how = $"kendi panel ayarları (sıra {own.sortingOrder}), tema '{(themeSource != null ? themeSource.name : "yok")}'";
            }
            catch (Exception e)
            {
                try { if (_settings != null) UnityEngine.Object.Destroy(_settings); } catch (Exception) { }
                _settings = null;
                settings = themeSource ?? throw new InvalidOperationException("panel ayarı yok: " + e.Message);
                documentOrder = 10000f;
                how = $"oyunun panel ayarları '{settings.name}' paylaşılıyor ({e.Message})";
            }

            _object = new GameObject(OwnName);
            _object.SetActive(false);
            UnityEngine.Object.DontDestroyOnLoad(_object);
            var document = _object.AddComponent(Il2CppType.Of<UIDocument>()).Cast<UIDocument>();
            document.panelSettings = settings;
            document.sortingOrder = documentOrder;
            _object.SetActive(true);

            _root = document.rootVisualElement;
            _root.pickingMode = PickingMode.Ignore; // kutuların dışındaki tıklamalar oyuna gider
            _root.style.flexGrow = new StyleFloat(1f);
            _root.style.width = new StyleLength(Length.Percent(100f));
            _root.style.height = new StyleLength(Length.Percent(100f));

            if (!_loggedHost)
            {
                _loggedHost = true;
                Plugin.L.LogInfo($"Panel: {how}; satırlar {(_rows ? "yan yana" : "alt alta")}, kaydırma {(_wrap ? "açık" : "yok")}, oyunun yazı tipi {(_haveFont ? "bulundu" : "bulunamadı")}.");
            }
        }

        private void ProbeStyles()
        {
            _stylesProbed = true;
            var probe = new VisualElement();
            _rows = Try(() => { _rowDirection = new StyleEnum<FlexDirection>(FlexDirection.Row); probe.style.flexDirection = _rowDirection; });
            _wrap = Try(() => { _wrapNormal = new StyleEnum<WhiteSpace>(WhiteSpace.Normal); probe.style.whiteSpace = _wrapNormal; });
            _clip = Try(() => { _hidden = new StyleEnum<Overflow>(Overflow.Hidden); probe.style.overflow = _hidden; });
            _flexWrap = Try(() => { _wrapRows = new StyleEnum<Wrap>(Wrap.Wrap); probe.style.flexWrap = _wrapRows; });
        }

        private static bool Try(Action action)
        {
            try { action(); return true; }
            catch (Exception) { return false; }
        }

        private void FindGameFont()
        {
            _fontSearched = true;
            var queue = new Queue<VisualElement>();
            foreach (var o in UnityEngine.Object.FindObjectsOfType(Il2CppType.Of<UIDocument>()))
            {
                var document = o.TryCast<UIDocument>();
                if (document == null || !document.isActiveAndEnabled || document.gameObject.name.StartsWith(OwnName, StringComparison.Ordinal)) continue;
                var root = document.rootVisualElement;
                if (root != null) queue.Enqueue(root);
            }
            int visited = 0;
            while (queue.Count > 0 && visited < 5000)
            {
                var element = queue.Dequeue();
                visited++;
                var text = element.TryCast<TextElement>();
                if (text != null && !string.IsNullOrWhiteSpace(text.text))
                {
                    var definition = text.resolvedStyle.unityFontDefinition;
                    if (definition.fontAsset != null || definition.font != null)
                    {
                        _font = definition;
                        _haveFont = true;
                        return;
                    }
                }
                int count = element.childCount;
                for (int i = 0; i < count; i++) queue.Enqueue(element.ElementAt(i));
            }
            _fontSearched = false; // henüz görünür yazı yok: sonra yeniden ara
        }

        // ── Çizim ──────────────────────────────────────────────────────────

        private void Render(bool keepTab = false)
        {
            if (_root == null) return;
            int tab = keepTab ? _tabIndex : 0;
            if (_box != null) { try { _box.RemoveFromHierarchy(); } catch (Exception) { } }
            _tabButtons.Clear();
            _previousHandlers = new List<Il2CppSystem.Action>(_handlers); // tıklanan lig düğmesinin olayı çalışırken silinmesin
            _handlers.Clear();

            if (CompactSource != null) { RenderCompact(CompactSource()); return; }

            var data = _data ?? PanelData.Message(PanelDataBuilder.Name,
                "Bu oturumda henüz güncelleme yok. " + (_status ?? $"Bir kariyer yükleyip oyun boştayken {Plugin.HotkeyText.Value} ile güncelleme yapabilirsin."));

            _box = new VisualElement { name = OwnName + "Box" };
            _box.pickingMode = PickingMode.Position;
            var s = _box.style;
            // Ortada; boyut sabit (1920×1080 ölçeğinde) + ekrana sığması için üst sınır. Yüzdeyle verilen yükseklik
            // bu ortamda uygulanmadı (oyunda görüldü: kutu içeriği kadar kaldı), Season Review da sabit boyut kullanıyor.
            s.width = new StyleLength(1500f);
            s.height = new StyleLength(860f);
            s.maxWidth = new StyleLength(Length.Percent(94f));
            s.maxHeight = new StyleLength(Length.Percent(92f));
            s.flexShrink = new StyleFloat(0f);
            s.marginLeft = new StyleLength(StyleKeyword.Auto);
            s.marginRight = new StyleLength(StyleKeyword.Auto);
            s.marginTop = new StyleLength(StyleKeyword.Auto);
            s.marginBottom = new StyleLength(StyleKeyword.Auto);
            s.backgroundColor = new StyleColor(BoxBg);
            if (_clip) s.overflow = _hidden;
            Pad(_box, 16f, 12f);

            // Başlık + Kapat
            var bar = new VisualElement();
            bar.style.backgroundColor = new StyleColor(TitleBg);
            bar.style.flexShrink = new StyleFloat(0f);
            Pad(bar, 12f, 6f);
            if (_rows) bar.style.flexDirection = _rowDirection;
            var title = Text(data.Title, 22f, TextColor);
            title.style.flexGrow = new StyleFloat(1f);
            title.style.flexShrink = new StyleFloat(1f);
            bar.Add(title);
            bar.Add(MakeButton("Kapat (Esc)", CloseBg, Close, _handlers));
            _box.Add(bar);
            if (!string.IsNullOrEmpty(_schedule)) _box.Add(Spaced(Text(_schedule, 16f, AccentColor), 6f, 0f));

            // Lig seçici (birden fazla lig okunduysa).
            if (_leagueOrder.Count > 1)
            {
                VisualElement leagueBar = _rows ? new VisualElement() : new ScrollView(ScrollViewMode.Horizontal);
                if (_rows) leagueBar.style.flexDirection = _rowDirection;
                if (_rows && _flexWrap) leagueBar.style.flexWrap = _wrapRows;
                leagueBar.style.flexShrink = new StyleFloat(0f);
                leagueBar.style.marginTop = new StyleLength(6f);
                foreach (var key in _leagueOrder)
                {
                    string k = key;
                    int cut = k.LastIndexOf(" (", StringComparison.Ordinal);
                    string label = cut > 0 ? k.Substring(0, cut) : k;
                    if (_leagues.TryGetValue(k, out var ld) && ld.OwnLeague) label = "★ " + label;
                    var button = MakeButton(label, k == _selected ? TabActiveBg : TabBg, () => SelectLeague(k), _handlers);
                    button.style.fontSize = new StyleLength(13f);
                    Pad(button, 8f, 3f);
                    button.style.marginRight = new StyleLength(4f);
                    button.style.marginBottom = new StyleLength(4f);
                    leagueBar.Add(button);
                }
                _box.Add(leagueBar);
            }

            if (!string.IsNullOrEmpty(data.Subtitle)) _box.Add(Spaced(Text(data.Subtitle, 15f, DimColor), 6f, 0f));
            if (!string.IsNullOrEmpty(data.Notice)) _box.Add(Spaced(Text(data.Notice, 15f, NoticeColor), 4f, 0f));

            if (data.Tiles.Count > 0)
            {
                var tiles = new VisualElement();
                if (_rows) tiles.style.flexDirection = _rowDirection;
                tiles.style.flexShrink = new StyleFloat(0f);
                tiles.style.marginTop = new StyleLength(8f);
                foreach (var (label, value) in data.Tiles)
                {
                    var tile = new VisualElement();
                    tile.style.backgroundColor = new StyleColor(TileBg);
                    tile.style.marginRight = new StyleLength(8f);
                    tile.style.marginBottom = new StyleLength(4f);
                    tile.style.minWidth = new StyleLength(130f);
                    Pad(tile, 12f, 6f);
                    tile.Add(Text(label, 13f, DimColor));
                    tile.Add(Text(value, 24f, TextColor));
                    tiles.Add(tile);
                }
                _box.Add(tiles);
            }

            if (data.Tabs.Count > 0)
            {
                VisualElement tabBar = _rows ? new VisualElement() : new ScrollView(ScrollViewMode.Horizontal);
                if (_rows) tabBar.style.flexDirection = _rowDirection;
                tabBar.style.flexShrink = new StyleFloat(0f);
                tabBar.style.marginTop = new StyleLength(10f);
                tabBar.style.marginBottom = new StyleLength(6f);
                for (int i = 0; i < data.Tabs.Count; i++)
                {
                    int index = i;
                    var button = MakeButton(data.Tabs[i].Label, TabBg, () => SelectTab(index), _handlers);
                    button.style.marginRight = new StyleLength(4f);
                    _tabButtons.Add(button);
                    tabBar.Add(button);
                }
                _box.Add(tabBar);

                _body = new VisualElement();
                _body.style.flexGrow = new StyleFloat(1f);
                _body.style.flexShrink = new StyleFloat(1f);
                _body.style.flexBasis = new StyleLength(0f);
                _box.Add(_body);
            }

            _root.Add(_box);
            if (data.Tabs.Count > 0) SelectTab(Math.Min(Math.Max(tab, 0), data.Tabs.Count - 1));
        }

        // ── Sade panel (kullanıcı, 04.12.2026: "Ctrl+F9 ile sadece uygulamayı açıp kapama ve bazı ayarlar; geri kalanı portaldaki
        // sekmede") ───────────────────────────────────────────────────────

        internal sealed class CompactModel
        {
            public List<(string label, string value)> Lines = new List<(string, string)>();
            public List<(string label, string hint, bool on, Action toggle)> Toggles = new List<(string, string, bool, Action)>();
            public List<(string label, bool enabled, Action action, bool closeAfter)> Actions = new List<(string, bool, Action, bool)>();
            public string Message, Footer;
            // Lig seçimi (07.12.2026): verilirse SETTINGS yerine LEAGUES bölümü çizilir (iki sütun anahtar).
            public List<(string label, string note, bool on, bool locked, bool warn, Action toggle)> Leagues;
            public string LeaguesHint;
        }

        /// <summary>Verilirse Ctrl+F9 tablolar yerine bu sade paneli çizer (durum, açma/kapama, ayarlar, uygulamayı aç).</summary>
        public Func<CompactModel> CompactSource;

        public void ShowMessage(string text)
        {
            _compactMessage = text;
            Guarded("render", () => { if (_open) Render(); });
        }

        private string _compactMessage, _compactSig;
        private readonly Stopwatch _compactClock = Stopwatch.StartNew();

        private static string CompactSignature(CompactModel m)
        {
            var sb = new System.Text.StringBuilder();
            foreach (var (l, v) in m.Lines) sb.Append(l).Append('=').Append(v).Append('|');
            foreach (var t in m.Toggles) sb.Append(t.label).Append(t.on).Append('|');
            foreach (var a in m.Actions) sb.Append(a.label).Append(a.enabled).Append('|');
            if (m.Leagues != null) foreach (var l in m.Leagues) sb.Append(l.label).Append(l.note).Append(l.on).Append('|');
            sb.Append(m.LeaguesHint).Append('|');
            return sb.Append(m.Message).Append('|').Append(m.Footer).ToString();
        }

        // Oyunun görünümü (kullanıcı, 04.12.2026: "app ve ctrl f9 arayüzlerini oyun arayüzüne eşleyelim"): koyu lacivert zemin,
        // ince beyaz çizgiler, satır bantları, oyunun yazı tipi, büyük harfli kalın başlıklar, oyundaki "Devam" düğmesi gibi
        // mor-pembe ana düğme ve anahtar (switch) görünümlü ayarlar.
        private static readonly Color GmBg = new Color(0.075f, 0.082f, 0.112f, 1f);
        private static readonly Color GmHead = new Color(0.10f, 0.11f, 0.15f, 1f);
        private static readonly Color GmLine = new Color(1f, 1f, 1f, 0.10f);
        private static readonly Color GmBand = new Color(1f, 1f, 1f, 0.035f);
        private static readonly Color GmText = new Color(0.95f, 0.95f, 0.97f, 1f);
        private static readonly Color GmDim = new Color(0.64f, 0.66f, 0.72f, 1f);
        private static readonly Color GmAccent = new Color(0.75f, 0.15f, 0.83f, 1f);   // ~#C026D3
        private static readonly Color GmGhost = new Color(1f, 1f, 1f, 0.08f);
        private static readonly Color GmOn = new Color(0.25f, 0.88f, 0.29f, 1f);       // oyundaki tam yeşil (#3FE04A)
        private static readonly Color GmOff = new Color(1f, 1f, 1f, 0.18f);
        private static readonly Color GmNote = new Color(0.86f, 0.62f, 0.98f, 1f);
        private static readonly Color GmWarn = new Color(1f, 0.42f, 0.42f, 1f);        // oynanabilir olmayan lig uyarısı
        private static readonly Color Clear = new Color(0f, 0f, 0f, 0f);

        private void RenderCompact(CompactModel m)
        {
            _compactSig = CompactSignature(m);
            _box = new VisualElement { name = OwnName + "Box" };
            _box.pickingMode = PickingMode.Position;
            var s = _box.style;
            s.width = new StyleLength(640f);
            s.maxWidth = new StyleLength(Length.Percent(94f));
            s.flexShrink = new StyleFloat(0f);
            s.marginLeft = new StyleLength(StyleKeyword.Auto);
            s.marginRight = new StyleLength(StyleKeyword.Auto);
            s.marginTop = new StyleLength(StyleKeyword.Auto);
            s.marginBottom = new StyleLength(StyleKeyword.Auto);
            s.backgroundColor = new StyleColor(GmBg);
            Radius(_box, 8f);
            Border(_box, 1f, GmLine);
            if (_clip) s.overflow = _hidden;

            // Başlık şeridi: oyundaki "PORTAL" gibi kalın büyük harf + sağda Kapat.
            var bar = new VisualElement();
            bar.style.flexShrink = new StyleFloat(0f);
            bar.style.backgroundColor = new StyleColor(GmHead);
            bar.style.borderBottomWidth = new StyleFloat(1f);
            bar.style.borderBottomColor = new StyleColor(GmLine);
            Pad(bar, 20f, 12f);
            if (_rows) { bar.style.flexDirection = _rowDirection; bar.style.alignItems = new StyleEnum<Align>(Align.Center); }
            var titles = new VisualElement();
            titles.style.flexGrow = new StyleFloat(1f);
            titles.style.flexShrink = new StyleFloat(1f);
            var title = Text("FMDY", 24f, GmText, wrap: false);
            title.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
            title.style.letterSpacing = new StyleLength(1.5f);
            titles.Add(title);
            titles.Add(Text("DYNAMIC ABILITY", 11f, GmDim, wrap: false));
            bar.Add(titles);
            bar.Add(Pill("Close", GmGhost, GmText, Close));
            _box.Add(bar);

            var body = new VisualElement();
            body.style.flexShrink = new StyleFloat(0f);
            Pad(body, 20f, 14f);
            _box.Add(body);

            // Durum: oyundaki bilgi satırları gibi bantlı iki sütun.
            body.Add(Heading("STATUS"));
            // Lig listesi açıkken yalnızca kariyer satırı (21 lig ile kutu ekrana sığsın).
            for (int i = 0; i < (m.Leagues != null ? Math.Min(1, m.Lines.Count) : m.Lines.Count); i++)
            {
                var (label, value) = m.Lines[i];
                var line = ListRow(i);
                var k = Text(label, 14f, GmDim, wrap: false);
                k.style.width = new StyleLength(140f);
                k.style.flexShrink = new StyleFloat(0f);
                line.Add(k);
                var v = Text(value ?? "-", 14f, GmText);
                v.style.flexShrink = new StyleFloat(1f);
                v.style.flexGrow = new StyleFloat(1f);
                line.Add(v);
                body.Add(line);
            }

            if (m.Leagues != null) RenderLeagueChoice(body, m);
            else body.Add(Spaced(Heading("SETTINGS"), 16f, 0f));
            // Lig listesi açıkken yalnızca ilk anahtar (FMDY aç/kapa; denetim 07.12.2026: başlatılmamış kariyerde FMDY kapalıyken
            // "buradan aç" yazıyordu ama anahtar yoktu).
            for (int i = 0; i < (m.Leagues == null ? m.Toggles.Count : Math.Min(1, m.Toggles.Count)); i++)
            {
                var (label, hint, on, toggle) = m.Toggles[i];
                var line = ListRow(i);
                Pad(line, 12f, 8f);
                var texts = new VisualElement();
                texts.style.flexGrow = new StyleFloat(1f);
                texts.style.flexShrink = new StyleFloat(1f);
                texts.style.marginRight = new StyleLength(16f);
                texts.Add(Text(label, 15f, GmText));
                if (!string.IsNullOrEmpty(hint)) texts.Add(Spaced(Text(hint, 12.5f, GmDim), 2f, 0f));
                line.Add(texts);
                var t = toggle;
                line.Add(Switch(on, () => { t(); Render(); }));
                body.Add(line);
            }

            var actions = new VisualElement();
            if (_rows) actions.style.flexDirection = _rowDirection;
            actions.style.flexShrink = new StyleFloat(0f);
            actions.style.marginTop = new StyleLength(18f);
            for (int i = 0; i < m.Actions.Count; i++)
            {
                var (label, enabled, action, closeAfter) = m.Actions[i];
                var a = action; bool close = closeAfter, ok = enabled;
                var b = Pill(label, i == 0 ? GmAccent : GmGhost, GmText, () =>
                {
                    if (!ok) return;
                    a();
                    if (close) Close(); else Render();
                });
                b.style.marginRight = new StyleLength(10f);
                if (!enabled) { b.style.opacity = new StyleFloat(0.4f); }
                actions.Add(b);
            }
            body.Add(actions);

            string msg = _compactMessage ?? m.Message;
            if (!string.IsNullOrEmpty(msg)) body.Add(Spaced(Text(msg, 14f, GmNote), 10f, 0f));
            if (!string.IsNullOrEmpty(m.Footer))
            {
                var foot = Spaced(Text(m.Footer, 12.5f, GmDim), 16f, 0f);
                foot.style.borderTopWidth = new StyleFloat(1f);
                foot.style.borderTopColor = new StyleColor(GmLine);
                foot.style.paddingTop = new StyleLength(10f);
                body.Add(foot);
            }
            _root.Add(_box);
        }

        /// <summary>LEAGUES bölümü: seçilebilir ligler iki sütunda (satır düzeni yoksa tek sütun), her birinde anahtar.</summary>
        private void RenderLeagueChoice(VisualElement body, CompactModel m)
        {
            body.Add(Spaced(Heading($"LEAGUES  ·  {m.Leagues.Count(l => l.on)} ON"), 16f, 0f));
            if (!string.IsNullOrEmpty(m.LeaguesHint)) body.Add(Spaced(Text(m.LeaguesHint, 12.5f, GmDim), 0f, 6f));
            int warned = m.Leagues.Count(l => l.warn);
            if (warned > 0)
                body.Add(Spaced(Text($"{warned} league{(warned == 1 ? " is" : "s are")} not playable in your save (red): FMDY skips {(warned == 1 ? "it" : "them")}. "
                                     + "Add them as playable leagues in FM, or turn them off here.", 12.5f, GmWarn), 0f, 6f));
            int perRow = _rows ? 2 : 1;
            for (int r = 0; r * perRow < m.Leagues.Count; r++)
            {
                var line = ListRow(r);
                Pad(line, 8f, 3f);
                for (int c = 0; c < perRow; c++)
                {
                    int i = r * perRow + c;
                    var cell = new VisualElement();
                    if (_rows) { cell.style.flexDirection = _rowDirection; cell.style.alignItems = new StyleEnum<Align>(Align.Center); }
                    cell.style.width = new StyleLength(Length.Percent(100f / perRow));
                    cell.style.flexShrink = new StyleFloat(0f);
                    cell.style.paddingRight = new StyleLength(c == 0 && perRow > 1 ? 14f : 0f);
                    if (i < m.Leagues.Count)
                    {
                        var (label, note, on, locked, warn, toggle) = m.Leagues[i];
                        var texts = new VisualElement();
                        texts.style.flexGrow = new StyleFloat(1f);
                        texts.style.flexShrink = new StyleFloat(1f);
                        texts.style.marginRight = new StyleLength(8f);
                        texts.Add(Text(label, 13.5f, warn ? GmWarn : on ? GmText : GmDim, wrap: false));
                        if (!string.IsNullOrEmpty(note))
                        {
                            var n = Text(note, 11f, warn ? GmWarn : GmDim, wrap: false);
                            if (warn) n.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
                            texts.Add(n);
                        }
                        cell.Add(texts);
                        var t = toggle;
                        var sw = Switch(on, () => { if (t == null) return; t(); Render(); });
                        if (locked) sw.style.opacity = new StyleFloat(0.45f);
                        cell.Add(sw);
                    }
                    line.Add(cell);
                }
                body.Add(line);
            }
        }

        /// <summary>Oyundaki bölüm başlıkları gibi: küçük, kalın, büyük harf, aralıklı.</summary>
        private Label Heading(string text)
        {
            var h = Text(text, 11.5f, GmDim, wrap: false);
            h.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
            h.style.letterSpacing = new StyleLength(1.2f);
            h.style.marginBottom = new StyleLength(6f);
            h.style.flexShrink = new StyleFloat(0f);
            return h;
        }

        /// <summary>Oyunun listelerindeki gibi bantlı satır (tek satırlar hafif açık).</summary>
        private VisualElement ListRow(int index)
        {
            var line = new VisualElement();
            if (_rows) { line.style.flexDirection = _rowDirection; line.style.alignItems = new StyleEnum<Align>(Align.Center); }
            line.style.flexShrink = new StyleFloat(0f);
            line.style.backgroundColor = new StyleColor(index % 2 == 0 ? GmBand : Clear);
            Radius(line, 4f);
            Pad(line, 12f, 6f);
            return line;
        }

        /// <summary>Oyundaki yuvarlak köşeli düğme ("Devam", "Eylemler").</summary>
        private Button Pill(string text, Color background, Color color, Action onClick)
        {
            var b = MakeButton(text, background, onClick, _handlers);
            b.style.color = new StyleColor(color);
            b.style.fontSize = new StyleLength(14f);
            b.style.unityFontStyleAndWeight = new StyleEnum<FontStyle>(FontStyle.Bold);
            Border(b, 0f, Clear);
            Radius(b, 15f);
            Pad(b, 18f, 6f);
            b.style.marginLeft = new StyleLength(0f);
            return b;
        }

        /// <summary>Açık/kapalı anahtarı: yuvarlak yol + düğme; açıkken yeşil, düğme sağda.</summary>
        private Button Switch(bool on, Action onClick)
        {
            var b = MakeButton("", on ? GmOn : GmOff, onClick, _handlers);
            Border(b, 0f, Clear);
            Pad(b, 3f, 3f);
            b.style.width = new StyleLength(44f);
            b.style.height = new StyleLength(24f);
            b.style.marginLeft = new StyleLength(0f);
            b.style.marginRight = new StyleLength(0f);
            Radius(b, 12f);
            if (_rows)
            {
                b.style.flexDirection = _rowDirection;
                b.style.justifyContent = new StyleEnum<Justify>(on ? Justify.FlexEnd : Justify.FlexStart);
                b.style.alignItems = new StyleEnum<Align>(Align.Center);
            }
            var knob = new VisualElement { pickingMode = PickingMode.Ignore };
            knob.style.width = new StyleLength(18f);
            knob.style.height = new StyleLength(18f);
            knob.style.flexShrink = new StyleFloat(0f);
            knob.style.backgroundColor = new StyleColor(on ? Color.white : new Color(0.85f, 0.86f, 0.9f, 1f));
            Radius(knob, 9f);
            b.Add(knob);
            return b;
        }

        private static void Radius(VisualElement e, float r)
        {
            var l = new StyleLength(r);
            e.style.borderTopLeftRadius = l; e.style.borderTopRightRadius = l;
            e.style.borderBottomLeftRadius = l; e.style.borderBottomRightRadius = l;
        }

        private static void Border(VisualElement e, float w, Color c)
        {
            var width = new StyleFloat(w); var color = new StyleColor(c);
            e.style.borderLeftWidth = width; e.style.borderRightWidth = width; e.style.borderTopWidth = width; e.style.borderBottomWidth = width;
            e.style.borderLeftColor = color; e.style.borderRightColor = color; e.style.borderTopColor = color; e.style.borderBottomColor = color;
        }

        private int _tabIndex;
        private PanelTable _detail; // açık alt sayfa (takım ya da oyuncu)
        private readonly List<PanelTable> _detailStack = new List<PanelTable>(); // iç içe sayfalar: takım -> oyuncu -> geri
        private List<Il2CppSystem.Action> _tableHandlers = new List<Il2CppSystem.Action>();
        private List<Il2CppSystem.Action> _previousTableHandlers = new List<Il2CppSystem.Action>(); // tıklanan düğmenin olayı çalışırken silinmesin

        private void SelectTab(int index)
        {
            var data = _data;
            if (data == null || _body == null || index < 0 || index >= data.Tabs.Count) return;
            for (int i = 0; i < _tabButtons.Count; i++)
                _tabButtons[i].style.backgroundColor = new StyleColor(i == index ? TabActiveBg : TabBg);
            _tabIndex = index;
            _detail = null;
            _detailStack.Clear();
            ShowTable(data.Tabs[index]);
        }

        private void ShowTable(PanelTable table)
        {
            if (_body == null) return;
            _body.Clear();
            _previousTableHandlers = _tableHandlers; // bir tur daha canlı
            _tableHandlers = new List<Il2CppSystem.Action>();
            if (_detail != null && _data != null && _tabIndex < _data.Tabs.Count)
            {
                var prev = _detailStack.Count > 0 ? _detailStack[_detailStack.Count - 1] : null;
                var back = MakeButton("← " + (prev?.Label ?? _data.Tabs[_tabIndex].Label), TabBg, () =>
                {
                    if (_detailStack.Count > 0) { _detail = _detailStack[_detailStack.Count - 1]; _detailStack.RemoveAt(_detailStack.Count - 1); ShowTable(_detail); }
                    else { _detail = null; ShowTable(_data.Tabs[_tabIndex]); }
                }, _tableHandlers);
                back.style.marginBottom = new StyleLength(6f);
                back.style.width = new StyleLength(220f);
                _body.Add(back);
                _body.Add(Spaced(Text(table.Label, 20f, AccentColor), 0f, 4f));
            }
            _body.Add(TableView(table));
        }

        private ScrollView TableView(PanelTable table)
        {
            var view = new ScrollView(ScrollViewMode.Vertical);
            view.horizontalScrollerVisibility = ScrollerVisibility.Hidden;
            view.style.flexGrow = new StyleFloat(1f);
            view.style.minWidth = new StyleLength(0f);
            var content = view.contentContainer.style;
            content.width = new StyleLength(Length.Percent(100f));
            content.minWidth = new StyleLength(0f);

            if (!string.IsNullOrEmpty(table.Note)) view.Add(Spaced(Text(table.Note, 14f, DimColor), 2f, 6f));
            if (table.Rows.Count == 0)
            {
                view.Add(Spaced(Text(table.Empty, 16f, TextColor), 10f, 0f));
                return view;
            }

            // Başlık: sıralanabilirse her sütun bir düğme (ikinci tıklama yönü çevirir).
            var header = new string[table.Header.Length];
            for (int i = 0; i < header.Length; i++)
                header[i] = table.Header[i] + (table.SortColumn == i ? (table.SortDescending ? " ▼" : " ▲") : "");
            view.Add(Row(header, table.Widths, HeadRowBg, true,
                table.Sortable ? (Action<int>)(col =>
                {
                    bool desc = table.SortColumn == col ? !table.SortDescending : true;
                    table.Sort(col, desc);
                    ShowTable(table);
                }) : null, null));

            int shown = Math.Min(table.Rows.Count, Math.Max(1, table.MaxRows));
            for (int i = 0; i < shown; i++)
            {
                bool own = i < table.Highlight.Count && table.Highlight[i];
                string key = i < table.Keys.Count ? table.Keys[i] : null;
                Action open = null;
                if (key != null && _data != null && _data.Details.TryGetValue(key, out var detail))
                    open = () => { if (_detail != null) _detailStack.Add(_detail); _detail = detail; ShowTable(detail); };
                view.Add(Row(table.Rows[i], table.Widths, own ? OwnRowBg : i % 2 == 1 ? AltRowBg : (Color?)null, false, null, open));
            }
            if (shown < table.Rows.Count)
                view.Add(Spaced(Text($"… {table.Rows.Count - shown} satır daha (sıralamayı değiştirerek görebilirsin).", 14f, DimColor), 6f, 0f));
            return view;
        }

        /// <param name="onHeader">Verilirse başlık hücreleri sıralama düğmesi olur.</param>
        /// <param name="onOpen">Verilirse son hücre ("Gör") alt tabloyu açan düğme olur.</param>
        private VisualElement Row(string[] cells, float[] widths, Color? background, bool header, Action<int> onHeader = null, Action onOpen = null)
        {
            if (!_rows)
            {
                var line = Text(string.Join("   ", cells), 15f, header ? AccentColor : TextColor, wrap: false);
                if (background.HasValue) line.style.backgroundColor = new StyleColor(background.Value);
                Pad(line, 6f, 3f);
                return line;
            }
            var element = new VisualElement();
            element.style.flexDirection = _rowDirection;
            element.style.flexShrink = new StyleFloat(0f);
            element.style.minWidth = new StyleLength(0f);
            if (_clip) element.style.overflow = _hidden;
            if (background.HasValue) element.style.backgroundColor = new StyleColor(background.Value);
            for (int i = 0; i < cells.Length; i++)
            {
                VisualElement cell;
                int col = i;
                if (header && onHeader != null && cells[i].Length > 0)
                {
                    var button = MakeButton(cells[i], HeadRowBg, () => onHeader(col), _tableHandlers);
                    button.style.color = new StyleColor(AccentColor);
                    button.style.marginLeft = new StyleLength(0f);
                    button.style.marginRight = new StyleLength(0f);
                    Pad(button, 6f, 3f);
                    cell = button;
                }
                else if (!header && onOpen != null && i == cells.Length - 1)
                {
                    var button = MakeButton(cells[i], TabActiveBg, onOpen, _tableHandlers);
                    Pad(button, 6f, 2f);
                    cell = button;
                }
                else
                {
                    cell = Text(cells[i], 15f, header ? AccentColor : TextColor);
                    Pad(cell, 6f, 3f);
                }
                cell.style.width = new StyleLength(Length.Percent(i < widths.Length ? widths[i] : 10f));
                cell.style.minWidth = new StyleLength(0f);
                cell.style.flexGrow = new StyleFloat(0f);
                cell.style.flexShrink = new StyleFloat(1f);
                if (_clip) cell.style.overflow = _hidden;
                element.Add(cell);
            }
            return element;
        }

        // ── Küçük yardımcılar ──────────────────────────────────────────────

        private Label Text(string text, float size, Color color, bool wrap = true)
        {
            var label = new Label(text ?? "");
            label.enableRichText = false;
            label.style.color = new StyleColor(color);
            label.style.fontSize = new StyleLength(size);
            if (_haveFont) label.style.unityFontDefinition = new StyleFontDefinition(_font);
            if (wrap && _wrap) label.style.whiteSpace = _wrapNormal;
            return label;
        }

        private Button MakeButton(string text, Color background, Action onClick, List<Il2CppSystem.Action> keepAlive)
        {
            var handler = DelegateSupport.ConvertDelegate<Il2CppSystem.Action>(new Action(() => Guarded("click", onClick)));
            keepAlive.Add(handler);
            var button = new Button();
            button.text = text ?? "";
            button.style.backgroundColor = new StyleColor(background);
            button.style.color = new StyleColor(TextColor);
            button.style.fontSize = new StyleLength(15f);
            button.style.flexShrink = new StyleFloat(0f);
            if (_haveFont) button.style.unityFontDefinition = new StyleFontDefinition(_font);
            Pad(button, 14f, 5f);
            button.add_clicked(handler);
            return button;
        }

        private static T Spaced<T>(T element, float top, float bottom) where T : VisualElement
        {
            element.style.marginTop = new StyleLength(top);
            element.style.marginBottom = new StyleLength(bottom);
            element.style.flexShrink = new StyleFloat(0f);
            return element;
        }

        private static void Pad(VisualElement element, float horizontal, float vertical)
        {
            element.style.paddingLeft = new StyleLength(horizontal);
            element.style.paddingRight = new StyleLength(horizontal);
            element.style.paddingTop = new StyleLength(vertical);
            element.style.paddingBottom = new StyleLength(vertical);
        }

        private static bool IsDown(int vk) => (GetAsyncKeyState(vk) & 0x8000) != 0;

        private static bool GameHasFocus()
        {
            var window = GetForegroundWindow();
            if (window == IntPtr.Zero) return false;
            GetWindowThreadProcessId(window, out var pid);
            return pid == (uint)Environment.ProcessId;
        }

        [DllImport("user32.dll")] private static extern short GetAsyncKeyState(int vKey);
        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    }
}
