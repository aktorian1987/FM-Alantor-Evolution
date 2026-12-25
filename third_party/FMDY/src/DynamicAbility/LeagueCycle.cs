using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace DynamicAbility
{
    /// <summary>
    /// Çoklu lig güncelleme döngüsü (kullanıcı, 30.11.2026: "Avrupa'nın ilk 10 ligi"). Lig kulüpten bağımsız bulunur
    /// (Dünya kıtasının itibara göre sıralı lig listesi), işsizken de çalışır. Döngü: katalog -> seçilen ligler sırayla
    /// (her biri ayrı okuma, ayrı durum dosyası, ayrı model, ayrı sezon kapanışı) -> özet bildirimi.
    /// Güvenlik: bir ligin okumasında oyun tarihi döngü başındakinden farklıysa (oyun ilerledi) döngü durur; yazma yapılmaz.
    /// </summary>
    internal sealed partial class Controller
    {
        private sealed class LeagueInfo
        {
            public int Index, Reputation;
            public string Name, Nation, Continent;
            public bool Own;
            public int? Year; // durum okumasında güncel aşama yoksa (sezon bitmiş/başlamamış): o sezonun aşamaları da okunur
            public bool Retried; // eksik okundu, aynı döngüde tek başına yeniden okundu
            public bool Probe;   // önceki bir sezonda "ayrıntılı oynatılmıyor" görülmüş: ilk N'e girmez, fazladan okunup yoklanır
            public int EmptyTries; // boş dönen okuma sayısı
            public bool NeedPrev = true; // önceki sezon satırları da okunsun (kaçan sezon kapanışı olabilir)
            public string Key => $"{Name} ({Nation})";
            public string Slug => Output.SafeName($"{Name}-{Nation}");
        }

        private sealed class Cycle
        {
            public bool Auto, CanWrite;
            public bool FirstReadDone; // ilk (bütün ligler birlikte, sabırlı) okuma yapıldı
            public bool BatchTimedOut; // işlenen okuma süre sınırına takıldı (değerlerin bir kısmı hiç istenmemiş olabilir)
            // Parçalı güncelleme (04.12.2026): kilit yok, ligler birer birer; oyun ilerlerse süren lig bırakılır, döngü ara verir.
            public bool Chunked;
            public DateTime Date;
            public string Save, RawSave, Club, WriteNote;
            public List<(string Path, string Key, uint Uid, string Seen, bool Totals)> SeasonCarry; // lig değiştirenlerin sezon toplamı adayları (CarrySeasonTotals)
            public bool CareerById; // dosya öneki menajer kimliğinden (aynı kariyer olduğu kesin -> geri alma güvenle onarılır)
            public bool AfterLoad; // kariyer yüklendikten sonraki ilk kontrol (yeni kayda dönüş yalnızca o zaman aranır; uzun tatil sayılmaz)
            public HashSet<string> CatalogSlugs = new HashSet<string>(StringComparer.OrdinalIgnoreCase); // katalogdaki liglerin dosya adları
            public readonly Queue<LeagueInfo> Leagues = new Queue<LeagueInfo>();
            public readonly List<LeagueInfo> Chosen = new List<LeagueInfo>();
            public int FullReads;
            // Veri tamlığı (kullanıcı, 02.12.2026: "verinin eksiksiz olması lazım"): eksik okunan lig aynı durakta tek başına yeniden
            // okunur; döngü sonunda kaç ligin tam okunduğu bildirilir.
            public readonly Queue<LeagueInfo> Retry = new Queue<LeagueInfo>();
            public readonly List<string> Complete = new List<string>(), Incomplete = new List<string>();
            public int Committed, Ups, Downs, Written;
            public DateTime? Next;
            public readonly List<string> Notes = new List<string>();
            public readonly HashSet<string> FlushNow = new HashSet<string>(); // kaybolan yazmalar: bu döngüde okunup yeniden yazılacak ligler
            // Milli turnuva ödülü bekleyen ligler (döngü sonunda tek havuzda değerlendirilir).
            public readonly List<(LeagueInfo info, List<PlayerSnapshot> players, SaveState state, string statePath)> National
                = new List<(LeagueInfo, List<PlayerSnapshot>, SaveState, string)>();
        }

        private Cycle _cycle;

        // ── Başlat: katalog ──────────────────────────────────────────────

        private void StartRead(bool auto)
        {
            var bindings = GameReader.TryGetBindings();
            if (bindings == null)
            {
                if (!auto) { Plugin.L.LogWarning("Oyun verisi yok: önce bir kariyer yükle."); _panel.Notify("FMDY: load a career first."); }
                return;
            }
            if (GameReader.Peek(bindings, "GameProcessing") == "True"
                || GameReader.Peek(bindings, "IsDuringMatch") == "True"
                || GameReader.Peek(bindings, "IsViewingMatch") == "True")
            {
                if (!auto) { Plugin.L.LogWarning("Oyun şu an işlem yapıyor ya da maçta; boştayken tekrar dene."); _panel.Notify("FMDY: the game is busy or in a match; try again when it is idle."); }
                return;
            }
            if (SafeMode())
            {
                if (!auto) _panel.Notify("FMDY: this FM version isn't supported yet, so FMDY is paused to keep your game safe.", important: true);
                return;
            }
            if (PlayerMemory.WorldLoaded() == false)
            {
                if (!auto) { Plugin.L.LogWarning("Bellekte yüklü kariyer yok: okuma yapılmadı."); _panel.Notify("FMDY: load a career first (try again once it has fully loaded)."); }
                return;
            }
            // Ön kontrol (30.11.2026 çökmesi): önce yalnızca kayıt adı/tarih okunur; kayıt adı gelmiyorsa (ana menü, kariyer
            // yükleniyor) dünya/lig listesi hiç istenmez.
            var pre = new Spec().Value("CurrentGameDate", "GameName");
            if (_reader.Start(bindings, _owner, pre, raw => Guard(() => OnPreflight(raw, auto))))
            {
                if (!auto) { Plugin.L.LogInfo("Ligler okunuyor..."); _panel.Notify("FMDY: reading leagues (a few seconds per league)..."); }
            }
        }

        private void OnPreflight(GameRecord raw, bool auto)
        {
            bool dated = GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date);
            if (!dated || Snapshots.SaveKey(raw.Get("GameName")) == null)
            {
                Plugin.L.LogInfo("Ön kontrol: kariyer hazır değil (kayıt adı/tarih yok); lig okuması yapılmadı.");
                if (!auto) _panel.Notify("FMDY: the career is not ready yet; try again in a moment.");
                if (auto && dated) _nextAutoCheck = date.AddDays(1);
                return;
            }
            var bindings = GameReader.TryGetBindings();
            if (bindings == null) return;
            if (_reader.Start(bindings, _owner, Snapshots.BuildCatalog(), r => Guard(() => OnCatalog(r, auto))) && auto)
                Plugin.L.LogInfo("Otomatik kontrol: ligler okunuyor...");
        }

        private void Guard(Action action)
        {
            try { action(); }
            catch (Exception e)
            {
                Plugin.L.LogWarning($"Güncelleme döngüsü hatası: {e}");
                SnapshotIfWritten(_cycle);
                _cycle = null;
            }
        }

        /// <summary>
        /// Kariyer ayrımı (kullanıcı, 01.12.2026: "kayıtları birbirinden ayıracak bir sistem yap, o kaydı tutsun sadece"): dosya öneki
        /// kayıt adı yerine kariyerin menajer kimliğine (GameCurrentManager.UniqueId; her yeni kariyerde yeni) bağlanır. kariyerler.txt:
        /// "kimlik;önek;menajer;kayıt adı;ilk görülme". Yeni kimlik: kayıt adının öneki başka bir kimliğe ait değilse ve o önekteki
        /// durum dosyaları bu tarihle çelişmiyorsa (60 günden fazla ileride değil) önek sahiplenilir (eski kayıtlar aynen sürer);
        /// aksi halde "önek-kimlik" yeni önek. Kimlik okunamazsa eski davranış (kayıt adı) + tarih koruması.
        /// </summary>
        private static string CareerKey(string nameKey, string uidText, string manager, string rawSave, DateTime date, out bool byId)
        {
            byId = false;
            if (string.IsNullOrWhiteSpace(uidText) || !uint.TryParse(uidText.Trim(), out var uid) || uid == 0) return nameKey;
            byId = true;
            string path = Path.Combine(Plugin.OutputFolder(), DataNames.CareersFile);
            var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
            var entries = lines.Select(l => l.Split(';')).Where(f => f.Length >= 2).ToList();
            var mine = entries.FirstOrDefault(f => f[0] == uid.ToString());
            if (mine != null)
            {
                // Yeni (henüz kaydedilmemiş) kariyer oyunda önceki kaydın adını taşır; kullanıcı kaydedip ad verince ad ve menajer
                // güncellenir (önek aynı kalır: dosyalar ona bağlı).
                string oldSave = mine.Length > 3 ? mine[3] : "", oldManager = mine.Length > 2 ? mine[2] : "";
                if ((!string.IsNullOrEmpty(rawSave) && rawSave != oldSave) || (!string.IsNullOrEmpty(manager) && manager != oldManager))
                {
                    int i = lines.FindIndex(l => l.StartsWith(uid + ";", StringComparison.Ordinal));
                    string first = mine.Length > 4 ? mine[4] : $"{date.Iso()}";
                    lines[i] = $"{uid};{mine[1]};{(string.IsNullOrEmpty(manager) ? oldManager : manager)};{(string.IsNullOrEmpty(rawSave) ? oldSave : rawSave)};{first}{(mine.Length > 5 ? ";" + mine[5] : "")}";
                    File.WriteAllLines(path, lines, new UTF8Encoding(true));
                    Plugin.L.LogInfo($"Kariyer bilgisi güncellendi: önek \"{mine[1]}\", kayıt \"{oldSave}\" -> \"{rawSave}\".");
                }
                return mine[1];
            }
            string key = nameKey;
            bool taken = entries.Any(f => string.Equals(f[1], nameKey, StringComparison.OrdinalIgnoreCase)); // NTFS büyük/küçük harf ayırmaz (10.12.2026)
            if (!taken)
            {
                foreach (var file in Directory.GetFiles(Plugin.OutputFolder(), $"{DataNames.State}-{nameKey}-*.json"))
                {
                    var st = Output.LoadMeta(file);
                    var seen = ParseDate(st?.LastRead) ?? ParseDate(st?.LastUpdate);
                    if (seen != null && seen.Value > date.AddDays(60)) { taken = true; break; }
                }
            }
            if (taken) key = $"{nameKey}-{uid}";
            lines.Add($"{uid};{key};{manager};{rawSave};{date.Iso()};{DateTime.UtcNow.Stamp()}"); // 6.: ilk görüldüğü gerçek zaman (kaydedilmemiş yeni kariyer denetimi)
            File.WriteAllLines(path, lines, new UTF8Encoding(true));
            Plugin.L.LogInfo($"Yeni kariyer kaydedildi: menajer {manager} (kimlik {uid}), kayıt \"{rawSave}\" -> dosya öneki \"{key}\".");
            return key;
        }

        private static string _continentWarned;
        private bool _positionWarned;

        // Oyunun desteklediği dillerdeki kıta adları (FM kıta adını arayüz dilinde verir).
        private static readonly string[][] ContinentAliases =
        {
            new[] { "Europe", "Avrupa", "Europa", "Evropa", "Európa", "Eurooppa" },
            new[] { "South America", "Güney Amerika", "Südamerika", "Sudamérica", "América del Sur", "Amérique du Sud", "América do Sul", "Sud America", "Ameryka Południowa" },
            new[] { "North America", "North & Central America", "Kuzey Amerika", "Kuzey ve Orta Amerika", "Nordamerika", "Nord- und Mittelamerika",
                    "Norteamérica", "América del Norte", "Amérique du Nord", "América do Norte", "Nord America", "Ameryka Północna" },
            new[] { "Asia", "Asya", "Asien", "Asie", "Ásia", "Azja" },
            new[] { "Africa", "Afrika", "África", "Afrique", "Afryka" },
            new[] { "Oceania", "Okyanusya", "Ozeanien", "Océanie", "Oceanía", "Oceânia", "Oceania" },
        };

        /// <summary>Ayardaki kıtanın bütün dillerdeki adları (boş ayar = bütün dünya, boş küme).</summary>
        private static HashSet<string> ContinentNames(string continent)
        {
            var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (continent.Length == 0) return set;
            set.Add(continent);
            foreach (var group in ContinentAliases)
                if (group.Contains(continent, StringComparer.OrdinalIgnoreCase)) foreach (var n in group) set.Add(n);
            return set;
        }

        /// <summary>
        /// Katalogdan izlenecek ligler: kariyerin seçtiği ligler (LeagueChoice.cs; 07.12.2026 öncesi "kıtanın ilk N ligi") + kullanıcının
        /// ligi (seçili olmasa da).
        /// </summary>
        private static List<LeagueInfo> Choose(GameRecord raw, string save, Func<LeagueInfo, bool> exclude = null)
        {
            var catalog = ReadCatalog(raw);
            var own = OwnLeague(raw, catalog);
            var selected = LoadSelection(save, catalog, Candidates(catalog, ContinentSet(catalog, raw)), out _);
            // En fazla 15 lig (kullanıcı, 07.12.2026: "21 lig olsa bile en fazla 15'i seçilsin"): fazlası seçilmişse (eski kariyer)
            // itibar sırasıyla ilk 15; kendi ligi listede değilse bir yer ona kalır.
            var ordered = catalog.Where(l => selected.Contains(l.Key)).ToList();
            int room = MaxLeaguesOn - (own != null && !selected.Contains(own.Key) ? 1 : 0);
            if (ordered.Count > room)
            {
                Plugin.L.LogInfo($"Seçili {ordered.Count} lig var; en fazla {MaxLeaguesOn} lig izlenir, itibar sırasıyla ilk {room} okunuyor ({string.Join(", ", ordered.Skip(room).Select(l => l.Key))} okunmuyor).");
                ordered = ordered.Take(room).ToList();
            }
            var chosen = ordered.Where(l => exclude == null || !exclude(l)).ToList();
            if (own != null)
            {
                own.Own = true;
                if (!chosen.Contains(own)) chosen.Add(own);
            }
            return chosen;
        }

        private static LeagueInfo OwnLeague(GameRecord raw, List<LeagueInfo> catalog)
        {
            string ownLeague = Snapshots.Text(raw.Get(Snapshots.Division + ".Name"));
            string ownNation = Snapshots.Text(raw.Get(Snapshots.Division + ".Nation.Name"));
            return ownLeague == null ? null : catalog.FirstOrDefault(l => l.Name == ownLeague && (ownNation == null || l.Nation == ownNation));
        }

        /// <summary>
        /// Lig listesinin kıtası. Kıta adı oyunun dilinde (denetim 05.12.2026: varsayılan "Avrupa" İngilizce oyunda hiçbir lige uymuyor,
        /// yalnızca kendi ligi okunuyordu). Bilinen dillerdeki karşılıklar birlikte eşleşir; hiçbiri uymazsa kendi liginin kıtası, o da
        /// yoksa bütün dünya (boş küme).
        /// </summary>
        private static HashSet<string> ContinentSet(List<LeagueInfo> catalog, GameRecord raw)
        {
            string continent = (Plugin.LeagueContinent.Value ?? "").Trim();
            var names = ContinentNames(continent);
            if (names.Count > 0 && !catalog.Any(l => names.Contains(l.Continent)))
            {
                var own = OwnLeague(raw, catalog);
                var fallback = own != null && own.Continent != "-" ? new HashSet<string>(new[] { own.Continent }, StringComparer.OrdinalIgnoreCase)
                                                                  : new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                if (_continentWarned != continent)
                {
                    _continentWarned = continent;
                    Plugin.L.LogWarning($"Kıta \"{continent}\" oyunda bulunamadı; " + (fallback.Count > 0 ? $"kendi liginin kıtası ({own.Continent}) kullanılıyor." : "bütün dünyanın ligleri kullanılıyor."));
                }
                names = fallback;
            }
            return names;
        }

        private void OnCatalog(GameRecord raw, bool auto)
        {
            var folder = Plugin.OutputFolder();
            Directory.CreateDirectory(folder);
            if (Plugin.Diagnostics.Value) File.WriteAllText(Path.Combine(folder, DataNames.CatalogFile), Output.Raw(raw, 80), new UTF8Encoding(true));

            if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date))
            {
                Plugin.L.LogWarning("Oyun tarihi okunamadı; güncelleme iptal.");
                return;
            }
            // Yeni kariyer kurulumu (kullanıcı, 01.12.2026: "daha takım seçme ekranındayım, okumaya başladı"): veritabanı yüklü, menajerin
            // kimliği var ama adı henüz yok ve kayıt adı önceki kayıttan kalma -> sahte kariyer kaydı açılıyordu. Kariyer başlayınca (gün
            // ilerleyince) normal kontrol.
            if (raw.Get("GameCurrentManager.UniqueId") != null && string.IsNullOrWhiteSpace(Snapshots.Text(raw.Get("GameCurrentManager.Name"))))
            {
                Plugin.L.LogInfo("Kariyer kurulumu sürüyor (menajerin adı yok): okuma yapılmadı; kariyer başlayınca kontrol edilecek.");
                return;
            }
            string club = Snapshots.Text(raw.Get(Snapshots.Team + ".Name"));
            string ownLeague = Snapshots.Text(raw.Get(Snapshots.Division + ".Name"));
            string ownNation = Snapshots.Text(raw.Get(Snapshots.Division + ".Nation.Name"));
            string rawSave = Snapshots.SaveKey(raw.Get("GameName")) ?? "";
            string save = CareerKey(Output.SafeName(rawSave.Length > 0 ? rawSave : club ?? "kariyer"), raw.Get("GameCurrentManager.UniqueId"),
                                    Snapshots.Text(raw.Get("GameCurrentManager.Name")), rawSave, date, out bool byId);

            // Kariyer başına başlatma (kullanıcı, 01.12.2026): başlatılmamış kariyerde yalnızca kimlik öğrenilir; lig okuması, yedek,
            // kilit ekranı, yazma yok. Uygulamadaki "Bu kariyerde başlat" ActiveCareers'a ekleyip "ayarlar" komutu gönderir.
            CurrentCareer = save; CurrentCareerName = rawSave.Length > 0 ? rawSave : save;
            bool active = InList(Plugin.ActiveCareers.Value, save);
            CareerActive = active;
            // Lig seçimi (07.12.2026): başlatılmamış kariyerde de listelenir (Ctrl+F9 / uygulama başlatırken seçtirir); başlatılmış
            // kariyerin seçimi dosyada yoksa (eski kariyer ya da varsayılan) kalıcı yazılır.
            RefreshLeagueOptions(raw, save);
            if (active) PersistSelection();
            if (!active)
            {
                if (_panelSave != null && _panelSave != save) _panel.ClearLeagues();
                _panelSave = save;
                string msg = $"FMDY bu kariyerde kapalı (\"{CurrentCareerName}\"). Başlatmak için FMDY uygulamasında \"Bu kariyerde başlat\"a bas.";
                if (_inactiveNotified.Add(save) || !auto)
                {
                    Plugin.L.LogInfo(msg);
                    _panel.ShowSummaryToast($"FMDY is not started in this career (\"{CurrentCareerName}\"). To start it, press Ctrl+F9 and choose \"Start FMDY in this career\" (or use the FMDY app).");
                }
                if (auto) _nextAutoCheck = date.AddDays(30); // başlatılınca "ayarlar" komutu kontrolü hemen yeniden başlatır
                return;
            }

            // Oyunda ayrıntılı oynatılmayan (oynanabilir eklenmemiş) seçili ligler bu sezon atlanır. Önceki bir sezonda ayrıntısız
            // görülen lig yeni sezonda bir kez yoklanır (sonradan oynanabilir eklenmiş olabilir). Lig seçimi kullanıcıda olduğundan
            // (07.12.2026) yerine başka lig konmaz.
            int seasonStartYear = date.Month >= 7 ? date.Year : date.Year - 1;
            var probes = new List<LeagueInfo>();
            var chosen = Choose(raw, save, l =>
            {
                int flagged = Output.LoadMeta(Path.Combine(folder, $"{DataNames.State}-{save}-{l.Slug}.json"))?.NotDetailedYear ?? 0;
                if (flagged > 0 && flagged < seasonStartYear) { l.Probe = true; probes.Add(l); }
                return flagged > 0 && flagged <= seasonStartYear;
            });
            foreach (var probe in probes) if (!chosen.Contains(probe)) chosen.Add(probe);
            if (chosen.Count == 0 && ReadCatalog(raw).Count > 0)
            {
                // Kullanıcı bütün ligleri kapatmış (ve kulübü yok): okunacak lig yok.
                Plugin.L.LogInfo("Bu kariyerde izlenecek lig seçilmemiş; okuma yapılmadı.");
                if (!auto) _panel.Notify("FMDY: no leagues are selected in this career. Choose them with Ctrl+F9 > Leagues or in the FMDY app.");
                if (auto) _nextAutoCheck = date.AddDays(30);
                return;
            }
            if (chosen.Count == 0)
            {
                Plugin.L.LogWarning("Lig kataloğu okunamadı (Dünya lig listesi boş).");
                if (!auto) _panel.Notify("FMDY: could not read the league list; details in LogOutput.log.");
                if (auto) _nextAutoCheck = date.AddDays(1);
                return;
            }

            // Yazma kilitleri (döngü başına bir kez).
            string mode = ConfigValues.WriteMode(Plugin.WriteMode.Value);
            bool realMode = mode == ConfigValues.Started;
            string writeNote; bool canWrite = false;
            // Started (eski Seçili/Açık): başlatılan bütün kariyerlere yazılır (buraya yalnızca başlatılmış kariyer gelir).
            if (mode == ConfigValues.WatchOnly) writeNote = "yazma modu 'WatchOnly'";
            else if (!realMode && rawSave.ToLowerInvariant().IndexOf("test", StringComparison.Ordinal) < 0)
                writeNote = $"yazma modu '{mode}': yalnızca adında 'test' geçen kayıtlara yazılır (bu kayıt: {rawSave})";
            else if (!GameMemory.TryVerifyBuild(out var buildError)) { writeNote = buildError; WarnVersion(buildError); }
            else if (!PlayerMemory.CareerLoaded()) writeNote = "bellekte yüklü kariyer bulunamadı";
            else { canWrite = true; writeNote = $"oyuna yazılıyor (mod '{mode}', sürüm {GameMemory.BuildName})"; }
            if (canWrite)
            {
                // Yazmadan önce kayıt yedeği; asıl kariyer modlarında (Seçili/Açık) yedek alınamazsa yazılmaz.
                string backupError = EnsureBackup(save, rawSave, date);
                if (backupError == null) BackupWarning = null;
                else
                {
                    Plugin.L.LogWarning("Kayıt yedeği: " + backupError);
                    // 10.12.2026 denetim: yedek alınamayınca uygulama "All good" diyordu; artık uyarı gösterir.
                    if (realMode) BackupWarning = backupError.StartsWith("bu yeni kariyer henüz kaydedilmemiş", StringComparison.Ordinal)
                        ? "This is a new career that hasn't been saved yet (the game still shows the previous save's name). FMDY backs up the save before it changes any player, so save this career once and FMDY carries on at its next check."
                        : $"FMDY couldn't back up the save \"{rawSave}\", so to keep it safe no players are changed in this career. "
                        + @"FMDY looks for the save file in Documents\Sports Interactive\Football Manager 27\games. Save the game there under this name "
                        + "(a cloud-only save can't be backed up) and FMDY carries on at its next check. Details in Notifications.";
                    if (realMode) { canWrite = false; writeNote = backupError; _panel.Notify("FMDY: could not back up the save, so no players were changed. Details in the FMDY app (Notifications).", important: true); }
                }
            }

            // Oturumda başka kariyere geçildiyse önceki kariyerin panelleri silinir (aynı oyun açıkken kayıt değiştirme).
            if (_panelSave != null && _panelSave != save) _panel.ClearLeagues();
            _panelSave = save;
            _cycle = new Cycle { Auto = auto, Date = date, Save = save, RawSave = rawSave, Club = club, CanWrite = canWrite, WriteNote = writeNote, CareerById = byId, AfterLoad = _sinceLoad,
                        CatalogSlugs = new HashSet<string>(ReadCatalog(raw).Select(l => l.Slug), StringComparer.OrdinalIgnoreCase) };
            _cycle.Chosen.AddRange(chosen);
            Plugin.L.LogInfo($"Güncelleme döngüsü ({date.Dmy()}): {chosen.Count} lig — " + string.Join(", ", chosen.Select(l => l.Key))
                             + (club == null ? " (kulüp yok: menajer işsiz)" : "")
                             + (new Settings().ApplyImpact(Plugin.Impact?.Value).StepScale > 1.3 ? " · form etkisi: Güçlü" : " · form etkisi: Standart"));
            LoadNationalPanel(_cycle);

            // Hızlı durum okuması: hangi lig gerçekten okunmalı?
            int seasonYear = date.Month >= 7 ? date.Year : date.Year - 1;
            var bindings = GameReader.TryGetBindings();
            var cycle = _cycle;
            if (bindings == null || !_reader.Start(bindings, _owner, Snapshots.BuildStatus(chosen.Max(l => l.Index) + 1, seasonYear),
                                                   r => Guard(() => OnStatus(r, cycle))))
            {
                foreach (var l in chosen) _cycle.Leagues.Enqueue(l); // durum okunamazsa hepsi tam okunur
                StartLeagueReads(_cycle);
            }
        }

        private void StartLeagueReads(Cycle c)
        {
            // 2029/30 incelemesi: kullanıcı duraklarda okuma bitmeden devam edince döngüler yarıda kaldı (kapanışlar kaçtı) ->
            // başlangıçta açık uyarı, sonda her zaman "bitti" bildirimi.
            c.FullReads = c.Leagues.Count;
            if (c.Leagues.Count > 0 && c.Chunked)
            {
                // Dönemin ilk parçasında bir kez kısa bildirim; sonra sessiz (ilerleme yönetim uygulamasında).
                string key = PeriodKey(c);
                if (_chunkNotified != key)
                {
                    _chunkNotified = key;
                    _panel.Notify($"FMDY: form update running in the background ({c.Leagues.Count} leagues). Keep playing; it moves on a little every time the game stops.");
                }
            }
            else if (c.Leagues.Count > 0)
            {
                string text = $"Updating {c.Leagues.Count} leagues (about {Math.Max(1, (c.Leagues.Count * 15 + 59) / 60)} min).";
                if (Plugin.LockDuringUpdate.Value) _panel.ShowBusy(text, CancelCycle); // kullanıcı: "bitene kadar ilerlemeye izin verme"
                else _panel.Notify($"FMDY: {text} Do not press Continue or go on holiday until the \"done\" message appears.");
            }
            ReadNextLeague();
        }

        /// <summary>Durum okumasına göre tam okuma gereken ligleri seçer; diğerlerinin sıradaki kontrol tarihini belirler.</summary>
        private void OnStatus(GameRecord raw, Cycle c)
        {
            if (_cycle != c) return;
            if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date) || date != c.Date) { _cycle = null; _nextAutoCheck = null; return; }
            var world = raw.Items("World");
            var records = world.Count > 0 ? world[0].Items("Leagues") : new List<GameRecord>();
            int interval = Math.Max(Plugin.MinDaysBetweenUpdates.Value, Plugin.AutoIntervalDays.Value);
            var settings = new Settings();
            var skipped = new List<string>();
            var needed = new List<(LeagueInfo info, string reason)>();
            // Kayıt geri alma (kullanıcı, Kasım 2026: "başka zaman save geri aldım diyelim, bu hep çalışacak bir program olsun"): aynı
            // kariyerin (menajer kimliği) verisi oyun tarihinden ilerideyse oyun tarihine uyan en son kopya geri yüklenir.
            if (c.CareerById) RestoreIfReverted(c);
            try { VerifyWrites(c); }
            catch (Exception e) { Plugin.L.LogWarning("Yazılanlar doğrulanamadı: " + e.Message); }
            // Aynı adlı başka kariyer (01.12.2026: yeni kariyer de "Super Lig test" adını taşıyordu; 2026'daki oyun 2032'deki eski
            // kayıt verisini kendi sandı): kayıtlı veri oyun tarihinden 60 günden fazla ilerideyse hiçbir şey yapılmaz, uyarı verilir.
            foreach (var info in c.Chosen)
            {
                var k0 = Output.LoadMeta(StatePath(c, info));
                var seen = ParseDate(k0?.LastRead) ?? ParseDate(k0?.LastUpdate);
                if (seen != null && seen.Value > c.Date.AddDays(60))
                {
                    string msg = $"FMDY: bu kayıt adı (\"{c.Save}\") daha ileri tarihli ({seen.Dmy()}) başka bir kariyerde kullanılmış. "
                                 + "Karışmasın diye hiçbir şey yapılmadı. Bu kariyeri FARKLI bir adla kaydet (adında \"test\" geçsin).";
                    Plugin.L.LogWarning(msg);
                    _panel.ShowSummaryToast($"FMDY: this save name (\"{c.Save}\") was used by another career with a later date ({seen.Dmy()}). Nothing was done so they do not mix. Save this career under a DIFFERENT name.", important: true);
                    _panel.HideBusy();
                    _cycle = null;
                    _nextAutoCheck = c.Date.AddDays(1); // aynı gün tekrar tekrar uyarmasın; ertesi gün (ad değiştiyse yeni dosyalarla) yeniden
                    return;
                }
            }
            foreach (var info in c.Chosen)
            {
                var rec = info.Index < records.Count ? records[info.Index] : null;
                string reason = rec == null || Snapshots.Text(rec.Get("Name")) != info.Name ? "durum okunamadı" : null;
                var known = Output.LoadMeta(StatePath(c, info)); // oyuncular gerekmiyorsa hafif okuma (10.12.2026)
                if (known != null && (known.LastRead == null || (c.CanWrite && known.WritesSince == null))) known = Output.LoadState(StatePath(c, info));
                if (known != null && known.LastRead == null && Plugin.UpdateDayOfMonth.Value > 0)
                {
                    // Ayda bir kuralına geçiş: önceki sürümde ligler sık okunuyordu; bu ay okunmuş sayılır, sıradaki ayın 10'u.
                    known.LastRead = c.Date.Iso();
                    Output.SaveState(StatePath(c, info), known);
                }
                bool inSeason = false; string why = null, season = null;
                if (reason == null)
                {
                    inSeason = Snapshots.InSeason(rec, out why);
                    season = Snapshots.Text(rec.Get("SeasonName"));
                    reason = NeedsFullRead(info, c, known, inSeason, why, season, interval, settings);
                }
                if (reason != null)
                {
                    // Önceki sezon satırları yalnızca kaçan kapanış olasıysa (durum okumasında sezon adı değişmiş ya da okunamadı).
                    info.NeedPrev = known?.Season != null && known.LastUpdate != null && known.SeasonClosed != known.Season && (season == null || season != known.Season);
                    info.Year = rec != null && rec.Items("Stages").Count == 0 ? SeasonStartYear(c, known) : (int?)null;
                    needed.Add((info, reason));
                    continue;
                }

                // Tam okuma gerekmiyor: kayıtlı panel (oturum başı) ve sıradaki kontrol tarihi.
                LoadSavedPanel(info, c);
                DateTime next = date.AddDays(7);
                if (Plugin.UpdateDayOfMonth.Value > 0)
                {
                    next = ParseDate(known?.LastRead) is DateTime lr ? NextDue(lr, interval) : NextDue(date, interval);
                    if (next <= date) next = NextDue(date, interval);
                }
                else if (inSeason && known?.LastUpdate != null
                    && DateTime.TryParseExact(known.LastUpdate, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                                              System.Globalization.DateTimeStyles.None, out var last))
                    next = NextDue(last, interval);
                if (c.Next == null || next < c.Next) c.Next = next;
                skipped.Add(info.Name);
            }
            // Öncelik: kapanışlar ve zamanı gelen güncellemeler önce (döngü yarıda kalırsa en önemlileri yapılmış olsun).
            int Priority(string r) => r.Contains("kapanış") ? 0 : r == "güncelleme zamanı" || r == "ilk güncelleme" || r == "tatil fotoğrafları" ? 1 : 2;
            foreach (var (info, reason) in needed.OrderBy(n => Priority(n.reason))) c.Leagues.Enqueue(info);
            // Parçalı mı, kilitli mi: milli turnuva ödülü bütün liglerin oyuncularıyla tek havuzda verildiği için tek seferde (kilitli);
            // dönem 10 günden fazla geciktiyse (oyun hiç yeterince durmadı) de kilitli, tek seferde — güncelleme hiçbir zaman kaçmaz.
            int late = (int)(c.Date - Mark(c.Date)).TotalDays;
            bool national = needed.Any(n => n.reason == "milli turnuva ödülü");
            bool overdue = Plugin.UpdateDayOfMonth.Value > 0 && late >= ForceAfterDays
                           && needed.Any(n => n.reason != "panel yok ya da eski sürüm" && n.reason != "kaybolan yazmalar");
            c.Chunked = c.Auto && Plugin.ChunkedUpdate.Value && !national && !overdue;
            if (c.Auto && Plugin.ChunkedUpdate.Value && needed.Count > 0 && !c.Chunked)
                Plugin.L.LogInfo(national ? "Milli turnuva ödülü: bu güncelleme tek seferde (kilitli) yapılıyor."
                                          : $"Dönem {late} gün gecikti: kalan ligler tek seferde (kilitli) güncelleniyor.");
            Plugin.L.LogInfo($"Durum okuması: {c.Leagues.Count} lig tam okunacak" + (c.Leagues.Count > 0 && c.Chunked ? " (parçalı)" : "")
                             + (skipped.Count > 0 ? $"; okunmayan ({skipped.Count}): {string.Join(", ", skipped)}" : "") + ".");
            StartLeagueReads(c);
        }

        /// <summary>Tam okuma (oyuncular) gerekiyorsa nedeni; gerekmiyorsa null.</summary>
        private string NeedsFullRead(LeagueInfo info, Cycle c, SaveState known, bool inSeason, string why, string season, int interval, Settings s)
        {
            var date = c.Date;
            if (!c.Auto) return "elle güncelleme";
            if (c.FlushNow.Contains(info.Slug)) return "kaybolan yazmalar";
            if (HolidayFiles(c.Save, info.Slug).Length > 0) return "tatil fotoğrafları";
            if (!_panel.HasLeague(info.Key) && SavedPanel(c, info) == null) return "panel yok ya da eski sürüm";
            // Yazma bu kariyerde ilk kez açıldı ve izlerken biriken farklar var (kullanıcı, 07.12.2026: "tüm bu testleri oyuna yaz"):
            // aylık kurala takılmadan hemen okunur ve yazılır (12.08'e kalsa sezonu başlamış ligde farklar sıfırlanıyordu).
            if (c.CanWrite && known != null && known.WritesSince == null && HasPending(known)) return "biriken farklar";
            // Ayda bir (kullanıcı, 01.12.2026: "ayda bir yapsın, her ayın 10'unda"): bu aydaki okuma yapıldıysa başka okuma yok
            // (kapanış, yaz izlemesi, milli ödül, ilk güncelleme hepsi ayın 10'undaki tek okumada).
            if (!MonthlyDue(known, date)) return null;
            if (known?.Season != null && known.LastUpdate != null && known.SeasonClosed != known.Season && season != null && season != known.Season)
                return "kaçan sezon kapanışı";
            if (!inSeason && why == Snapshots.SeasonEndedText && known?.Season != null && known.LastUpdate != null && known.SeasonClosed != known.Season)
                return "sezon kapanışı";
            if (inSeason)
            {
                if (known?.LastUpdate == null || known.Season != season) return "ilk güncelleme";
                if (Plugin.UpdateDayOfMonth.Value > 0) return "güncelleme zamanı";
                if (DateTime.TryParseExact(known.LastUpdate, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                                           System.Globalization.DateTimeStyles.None, out var last) && date >= NextDue(last, interval))
                    return "güncelleme zamanı";
            }
            // Yaz: milli turnuvalar (1 Haziran - 17 Ağustos izleme, sonra ödül) ve kıta kupası ön elemeleri (1 Temmuz - 17 Ağustos).
            if (date >= new DateTime(date.Year, 6, 1) && date < new DateTime(date.Year, s.ContQualEndMonth, s.ContQualEndDay)) return "yaz izlemesi";
            if (Engine.NationalDue(known, date, s)) return "milli turnuva ödülü";
            if (c.CanWrite && !inSeason && known != null && known.Players.Values.Any(st => st.VirtualCa != 0 || st.VirtualPa != 0)) return "bekleyen yazma";
            return null;
        }

        private static string PanelPath(Cycle c, LeagueInfo info) => Path.Combine(Plugin.OutputFolder(), $"panel-{c.Save}-{info.Slug}.json");

        /// <summary>Oturum başı: ligin son kaydedilmiş paneli (panelde yoksa).</summary>
        private void LoadSavedPanel(LeagueInfo info, Cycle c)
        {
            if (_panel.HasLeague(info.Key)) return;
            var loaded = SavedPanel(c, info);
            if (loaded == null) return;
            if (!string.IsNullOrEmpty(loaded.Notice)) loaded.Notice = $"Son güncelleme (kayıtlı): {loaded.Notice}";
            loaded.League = info.Key; loaded.OwnLeague = info.Own;
            _panel.SetData(loaded, showToast: false);
        }

        /// <summary>Kayıtlı panel; yoksa ya da eski sürümle yapılmışsa (ör. "Avrupa" sekmesi yok) null -> yeniden kurulur.</summary>
        private static PanelData SavedPanel(Cycle c, LeagueInfo info)
        {
            string path = PanelPath(c, info);
            if (!File.Exists(path)) return null;
            var loaded = PanelData.FromJson(File.ReadAllText(path));
            return loaded != null && loaded.Version >= PanelDataBuilder.Version ? loaded : null;
        }

        /// <summary>Milli turnuva raporu: kayıtlı panel (oturum başı).</summary>
        private void LoadNationalPanel(Cycle c)
        {
            if (_panel.HasLeague(PanelDataBuilder.NationalKey)) return;
            string path = Path.Combine(Plugin.OutputFolder(), $"{DataNames.Panel}-{c.Save}-{DataNames.International}.json");
            if (!File.Exists(path)) return;
            var loaded = PanelData.FromJson(File.ReadAllText(path));
            if (loaded == null) return;
            loaded.League = PanelDataBuilder.NationalKey; loaded.OwnLeague = false;
            _panel.SetData(loaded, showToast: false);
        }

        // ── Ligler sırayla ──────────────────────────────────────────────

        private void ReadNextLeague()
        {
            var c = _cycle;
            if (c == null) return;
            if (c.Leagues.Count == 0 && c.Retry.Count == 0) { FinishCycle(); return; }
            // Parçalı: her ligden önce oyun hâlâ aynı günde ve boşta mı (Devam'a basıldıysa ara).
            if (c.Chunked && !StillIdle(c, out string why)) { PauseCycle(c, why); return; }
            // Hız (01.12.2026): 3 lig tek okumada (okuma sonundaki bekleme lig başına değil okuma başına bir kez).
            // Eksik okunanlar en sonda tek tek yeniden.
            var batch = new List<LeagueInfo>();
            // Parçalı: ligler tek tek, ama her biri sabırlı (soğuk veri). Boş yuvalar artık beklenmediği için sabır yalnızca oyun
            // gerçekten sustuğunda süre ekler.
            // 07.12.2026 (sonn, Şubat 2030): 20 lig tek okumada (~10.500 oyuncu, ~280 bin değer) 300 sn sınırına takıldı; oyun 8000
            // isteğe yanıt vermeyince kuyruk tıkandı, oyuncuların sezon satırları hiç istenemedi ve üç güncelleme sessizce boş geçti.
            // İlk okuma artık en fazla FirstBatchSize ligle, sabırlı; kalanlar aynı şekilde sırayla.
            bool first = !c.Chunked && c.Leagues.Count > 1;
            bool patient = first || c.Chunked;
            c.FirstReadDone = true;
            if (c.Leagues.Count == 0) batch.Add(c.Retry.Dequeue());
            else while ((first ? batch.Count < FirstBatchSize : batch.Count < LeaguesPerRead) && c.Leagues.Count > 0) batch.Add(c.Leagues.Dequeue());
            int done = c.FullReads - c.Leagues.Count - batch.Count;
            if (c.Chunked)
                _chunkProgress = $"Arka planda güncelleniyor: {string.Join(", ", batch.Select(b => b.Name))} ({Math.Min(done + 1, c.FullReads)}/{c.FullReads} lig, bu durakta)";
            _busyDone = done; _busyBatch = batch.Count; _busyTotal = c.FullReads;
            if (_panel.BusyShown)
            {
                _busyBase = first ? $"Reading {batch.Count} leagues" : c.Leagues.Count == 0 && batch[0].Retried ? $"Reading an incomplete league again: {batch[0].Name}"
                    : $"Leagues {done + 1}-{done + batch.Count}/{c.FullReads}: {string.Join(", ", batch.Select(b => b.Name))}";
                _panel.ShowBusy(_busyBase, CancelCycle);
            }
            var bindings = GameReader.TryGetBindings();
            var spec = Snapshots.BuildLeagues(batch.Select(b => (b.Index, b.Year)).ToList(), Summer(c.Date), prev: batch.Select(b => b.NeedPrev).ToList());
            if (bindings == null || !(patient
                    ? _reader.Start(bindings, _owner, spec, raw => Guard(() => OnBatchRead(raw, batch)), FirstMaxSeconds, FirstStallSeconds)
                    : _reader.Start(bindings, _owner, spec, raw => Guard(() => OnBatchRead(raw, batch)))))
            {
                Plugin.L.LogWarning($"{string.Join(", ", batch.Select(b => b.Key))} okunamadı (okuyucu başlatılamadı); döngü durdu.");
                _cycle = null;
            }
        }

        // 17.11.2031: soğuk veride (ayın ilk okuması) oyun cevapları uzun aralıklarla veriyor; ilk okuma bütün ligleri birlikte ve sabırla
        // ister (FirstStallSeconds boyunca cevap gelmezse bırakır, en fazla FirstMaxSeconds). Tam gelenler doğrudan işlenir, eksikler
        // tek tek yeniden okunur (oyun ısınmış olur, ~4-5 sn). Sıkı tamlık kontrolü ProcessLeague'de.
        // 13.02.2032: 8 sn'lik cevapsız aralıkta ~4450 oyuncunun bütün değerleri düştü (06.12'deki "azaltma" sorunu da buydu) -> 30 sn.
        private const double FirstStallSeconds = 30, FirstMaxSeconds = 300;   // 14.06.2030 kapanışı 180 sn'ye takıldı (579 puan satırı yanıtsız) -> 300
        private const int LeaguesPerRead = 1;
        private const int FirstBatchSize = 7; // 10 lig tek okumada 60-90 sn sorunsuzdu; 20 lig takıldı

        private static int SeasonStartYear(Cycle c, SaveState known)
        {
            int year = c.Date.Month >= 7 ? c.Date.Year : c.Date.Year - 1;
            if (known?.Season != null && known.Season.Length >= 4 && int.TryParse(known.Season.Substring(0, 4), out var y)) year = y;
            return year;
        }

        private void OnBatchRead(GameRecord raw, List<LeagueInfo> batch)
        {
            var c = _cycle;
            if (c == null) return;
            try
            {
                if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date) || date != c.Date)
                {
                    if (c.Chunked) { PauseCycle(c, $"oyun tarihi değişti: {date.Dmy()}"); return; }
                    Plugin.L.LogWarning($"Güncelleme döngüsü durdu: oyun tarihi değişti ({c.Date.Dmy()} -> {date.Dmy()}); oyun boşta kalınca yeniden.");
                    SnapshotIfWritten(c); _cycle = null;
                    _nextAutoCheck = null;
                    return;
                }
                // Yazmadan hemen önce (parçalı): oyun gün işliyorsa ya da maçtaysa bu okuma kullanılmaz.
                if (c.Chunked && !StillIdle(c, out string busyWhy)) { PauseCycle(c, busyWhy); return; }
                // 10.12.2026 denetim: tek seferde güncellemede de (kilit kapalıyken "Devam"a basılmış olabilir) oyun gün işlerken yazılmaz.
                if (!c.Chunked && !StillIdle(c, out string busyWhy2))
                {
                    Plugin.L.LogWarning($"Güncelleme döngüsü durdu: {busyWhy2}; oyun boşta kalınca yeniden.");
                    SnapshotIfWritten(c); _cycle = null; _nextAutoCheck = null;
                    return;
                }
                c.BatchTimedOut = _reader.LastTimedOut;
                var retry = new List<LeagueInfo>();
                for (int i = 0; i < batch.Count; i++)
                {
                    var info = batch[i];
                    try
                    {
                        var league = Snapshots.LeagueRecord(raw, i);
                        string name = league == null ? null : Snapshots.Text(league.Get("Name"));
                        if (league == null || name == null)
                        {
                            // 17.11.2031: okuma boş döndü (oyun meşgul) -> "katalog sırası değişmiş" sanılıp lig atlanıyordu. Eksik okuma sayılır.
                            // 02.12.2031: büyük okumanın hemen ardından yeniden okuma da boş döndü (oyun meşgul) -> boş okuma 3 kez denenir.
                            if (!info.Retried || info.EmptyTries < 3) { info.Retried = true; info.EmptyTries++; c.Retry.Enqueue(info); Plugin.L.LogWarning($"{info.Key}: okuma boş döndü; yeniden okunacak ({info.EmptyTries}/3)."); }
                            else { c.Notes.Add($"{info.Name}: okuma boş, atlandı"); c.Incomplete.Add(info.Name); if (c.Next == null || c.Date.AddDays(1) < c.Next) c.Next = c.Date.AddDays(1); }
                            continue;
                        }
                        if (name != info.Name) { c.Notes.Add($"{info.Key}: katalog sırası değişmiş, atlandı"); continue; }
                        if (league.Items("Stages").Count == 0 && info.Year == null)
                        {
                            // Güncel aşama yok (durum okumasında görülmemişti): o sezonun aşamalarıyla yeniden okunur.
                            info.Year = SeasonStartYear(c, Output.LoadMeta(StatePath(c, info)));
                            retry.Add(info);
                            continue;
                        }
                        ProcessLeague(raw, league, info, c);
                    }
                    catch (Exception e) { Plugin.L.LogWarning($"{info.Key} işlenemedi: {e}"); c.Notes.Add($"{info.Key}: hata"); }
                }
                if (retry.Count > 0)
                {
                    var rest = c.Leagues.ToList();
                    c.Leagues.Clear();
                    foreach (var r in retry) c.Leagues.Enqueue(r);
                    foreach (var r in rest) c.Leagues.Enqueue(r);
                }
            }
            finally
            {
                if (_cycle == c) ReadNextLeague();
            }
        }

        private void OnLeagueRead(GameRecord raw, LeagueInfo info, bool fallbackTried)
        {
            var c = _cycle;
            if (c == null) return;
            bool restarted = false;
            try
            {
                if (c.Chunked && (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var d0) || d0 != c.Date || !StillIdle(c, out _)))
                {
                    PauseCycle(c, "oyun ilerledi");
                    return;
                }
                if (!GameText.TryParseGameDate(raw.Get("CurrentGameDate"), out var date) || date != c.Date)
                {
                    // Oyun ilerledi: bu tarihte yazmak güvenli değil. Döngü durur; ertesi boş günde baştan.
                    Plugin.L.LogWarning($"Güncelleme döngüsü durdu: oyun tarihi değişti ({c.Date.Dmy()} -> {date.Dmy()}); oyun boşta kalınca yeniden.");
                    SnapshotIfWritten(c); _cycle = null;
                    _nextAutoCheck = null;
                    return;
                }
                var league = Snapshots.LeagueRecord(raw);
                string name = league == null ? null : Snapshots.Text(league.Get("Name"));
                if (league == null || name != info.Name)
                {
                    // Katalog sırası değişmiş olabilir (oyun itibarları günceller): bu ligi atla, bir sonraki döngüde yeni katalog.
                    c.Notes.Add($"{info.Key}: katalog sırası değişmiş, atlandı");
                    return;
                }
                if (league.Items("Stages").Count == 0 && !fallbackTried)
                {
                    int year = c.Date.Month >= 7 ? c.Date.Year : c.Date.Year - 1;
                    var known = Output.LoadMeta(StatePath(c, info));
                    if (known?.Season != null && known.Season.Length >= 4 && int.TryParse(known.Season.Substring(0, 4), out var y)) year = y;
                    var bindings = GameReader.TryGetBindings();
                    if (bindings != null && _reader.Start(bindings, _owner, Snapshots.BuildLeague(info.Index, year, Summer(c.Date), info.NeedPrev), r => Guard(() => OnLeagueRead(r, info, true))))
                    {
                        restarted = true;
                        return;
                    }
                }
                ProcessLeague(raw, league, info, c);
            }
            catch (Exception e) { Plugin.L.LogWarning($"{info.Key} işlenemedi: {e}"); c.Notes.Add($"{info.Key}: hata"); }
            finally
            {
                if (!restarted && _cycle == c) ReadNextLeague();
            }
        }

        /// <summary>Milli turnuva dönemi (Haziran-Ağustos): oyuncuların turnuva satırları da okunur.</summary>
        private static bool Summer(DateTime date) => date.Month >= 6 && date.Month <= 8; // tatille Temmuz atlanırsa da son değerler okunsun

        /// <summary>Milli turnuva ödülü bekleyebilecek dönem (okuma Haziran-Eylül, ödül 25 Temmuz'dan sonraki ilk kontrolde).</summary>
        private static bool NationalSeason(DateTime date) => date.Month >= 6 && date.Month <= 9;

        /// <summary>
        /// Sıradaki güncelleme tarihi (kullanıcı, 02.12.2026: "ayda 1 olsun, her ayın 10'u"): General.UpdateDayOfMonth (0 = eski
        /// AutoIntervalDays aralığı). Son güncellemeden en az MinDaysBetweenUpdates gün sonraki ilk ayın o günü. Formül aylık dönemi
        /// telafiyle ~2 eski güncelleme sayar (IntervalDays 18), sezon toplamı aynı kalır.
        /// </summary>
        private static DateTime NextDue(DateTime last, int interval)
        {
            int day = Plugin.UpdateDayOfMonth.Value;
            if (day <= 0) return last.AddDays(interval);
            return Mark(last).AddMonths(EveryMonths);
        }

        /// <summary>
        /// Güncelleme sıklığı: iki ayda bir, çift aylar (kullanıcı, 03.12.2026: "2 aylık yapalım ... ağustos 12, ekim 12, aralık 12,
        /// şubat 12, nisan 12, haziran 12; en az 2 ay istikrar göstersin ki hak etsin"; sonra "uygulamadaki o ayarı çıkar, 2 ayda bir
        /// devam edeceğiz") — ayar değil, sabit.
        /// </summary>
        internal const int EveryMonths = 2;

        /// <summary>Tarihten önceki (ya da o günkü) en yakın güncelleme günü ("ayın 12'si"; iki ayda birde yalnızca çift aylar).</summary>
        private static DateTime Mark(DateTime d)
        {
            int day = Math.Min(Math.Max(Plugin.UpdateDayOfMonth.Value, 1), 28);
            var m = new DateTime(d.Year, d.Month, day);
            if (d.Day < day) m = m.AddMonths(-1);
            while (EveryMonths == 2 && m.Month % 2 != 0) m = m.AddMonths(-1);
            return m;
        }

        /// <summary>Motor ayarları: güncelleme sıklığına göre (iki ayda bir: seri, sakatlık ve dönem eşikleri).</summary>
        internal static Settings NewSettings(int interval) => new Settings
        {
            MinDaysBetweenUpdates = Plugin.MinDaysBetweenUpdates.Value, DryRun = true, IntervalDays = interval, UpdateMonths = EveryMonths,
        }.ApplyImpact(Plugin.Impact?.Value);

        /// <summary>Ayın okuması yapılmadıysa true: son eksiksiz okuma bu ayın 10'undan önceyse (ve bugün 10'u ya da sonrası).</summary>
        private static bool MonthlyDue(SaveState known, DateTime date)
        {
            if (Plugin.UpdateDayOfMonth.Value <= 0 || known == null) return true;
            return !(ParseDate(known.LastRead) is DateTime last) || last < Mark(date);
        }

        private static DateTime? ParseDate(string s) =>
            s != null && DateTime.TryParseExact(s, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                                                System.Globalization.DateTimeStyles.None, out var d) ? d : (DateTime?)null;

        /// <summary>
        /// 11.11.2031: ayın ilk okumasında oyun CA/PA değerlerini (PlayerCurrentAbility/PotentialAbility) çoğu oyuncu için vermiyor,
        /// her lig ikinci kez okunuyordu. CA/PA oyunun belleğinde UID ile kesin ve anında okunur (yazma da oradan): yanıtsız kalanlar
        /// bellekten doldurulur. Sürüm tanınmıyorsa ya da UID yoksa dokunulmaz. Dönüş: doldurulan oyuncu sayısı.
        /// </summary>
        /// <summary>Okumanın tamlık göstergeleri; kariyer listesi gelmeyen oyunculara boş liste eklenir (kulüp toplamıyla karışmasın).</summary>
        private static (int Teams, int EmptyTeams, int CaMissing, int NoCareer, int DobMissing) InspectRead(GameRecord league)
        {
            int teams = 0, empty = 0, ca = 0, noCareer = 0, dob = 0; // ca: oyunun vermediği CA (bilgi), dob: doğum tarihi yok
            void Walk(GameRecord r, bool squad) // squad: kadro listesindeki oyuncu (26.11.2031: kiralık listesi kayıtları oyuncu sayılıyordu)
            {
                if (r.Get("Team.Name") != null)
                {
                    teams++;
                    if (!r.Lists.TryGetValue("Players", out var pl) || pl.Count == 0) empty++;
                }
                if (squad && r.Get("UniqueId") != null)
                {
                    if (r.Get(Snapshots.CaPaths[0]) == null) ca++;
                    if (r.Get("DateOfBirth") == null) dob++;
                    if (!r.Lists.ContainsKey("Career")) { noCareer++; r.Lists["Career"] = new List<GameRecord>(); }
                }
                foreach (var kv in r.Lists.ToList()) foreach (var item in kv.Value) Walk(item, kv.Key == "Players");
            }
            Walk(league, false);
            return (teams, empty, ca, noCareer, dob);
        }

        private static int FillAbilitiesFromMemory(GameRecord league)
        {
            var missing = new List<GameRecord>();
            void Walk(GameRecord r, bool squad)
            {
                if (squad && r.Get("UniqueId") != null && (r.Get(Snapshots.CaPaths[0]) == null || r.Get(Snapshots.PaPaths[0]) == null)) missing.Add(r);
                foreach (var kv in r.Lists) foreach (var item in kv.Value) Walk(item, kv.Key == "Players");
            }
            Walk(league, false);
            if (missing.Count == 0 || !GameMemory.TryVerifyBuild(out _)) return 0;
            var uids = new HashSet<uint>();
            foreach (var r in missing)
                if (uint.TryParse(r.Get("UniqueId"), System.Globalization.NumberStyles.None, System.Globalization.CultureInfo.InvariantCulture, out var u) && u != 0) uids.Add(u);
            Dictionary<uint, long> found;
            try { found = PlayerMemory.Find(uids, out _); }
            catch (Exception e) { Plugin.L.LogWarning("CA/PA bellekten okunamadı: " + e.Message); return 0; }
            int filled = 0;
            foreach (var r in missing)
            {
                if (!uint.TryParse(r.Get("UniqueId"), System.Globalization.NumberStyles.None, System.Globalization.CultureInfo.InvariantCulture, out var u)
                    || !found.TryGetValue(u, out long address) || address == 0) continue;
                try
                {
                    int ca = PlayerMemory.ReadCa(address), pa = PlayerMemory.ReadPa(address);
                    if (ca < 1 || ca > 200) continue;
                    if (r.Get(Snapshots.CaPaths[0]) == null) r.Values[Snapshots.CaPaths[0]] = ca.ToString(System.Globalization.CultureInfo.InvariantCulture);
                    if (r.Get(Snapshots.PaPaths[0]) == null && pa >= 1 && pa <= 200) r.Values[Snapshots.PaPaths[0]] = pa.ToString(System.Globalization.CultureInfo.InvariantCulture);
                    filled++;
                }
                catch (Exception) { }
            }
            return filled;
        }

        /// <summary>
        /// Geriye dönük "Güçlü ayar" (kullanıcı, Mayıs 2032: "mevcut sezonun verisini güçlü ayarla oyna, baştan yaz"): 2031/32'nin
        /// aylık öneri dosyaları yeni eşiklerle yeniden oynatıldı (eski eşiklerle gerçekte olanı 2669/2709 birebir veriyor); oyuncu
        /// başına (güçlü toplam − gerçekte yazılan toplam) retro-&lt;kayıt&gt;-&lt;lig&gt;.csv'de. Bir kez: bekleyen farka (VirtualCa) ve sezon
        /// toplamına eklenir, bu döngünün yazması oyuna geçirir. Aynı ligde aynı adlı iki oyuncu varsa atlanır; CA PA'yı geçmez.
        /// </summary>
        // Haziran 2032: ikinci geriye dönük dosya ("retro2-": büyük takım dengesi + mutlak CA zorluğu + tavanda PA artışı; taban =
        // yazılan kararlar + ilk retro). Uygulananlar RetroApplied'da "|" ile tutulur; dosyalar ad sırasıyla bir kez.
        private bool ApplyRetro(GameRecord league, LeagueInfo info, Cycle c, SaveState known, string statePath)
        {
            bool any = false;
            if (known == null || !c.CanWrite) return false;
            foreach (var prefix in new[] { "retro", "retro2", "retro3" })
            {
                string file = $"{prefix}-{c.Save}-{info.Slug}.csv";
                var done = (known.RetroApplied ?? "").Split('|');
                if (done.Contains(file)) continue;
                // retro3 (2026/27): tekrar yazma hatasının düzeltmesi — oyundaki CA eklentinin kararına eşitlenir; sezon toplamı (karar)
                // zaten doğru olduğu için SeasonNet değişmez, 190 sınırı uygulanmaz (yanlışlıkla düşürüleni geri vermek artış değil).
                any |= ApplyRetroFile(league, info, c, known, statePath, file, correction: prefix == "retro3");
            }
            return any;
        }

        private bool ApplyRetroFile(GameRecord league, LeagueInfo info, Cycle c, SaveState known, string statePath, string file, bool correction = false)
        {
            string path = Path.Combine(Plugin.OutputFolder(), file);
            if (!File.Exists(path)) return false;
            var lines = File.ReadAllLines(path);
            if (lines.Length < 2 || lines[0] != "#sezon " + known.Season) return false; // başka sezonun dosyası: dokunma
            var players = Snapshots.FromGame(league, out _);
            int applied = 0, skipped = 0, up = 0, down = 0;
            foreach (var line in lines.Skip(2))
            {
                var f = line.Split(';');
                if (f.Length < 3 || !int.TryParse(f[2], out int delta) || delta == 0) continue;
                var same = players.Where(p => p.Name == f[0]).ToList();
                if (same.Count != 1 || same[0].CA == null || !known.Players.TryGetValue(same[0].Key, out var st)) { skipped++; continue; }
                var p = same[0];
                int now = p.CA.Value + st.VirtualCa;
                if (correction)
                {
                    if (delta > 0 && p.PA != null) delta = Math.Min(delta, p.PA.Value + st.VirtualPa - now);
                    if (delta < 0) delta = Math.Max(delta, 1 - now);
                    if (delta == 0) { skipped++; continue; }
                    st.VirtualCa += delta;
                    applied++; if (delta > 0) up += delta; else down += delta;
                    continue;
                }
                if (delta > 0 && p.PA != null)
                {
                    // Tavanda iyi oynayanın PA'sı da yükselir (aynı kural); PA en fazla 200.
                    int pa = p.PA.Value + st.VirtualPa;
                    delta = Math.Min(delta, Math.Max(0, new Settings().UpBlockCa - now)); // 190 ve üstü artış yok
                    if (delta <= 0) { skipped++; continue; }
                    if (now + delta > pa) st.VirtualPa += now + delta - pa;
                }
                if (delta < 0) delta = Math.Max(delta, 1 - now);
                if (delta == 0) { skipped++; continue; }
                st.VirtualCa += delta;
                st.SeasonNet += delta;
                applied++; if (delta > 0) up += delta; else down += delta;
            }
            known.RetroApplied = string.IsNullOrEmpty(known.RetroApplied) ? file : known.RetroApplied + "|" + file;
            Output.SaveState(statePath, known);
            Plugin.L.LogInfo($"{info.Key}: geriye dönük {file} uygulandı: {applied} oyuncu (+{up} / {down}), {skipped} atlandı; bu döngüde oyuna yazılır.");
            c.Notes.Add($"{info.Name}: geriye dönük düzeltme {applied} oyuncu");
            return applied > 0;
        }

        private string _panelSave; // panellerin ait olduğu kariyer öneki

        /// <summary>Panel başlığının altı: son güncelleme (liglerin en son LastUpdate'i) ve sıradaki güncelleme tarihi.</summary>
        private void ShowSchedule(Cycle c)
        {
            DateTime? last = null;
            foreach (var f in OwnFiles(Plugin.OutputFolder(), DataNames.State, c.Save))
            {
                var d = ParseDate(Output.LoadMeta(f)?.LastUpdate);
                if (d != null && (last == null || d > last)) last = d;
            }
            var monthly = Plugin.UpdateDayOfMonth.Value > 0 ? NextDue(c.Date, 18) : c.Date.AddDays(18);
            DateTime next = c.Next != null && c.Next.Value < monthly ? c.Next.Value : monthly;
            string[] ay = { "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık" };
            string tr(DateTime d) => $"{d.Day} {ay[d.Month - 1]} {d.Year}";
            _panel.SetSchedule((last == null ? "Henüz güncelleme yapılmadı" : $"Son güncelleme: {tr(last.Value)}")
                               + $"   ·   Sıradaki güncelleme: {tr(next)}");
        }
        // Kariyer başına tam tutulan son kopyalar. 04.12.2026: parçalı güncellemede bir dönem birkaç güne yayılabildiği için 36 -> 72;
        // 05.12.2026 (disk: kariyer başına ~6 GB): 16 (yaklaşık son 8-12 ay); daha eskilerden yalnızca sezon sonları (PruneSnapshots).
        private const int SnapshotKeep = 16;
        private const int SeasonEndKeep = 6;

        private static string[] CareerFiles(string folder, string save) =>
            OwnFiles(folder, DataNames.State, save).Concat(OwnFiles(folder, "panel", save)).ToArray();

        /// <summary>Bu önekle başlayıp devamı "-" olan başka kariyerlerin önekleri (kariyerler.txt). Bunların dosyaları bu kariyerin değildir.</summary>
        private static List<string> OtherCareers(string folder, string save)
        {
            try
            {
                string map = Path.Combine(folder, DataNames.CareersFile);
                if (File.Exists(map))
                    return File.ReadAllLines(map).Select(l => l.Split(';'))
                               .Where(x => x.Length >= 2 && !string.Equals(x[1], save, StringComparison.OrdinalIgnoreCase) && x[1].StartsWith(save + "-", StringComparison.OrdinalIgnoreCase))
                               .Select(x => x[1]).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
            }
            catch (Exception) { }
            return new List<string>();
        }

        /// <summary>Geri alma arşivindeki geçmiş kopyalarının tarihleri.</summary>
        private static List<DateTime> ArchiveDates(string archive)
        {
            string hist = Path.Combine(archive, DataNames.History);
            try
            {
                return Directory.Exists(hist)
                    ? Directory.GetDirectories(hist).Select(d => ParseDate(Path.GetFileName(d))).Where(d => d != null).Select(d => d.Value).ToList()
                    : new List<DateTime>();
            }
            catch (Exception) { return new List<DateTime>(); }
        }

        private static DateTime ArchiveNewest(string archive) { var d = ArchiveDates(archive); return d.Count > 0 ? d.Max() : DateTime.MinValue; }

        /// <summary>
        /// Kariyerin "tür-önek-*.json" dosyaları. Araştırma (01.12.2026): "X" deseni aynı adlı ikinci kariyerin ("X-kimlik")
        /// dosyalarını da yakalıyordu -> geri alma denetimi öbür kariyerin dosyalarını taşıyabiliyordu. kariyerler.txt'deki daha uzun önekler hariç.
        /// </summary>
        private static string[] OwnFiles(string folder, string kind, string save)
        {
            var others = OtherCareers(Plugin.OutputFolder(), save).Select(o => $"{kind}-{o}-").ToList();
            return Directory.GetFiles(folder, $"{kind}-{save}-*.json")
                .Where(f => { string n = Path.GetFileName(f); return !others.Any(o => n.StartsWith(o, StringComparison.OrdinalIgnoreCase)); }).ToArray();
        }

        /// <summary>Döngü sonunda kariyerin durum ve panel dosyalarının kopyası: gecmis/&lt;önek&gt;/&lt;oyun tarihi&gt;/.</summary>
        private static void SnapshotStates(Cycle c)
        {
            string folder = Plugin.OutputFolder();
            string root = Path.Combine(folder, DataNames.History, c.Save);
            string dir = Path.Combine(root, c.Date.Iso());
            Directory.CreateDirectory(dir);
            foreach (var f in CareerFiles(folder, c.Save)) SnapshotStore.Save(f, dir); // sıkıştırılmış (~10 kat küçük)
            PruneSnapshots(root);
            StartDiskTidy(); // eski biçimdeki kopyalar arka planda
        }

        /// <summary>
        /// Denetim (05.12.2026): kopya başına ~80 MB (3. sezonda; durum dosyaları büyüyor), 72 kopya = kariyer başına ~6 GB, oyunun
        /// kurulum klasöründe. Artık son <see cref="SnapshotKeep"/> kopya (kayıt geri alınınca dönülecek yakın geçmiş) tam tutulur;
        /// daha eskilerden yalnızca her sezonun son (Temmuz dışı) kopyası kalır: sezon raporu onu okur (PanelReport.Files ile aynı
        /// kural), çok eskiye geri alınan kayıt da o sezon sonuna döner.
        /// </summary>
        private static int _tidyRunning;

        /// <summary>
        /// Disk düzeni (07.12.2026): eski sürümün sıkıştırılmamış geçmiş kopyaları ve geri alma arşivleri arka planda sıkıştırılır
        /// (oturum başına bir kez ve her geri almadan sonra). Oyunun iş parçacığına dokunmaz; yalnızca dosya.
        /// </summary>
        internal static void StartDiskTidy()
        {
            if (System.Threading.Interlocked.Exchange(ref _tidyRunning, 1) == 1) return;
            string folder = Plugin.OutputFolder();
            System.Threading.Tasks.Task.Run(() =>
            {
                try
                {
                    long saved = 0;
                    var dirs = new List<string>();
                    string hist = Path.Combine(folder, DataNames.History);
                    if (Directory.Exists(hist)) dirs.AddRange(Directory.GetDirectories(hist));
                    string bk = Path.Combine(folder, DataNames.Backup);
                    if (Directory.Exists(bk))
                    {
                        // Arşiv sınırı bütün kariyerlere (yalnızca geri alma anında değil): kariyer başına en yeni 2, 60 günden eskisi silinir.
                        var re = new System.Text.RegularExpressions.Regex(@"^(.+)-rollback-\d{8}-\d{6}$");
                        foreach (var g in Directory.GetDirectories(bk, "*-rollback-*").Select(d => (d, m: re.Match(Path.GetFileName(d))))
                                                   .Where(x => x.m.Success).GroupBy(x => x.m.Groups[1].Value))
                            lock (SnapshotStore.Gate) PruneRevertArchives(folder, g.Key, tidy: false);
                        dirs.AddRange(Directory.GetDirectories(bk, "*-rollback-*"));
                    }
                    foreach (var d in dirs) saved += SnapshotStore.CompressFolder(d);
                    if (saved > 1 << 20) Plugin.L.LogInfo($"Disk düzeni: geçmiş kopyalar sıkıştırıldı, {saved / (1 << 20):N0} MB yer açıldı.");
                }
                catch (Exception e) { Plugin.L.LogWarning("Disk düzeni yapılamadı: " + e.Message); }
                finally { System.Threading.Interlocked.Exchange(ref _tidyRunning, 0); }
            });
        }

        private static void PruneSnapshots(string root)
        {
            try
            {
                var dirs = Directory.GetDirectories(root).Select(d => (d, t: ParseDate(Path.GetFileName(d))))
                                    .Where(x => x.t != null).OrderByDescending(x => x.t.Value).ToList();
                var keep = new HashSet<string>(dirs.Take(SnapshotKeep).Select(x => x.d), StringComparer.OrdinalIgnoreCase);
                // Sezon sonları: son 6 sezonunki (10.12.2026 denetim, disk: sezon başına 15–20 MB sınırsız birikiyordu).
                foreach (var g in dirs.Where(x => x.t.Value.Month != 7).GroupBy(x => x.t.Value.Month >= 8 ? x.t.Value.Year : x.t.Value.Year - 1).Take(SeasonEndKeep))
                    keep.Add(g.First().d); // azalan sırada: sezonun en son kopyası
                foreach (var (d, _) in dirs)
                    if (!keep.Contains(d)) lock (SnapshotStore.Gate) try { Directory.Delete(d, true); } catch (Exception) { } // sıkıştırma aynı klasörde çalışmasın
            }
            catch (Exception e) { Plugin.L.LogWarning("Geçmiş kopyaları temizlenemedi: " + e.Message); }
        }

        /// <summary>
        /// Geri alma arşivleri (yedek/&lt;önek&gt;-rollback-*): bırakılan zaman çizgisinin verisi, yalnızca elle kurtarma için.
        /// 07.12.2026 denetimi: tek arşiv 2,2 GB'a çıkıyordu. Artık sıkıştırılır; kariyer başına en yeni 2'si kalır, 60 günden
        /// eskisi (en yenisi hariç) silinir.
        /// </summary>
        private static void PruneRevertArchives(string folder, string save, bool tidy = true)
        {
            try
            {
                string dir = Path.Combine(folder, DataNames.Backup);
                if (!Directory.Exists(dir)) return;
                var archives = Directory.GetDirectories(dir, $"{save}-rollback-*")
                    .Where(d => System.Text.RegularExpressions.Regex.IsMatch(Path.GetFileName(d), "^" + System.Text.RegularExpressions.Regex.Escape(save) + @"-rollback-\d{8}-\d{6}$"))
                    .OrderByDescending(d => d, StringComparer.Ordinal).ToList();
                string furthest = archives.OrderByDescending(ArchiveNewest).FirstOrDefault();
                for (int i = 0; i < archives.Count; i++)
                {
                    // Yaş arşivin adındaki zamandan (sıkıştırma klasörün yazma zamanını yeniler). En ileri oyun tarihli arşiv hiç silinmez
                    // (10.12.2026 denetim: üç kez geri alınınca en ileri zaman çizgisinin tek kopyası siliniyordu; RestoreForward onu arar).
                    DateTime made = DateTime.TryParseExact(Path.GetFileName(archives[i]).Substring(save.Length + "-rollback-".Length), "yyyyMMdd-HHmmss",
                        System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out var mt) ? mt : Directory.GetCreationTime(archives[i]);
                    bool old = i >= 2 || (i >= 1 && made < DateTime.Now.AddDays(-60));
                    if (old && archives[i] != furthest) { try { Directory.Delete(archives[i], true); } catch (Exception) { } }
                }
                // Sıkıştırma arka planda (2 GB'lık arşiv oyunu saniyelerce dondurmasın).
                if (tidy) StartDiskTidy();
            }
            catch (Exception) { }
        }

        private const string ForkFile = "fork.date"; // geri alma arşivinde ayrılma tarihi (sıkıştırılmaz: .json/.csv/.txt değil)

        /// <summary>
        /// Yeni kayda geri dönüş (10.12.2026 denetim): eski bir kayıt yüklenince ilerideki veri arşive gidiyordu; sonra yeni kayda
        /// dönülünce hiçbir şey geri gelmiyor, FMDY eski kopyadan devam ediyordu. Oyun tarihi FMDY verisinin bir güncelleme
        /// aralığından fazla ilerisindeyse (sürekli oynayışta veri en fazla ~2 ay geride kalır) ve bir geri alma arşivinin verisi oyun
        /// tarihine yakın ve ondan ileri değilse iki zaman çizgisi yer değiştirir: şimdiki veri yeni bir arşive, arşivdeki veri geri.
        /// </summary>
        private void RestoreForward(Cycle c)
        {
            string folder = Plugin.OutputFolder();
            DateTime? current = null;
            foreach (var f in OwnFiles(folder, DataNames.State, c.Save))
            {
                var st = Output.LoadMeta(f);
                var seen = ParseDate(st?.LastRead) ?? ParseDate(st?.LastUpdate);
                if (seen != null && (current == null || seen > current)) current = seen;
            }
            const int Gap = 75;
            if (current != null && (c.Date - current.Value).TotalDays <= Gap) return;
            string bkRoot = Path.Combine(folder, DataNames.Backup);
            if (!Directory.Exists(bkRoot)) return;
            var re = new System.Text.RegularExpressions.Regex("^" + System.Text.RegularExpressions.Regex.Escape(c.Save) + @"-rollback-\d{8}-\d{6}$");
            string pick = null, bk = null; DateTime pickNewest = DateTime.MinValue, pickFork = DateTime.MinValue;
            // Seçim ve taşıma tek kilit altında (10.12.2026 denetim): arka plan temizliği seçilen arşivi taşıma sırasında silemesin.
            lock (SnapshotStore.Gate)
            {
                foreach (var a in Directory.GetDirectories(bkRoot, $"{c.Save}-rollback-*").Where(d => re.IsMatch(Path.GetFileName(d))))
                {
                    var dates = ArchiveDates(a);
                    if (dates.Count == 0) continue;
                    DateTime newest = dates.Max();
                    if (newest > c.Date || (c.Date - newest).TotalDays > Gap || (current != null && newest <= current.Value)) continue;
                    DateTime fork = File.Exists(Path.Combine(a, ForkFile)) && ParseDate(File.ReadAllText(Path.Combine(a, ForkFile)).Trim()) is DateTime fd
                        ? fd : dates.Min().AddDays(-1);
                    if (newest > pickNewest) { pick = a; pickNewest = newest; pickFork = fork; }
                }
                if (pick == null) return;

                // 1) Şimdiki zaman çizgisi yeni arşive (ayrılmadan sonraki verisi). Yarıda hata olursa her şey geri taşınır.
                string root = Path.Combine(folder, DataNames.History, c.Save);
                bk = Path.Combine(bkRoot, $"{c.Save}-rollback-{DateTime.Now.Stamp()}");
                var moved = new List<(string from, string to, bool dir)>();
                var restored = new List<(string path, bool dir)>();
                try
                {
                    Directory.CreateDirectory(bk);
                    File.WriteAllText(Path.Combine(bk, ForkFile), pickFork.Iso());
                    foreach (var f in CareerFiles(folder, c.Save)) { string to = Path.Combine(bk, Path.GetFileName(f)); File.Move(f, to); moved.Add((f, to, false)); }
                    if (Directory.Exists(root))
                        foreach (var d in Directory.GetDirectories(root).Where(d => ParseDate(Path.GetFileName(d)) is DateTime t && t > pickFork))
                        {
                            Directory.CreateDirectory(Path.Combine(bk, DataNames.History));
                            string to = Path.Combine(bk, DataNames.History, Path.GetFileName(d));
                            Directory.Move(d, to); moved.Add((d, to, true));
                        }
                    var others = OtherCareers(folder, c.Save);
                    foreach (var kind in new[] { DataNames.Decisions, DataNames.Written, DataNames.Summary })
                        foreach (var f in Directory.GetFiles(folder, $"{kind}-{c.Save}-*"))
                        {
                            string n = Path.GetFileName(f);
                            if (others.Any(o => n.StartsWith($"{kind}-{o}-", StringComparison.Ordinal))) continue; // aynı adla başlayan başka kariyer
                            var m = System.Text.RegularExpressions.Regex.Match(n, @"(\d{4}-\d{2}-\d{2})(-preview)?\.(csv|txt)$");
                            if (m.Success && ParseDate(m.Groups[1].Value) is DateTime fd && fd > pickFork) { string to = Path.Combine(bk, n); File.Move(f, to); moved.Add((f, to, false)); }
                        }

                    // 2) Arşivdeki zaman çizgisi geri (sıkıştırılmış dosyalar açılır).
                    foreach (var f in Directory.GetFiles(pick))
                    {
                        string name = SnapshotStore.LogicalName(f);
                        if (name == ForkFile || name.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase)) continue;
                        string to = Path.Combine(folder, name);
                        SnapshotStore.Restore(f, to); restored.Add((to, false));
                    }
                    string hist = Path.Combine(pick, DataNames.History);
                    if (Directory.Exists(hist))
                    {
                        Directory.CreateDirectory(root);
                        foreach (var d in Directory.GetDirectories(hist))
                        {
                            string target = Path.Combine(root, Path.GetFileName(d));
                            if (!Directory.Exists(target)) { Directory.Move(d, target); moved.Add((d, target, true)); restored.Add((target, true)); }
                        }
                    }
                }
                catch (Exception e)
                {
                    // Geri sar: açılan dosyalar silinir, taşınanlar yerine döner (ters sırada); FMDY şimdiki veriyle devam eder.
                    foreach (var (path, dir) in restored.Where(r => !r.dir)) try { File.Delete(path); } catch (Exception) { }
                    for (int i = moved.Count - 1; i >= 0; i--)
                        try { if (moved[i].dir) Directory.Move(moved[i].to, moved[i].from); else File.Move(moved[i].to, moved[i].from, true); } catch (Exception) { }
                    try { if (Directory.GetFiles(bk, "*", SearchOption.AllDirectories).All(f => Path.GetFileName(f) == ForkFile)) Directory.Delete(bk, true); } catch (Exception) { }
                    Plugin.L.LogWarning("Daha yeni kayda dönüş: eski veri geri yüklenemedi, şimdiki veriyle devam ediliyor: " + e.Message);
                    return;
                }
                try { Directory.Delete(pick, true); } catch (Exception) { }
            }
            PruneRevertArchives(folder, c.Save);
            Plugin.L.LogInfo($"FMDY: daha yeni bir kayda dönülmüş (eklenti verisi {current.Dmy()}, oyun {c.Date.Dmy()}); "
                             + $"o zaman çizgisinin verisi ({pickNewest.Dmy()}) geri yüklendi. Bırakılan veri: {bk}");
            _panel.ClearLeagues();
            _panel.ShowSummaryToast($"FMDY: you went back to a later save. FMDY switched back to its data from that save (last update {pickNewest.Dmy()}) and carries on from there.", important: true);
        }

        /// <summary>
        /// Kayıt geri alınmışsa (herhangi bir ligin LastRead/LastUpdate'i oyun tarihinden sonra): mevcut dosyalar yedek/'e taşınır,
        /// tarihi oyun tarihinden sonra olmayan en son kopya geri yüklenir; kopya yoksa kariyer sıfırdan başlar.
        /// </summary>
        private void RestoreIfReverted(Cycle c)
        {
            string folder = Plugin.OutputFolder();
            DateTime? ahead = null;
            foreach (var f in OwnFiles(folder, DataNames.State, c.Save))
            {
                var st = Output.LoadMeta(f);
                var seen = ParseDate(st?.LastRead) ?? ParseDate(st?.LastUpdate);
                if (seen != null && seen.Value > c.Date && (ahead == null || seen > ahead)) ahead = seen;
            }
            if (ahead == null) { if (c.AfterLoad) RestoreForward(c); _sinceLoad = false; return; }
            _sinceLoad = false;
            string bk = Path.Combine(folder, DataNames.Backup, $"{c.Save}-rollback-{DateTime.Now.Stamp()}");
            Directory.CreateDirectory(bk);
            File.WriteAllText(Path.Combine(bk, ForkFile), c.Date.Iso()); // ayrılma tarihi: yeni kayda dönülünce (RestoreForward) sınır
            foreach (var f in CareerFiles(folder, c.Save)) File.Move(f, Path.Combine(bk, Path.GetFileName(f)));
            string root = Path.Combine(folder, DataNames.History, c.Save);
            // Eski zaman çizgisinin ilerideki verisi de arşive (kullanıcı, 03.12.2026: "save geriye alıyorum, baştan ilerleteceğim tüm
            // sezonları"): oyun tarihinden sonraki anlık görüntüler ve tarihli dosyalar (oneriler/yazilanlar/ozet) yerinde kalırsa yeni
            // ilerleyişin dosyalarıyla karışır (sezon raporu eski Haziran görüntüsünü seçer, incelemeler iki ilerleyişi birlikte sayar).
            try
            {
                if (Directory.Exists(root))
                    lock (SnapshotStore.Gate) // arka plan sıkıştırması taşınan klasörde dosya açık tutmasın
                        foreach (var d in Directory.GetDirectories(root).Where(d => ParseDate(Path.GetFileName(d)) is DateTime t && t > c.Date))
                        {
                            Directory.CreateDirectory(Path.Combine(bk, DataNames.History));
                            Directory.Move(d, Path.Combine(bk, DataNames.History, Path.GetFileName(d)));
                        }
                var others = new List<string>();
                string map = Path.Combine(folder, DataNames.CareersFile);
                if (File.Exists(map))
                    others = File.ReadAllLines(map).Select(l => l.Split(';')).Where(x => x.Length >= 2 && x[1] != c.Save && x[1].StartsWith(c.Save + "-", StringComparison.Ordinal))
                                 .Select(x => x[1]).ToList();
                foreach (var kind in new[] { DataNames.Decisions, DataNames.Written, DataNames.Summary })
                    foreach (var f in Directory.GetFiles(folder, $"{kind}-{c.Save}-*"))
                    {
                        string n = Path.GetFileName(f);
                        if (others.Any(o => n.StartsWith($"{kind}-{o}-", StringComparison.Ordinal))) continue; // aynı adla başlayan başka kariyer
                        var m = System.Text.RegularExpressions.Regex.Match(n, @"(\d{4}-\d{2}-\d{2})(-preview)?\.(csv|txt)$");
                        if (m.Success && ParseDate(m.Groups[1].Value) is DateTime fd && fd > c.Date) File.Move(f, Path.Combine(bk, n));
                    }
            }
            catch (Exception e) { Plugin.L.LogWarning("Geri alma: ilerideki dosyalar arşivlenemedi: " + e.Message); }
            PruneRevertArchives(folder, c.Save);
            string pick = Directory.Exists(root)
                ? Directory.GetDirectories(root).Where(d => ParseDate(Path.GetFileName(d)) is DateTime t && t <= c.Date)
                           .OrderByDescending(d => d, StringComparer.Ordinal).FirstOrDefault()
                : null;
            string msg;
            if (pick != null)
            {
                lock (SnapshotStore.Gate) // arka plan sıkıştırması dosyayı tam bu anda .gz'ye çevirmesin
                    foreach (var f in Directory.GetFiles(pick).Where(f => !f.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase)))
                        SnapshotStore.Restore(f, Path.Combine(folder, SnapshotStore.LogicalName(f)));
                msg = $"FMDY: kayıt geri alınmış (eklenti verisi {ahead.Dmy()} tarihindeydi, oyun {c.Date.Dmy()}). "
                      + $"Eklenti verisi {Path.GetFileName(pick)} kopyasına döndürüldü; kaldığı yerden devam ediyor.";
            }
            else
                msg = $"FMDY: kayıt geri alınmış (eklenti verisi {ahead.Dmy()}, oyun {c.Date.Dmy()}); uygun kopya yok, bu kariyer için sıfırdan başlanıyor.";
            Plugin.L.LogInfo(msg + $" Eski veri: {bk}");
            _panel.ClearLeagues(); // geri yüklenen kopyanın panelleri bu döngüde yeniden yüklenir
            _panel.ShowSummaryToast(pick != null
                ? $"FMDY: you loaded an older save (FMDY data was at {ahead.Dmy()}, the game is at {c.Date.Dmy()}). FMDY went back to its copy from {Path.GetFileName(pick)} and carries on from there."
                : $"FMDY: you loaded an older save (FMDY data {ahead.Dmy()}, game {c.Date.Dmy()}). No matching copy, so FMDY starts this career from scratch.", important: true);
        }

        /// <summary>
        /// Oyuncu sayfası için aylık kayıtları bu sezonun öneri dosyalarından bir kez doldurur (kayıt tutulmaya başlamadan önceki aylar):
        /// sezonluk maç/dakika/puan farklarından dönem değerleri, beklenti ve o güncellemedeki değişim. Aynı adlı iki oyuncu atlanır.
        /// </summary>
        private static void BackfillHistory(Cycle c, LeagueInfo info, SaveState known)
        {
            if (known.Season == null || known.Season.Length < 4 || !int.TryParse(known.Season.Substring(0, 4), out int y0)) return;
            DateTime from = new DateTime(y0, 7, 1), to = new DateTime(y0 + 1, 7, 1);
            var byName = known.Players.GroupBy(kv => kv.Value.Name).Where(g => g.Key != null && g.Count() == 1).ToDictionary(g => g.Key, g => g.First().Value);
            var files = Directory.GetFiles(Plugin.OutputFolder(), $"{DataNames.Decisions}-{c.Save}-{info.Slug}-*.csv")
                .Where(f => !f.Contains("-preview."))
                .Select(f => (f, d: ParseDate(System.Text.RegularExpressions.Regex.Match(Path.GetFileName(f), @"\d{4}-\d{2}-\d{2}").Value)))
                .Where(x => x.d != null && x.d.Value >= from && x.d.Value < to).OrderBy(x => x.d).ToList();
            var prev = new Dictionary<string, (int apps, int min, double sum)>();
            var added = new Dictionary<PlayerState, List<MonthRecord>>();
            foreach (var (file, date) in files)
            {
                var lines = File.ReadAllLines(file);
                if (lines.Length < 2) continue;
                var head = SplitCsv(lines[0]);
                int Col(string n) => Array.IndexOf(head, n);
                int iName = Col("Oyuncu"), iApps = Col("Maç(sezon)"), iMin = Col("Dakika(sezon)"), iRat = Col("Puan(sezon)"), iExp = Col("Beklenti"), iD = Col("ΔCA");
                if (iName < 0 || iApps < 0 || iRat < 0) continue;
                foreach (var line in lines.Skip(1))
                {
                    var f = SplitCsv(line);
                    if (f.Length <= Math.Max(iApps, iRat) || !byName.TryGetValue(f[iName], out var st)) continue;
                    int apps = int.TryParse(f[iApps], out var a) ? a : 0, min = iMin >= 0 && int.TryParse(f[iMin], out var m) ? m : 0;
                    double rat = double.TryParse(f[iRat].Replace(",", "."), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var rr) ? rr : 0;
                    double? exp = iExp >= 0 && double.TryParse(f[iExp].Replace(",", "."), System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var ee) ? ee : (double?)null;
                    int delta = iD >= 0 && int.TryParse(f[iD].Replace("+", "").Replace("−", "-"), out var dd) ? dd : 0;
                    var p0 = prev.TryGetValue(f[iName], out var pv) ? pv : (apps: 0, min: 0, sum: 0.0);
                    int dApps = apps - p0.apps;
                    double sum = rat * apps;
                    prev[f[iName]] = (apps, min, sum);
                    if (dApps < 0) continue; // transfer vb.: sayaç geri gitti
                    if (dApps == 0 && delta == 0) continue;
                    var rec = new MonthRecord
                    {
                        Date = date.Value.Iso(), Apps = dApps, Minutes = Math.Max(0, min - p0.min),
                        Rating = dApps > 0 && (sum - p0.sum) / dApps is double rv && rv >= 3.0 && rv <= 10.0 ? rv : 0, Expected = exp, Delta = delta,
                    };
                    if (!added.TryGetValue(st, out var list)) added[st] = list = new List<MonthRecord>();
                    list.Add(rec);
                }
            }
            int players = 0;
            foreach (var kv in added)
            {
                var have = new HashSet<string>(kv.Key.History.Select(h => h.Date));
                foreach (var rec in kv.Value.Where(r => !have.Contains(r.Date))) kv.Key.History.Add(rec);
                kv.Key.History = kv.Key.History.OrderByDescending(h => h.Date, StringComparer.Ordinal).Take(24).ToList();
                players++;
            }
            Plugin.L.LogInfo($"{info.Key}: aylık kayıtlar {files.Count} güncelleme dosyasından dolduruldu ({players} oyuncu).");
        }

        private static string[] SplitCsv(string line)
        {
            var cells = new List<string>(); var sb = new StringBuilder(); bool q = false;
            for (int i = 0; i < line.Length; i++)
            {
                char ch = line[i];
                if (q) { if (ch == '"') { if (i + 1 < line.Length && line[i + 1] == '"') { sb.Append('"'); i++; } else q = false; } else sb.Append(ch); }
                else if (ch == '"') q = true;
                else if (ch == ';') { cells.Add(sb.ToString()); sb.Clear(); }
                else sb.Append(ch);
            }
            cells.Add(sb.ToString());
            return cells.ToArray();
        }

        /// <summary>
        /// Lig değiştiren oyuncu (yayın raporu, YÜKSEK risk; 2aytest'te Yunus Akgün: Süper Lig +2, sonra Premier League +5): oyuncunun
        /// bilgisi lig dosyasında tutulduğu için yeni ligde sıfırdan başlıyordu. Oyuncunun izlenen başka bir ligdeki kaydı şu an oynadığı
        /// lige taşınır; toplam her zaman tek dosyada durur, sınırlar kariyer genelinde işler. Eşleşme: anahtar (ad|doğum tarihi) ya da
        /// oyun kimliği (kimlikler çelişirse eşleşme yok).
        /// - Sezon toplamı (SeasonNet, SeasonPaRaised): yalnızca iki dosya aynı sezondaysa (henüz devredilmemiş sezon dahil:
        ///   10.12.2026 denetim, yaz transferinde ikisi de geçen sezondaydı ve hiçbir şey taşınmıyordu; devir taşınan toplamla yapılır).
        /// - Kalıcı bilgi (10.12.2026 denetim): oyuncu bu lige yeni geldiyse (bu dosyada yok ya da kaydı eskinin kaydından eski)
        ///   oyuncu sayfası geçmişi, üst üste kötü sezon, genç PA kesintisi, milli turnuva kayıtları ve bekleyen değişiklik de taşınır;
        ///   eski kayıt silinir. Eski ligde kiralık olarak duran oyuncu (LoanedOut) taşınmaz (hâlâ o kulübün oyuncusu).
        /// </summary>
        private void CarrySeasonTotals(Cycle c, LeagueInfo info, List<PlayerSnapshot> players, SaveState state, string statePath, string season)
        {
            string mySeason = state.Season ?? season; // bu dosyanın (henüz devredilmemiş olabilir) sezonu
            // Diğer liglerdeki adaylar (döngü başına bir kez taranır; dosya taşıma anında yeniden okunup doğrulanır).
            c.SeasonCarry ??= BuildCarryIndex(c.Save);
            if (c.SeasonCarry.Count == 0) return;
            var byKey = players.ToDictionary(p => p.Key, p => p);
            var byUid = players.Where(p => p.Uid != 0).GroupBy(p => p.Uid).Where(g => g.Count() == 1).ToDictionary(g => g.Key, g => g.First());
            var moves = new List<(string Path, string OldKey, PlayerSnapshot P, string Seen)>();
            foreach (var e in c.SeasonCarry)
            {
                if (string.Equals(e.Path, statePath, StringComparison.OrdinalIgnoreCase)) continue;
                PlayerSnapshot p = byKey.TryGetValue(e.Key, out var pk) ? pk : (e.Uid != 0 && byUid.TryGetValue(e.Uid, out var pu) ? pu : null);
                if (p == null || p.OutsideLeague) continue;
                if (e.Uid != 0 && p.Uid != 0 && e.Uid != p.Uid) continue; // aynı ad|doğum tarihi, başka oyuncu
                // Taşınacak toplamı yok ve buradaki kaydı daha yeni: dosyayı açmaya gerek yok (eski ligde kalan küme düşen/çıkan kadrolar).
                if (!e.Totals && state.Players.TryGetValue(p.Key, out var mineSt) && string.CompareOrdinal(Seen(mineSt) ?? "", e.Seen ?? "") >= 0) continue;
                moves.Add((e.Path, e.Key, p, e.Seen));
            }
            // Aynı oyuncu birden çok başka ligde kayıtlıysa yalnızca en son görüldüğü yerden kalıcı bilgi alınır.
            var newest = moves.GroupBy(m => m.P.Key).ToDictionary(g => g.Key, g => g.OrderByDescending(m => m.Seen ?? "", StringComparer.Ordinal).First().Path);
            var pendingPaths = new HashSet<string>(c.Leagues.Select(l => StatePath(c, l)), StringComparer.OrdinalIgnoreCase);
            int moved = 0;
            foreach (var group in moves.GroupBy(m => m.Path))
            {
                // Bu döngüde milli ödül için bellekte tutulan dosya (10.12.2026 denetim): ondan alınan oyuncu, döngü sonunda bellekteki
                // eski hal kaydedilince geri geliyordu (iki ligde birden). Aynı nesne üstünde çalışılır.
                var other = c.National.FirstOrDefault(n => string.Equals(n.statePath, group.Key, StringComparison.OrdinalIgnoreCase)).state
                            ?? Output.LoadState(group.Key);
                if (other == null) continue;
                // Kaynak ligi bu döngüde henüz işlenmediyse oyuncu yalnızca kiralık gelmiş olabilir (ana ligi okununca LoanedOut olur):
                // kalıcı kayıt bu kez taşınmaz (10.12.2026 denetim: kiralık başlarken ana ligin kaydı alınıp siliniyordu).
                bool sourcePending = pendingPaths.Contains(group.Key);
                bool sameSeason = other.Season == mySeason;
                bool changed = false;
                foreach (var m in group)
                {
                    if (!other.Players.TryGetValue(m.OldKey, out var from) || from.LoanedOut) continue;
                    state.Players.TryGetValue(m.P.Key, out var to);
                    string toSeen = to == null ? null : Seen(to), fromSeen = Seen(from);
                    bool arrival = !sourcePending && newest[m.P.Key] == group.Key
                                   && (to == null || string.CompareOrdinal(toSeen ?? "", fromSeen ?? "") < 0);
                    bool totals = sameSeason && (from.SeasonNet != 0 || from.SeasonPaRaised != 0);
                    if (!arrival && !totals && !(from.TrialNet != 0 || from.PaCut != 0)) continue;
                    if (to == null) state.Players[m.P.Key] = to = new PlayerState { Name = m.P.Name, Uid = m.P.Uid };
                    if (totals)
                    {
                        to.SeasonNet += from.SeasonNet; to.SeasonPaRaised += from.SeasonPaRaised;
                        from.SeasonNet = 0; from.SeasonPaRaised = 0;
                    }
                    // 2027/28 incelemesi (Pedrola: Oviedo'da +5, Lecce'de −4 -> sezon +1 ama PA −4): genç PA kesintisinin dayandığı net
                    // de oyuncuyla taşınır; oyunda tek PA var, kesilmiş miktar da onunla gider.
                    to.TrialNet += from.TrialNet; to.PaCut += from.PaCut;
                    from.TrialNet = 0; from.PaCut = 0;
                    if (arrival)
                    {
                        CarryPersistent(from, to);
                        other.Players.Remove(m.OldKey);
                    }
                    Plugin.L.LogInfo($"{info.Key}: {m.P.Name} lig değiştirmiş; kaydı taşındı ({(arrival ? "geçmiş ve sezon bilgisi" : "sezon toplamı")}; {Path.GetFileName(group.Key)}).");
                    changed = true; moved++;
                }
                if (changed) Output.SaveState(group.Key, other); // önce eski dosya: çökmede toplam iki kez sayılmaz, en kötü bir kez kaybolur
            }
            if (moved > 0)
            {
                c.SeasonCarry = null; // dosyalar değişti: sıradaki lig yeniden tarar
                // Alan dosya da hemen (10.12.2026 denetim: güncelleme kesinleşmezse taşınan kayıt yalnızca eski dosyadan silinmiş kalıyordu).
                Output.SaveState(statePath, state);
            }
        }

        /// <summary>Oyuncunun son görüldüğü tarih (eski kayıtlarda oyuncu sayfasındaki son güncelleme).</summary>
        /// <summary>Dosyanın son dolu satırı (yalnızca son 8 KB okunur).</summary>
        private static string LastLine(string path)
        {
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            long start = Math.Max(0, fs.Length - 8192);
            fs.Seek(start, SeekOrigin.Begin);
            using var r = new StreamReader(fs, Encoding.UTF8);
            var lines = r.ReadToEnd().Split('\n');
            for (int i = lines.Length - 1; i >= 0; i--) if (lines[i].Trim().Length > 0) return lines[i];
            return "";
        }

        private static string Seen(PlayerState st) => st.LastSeen ?? st.History.FirstOrDefault()?.Date;

        /// <summary>Lig değiştiren oyuncunun ligden bağımsız bilgisi yeni lig kaydına eklenir (maç/puan temeli yeni ligde sıfırdan).</summary>
        private static void CarryPersistent(PlayerState from, PlayerState to)
        {
            to.History = to.History.Concat(from.History).GroupBy(h => h.Date).Select(g => g.First())
                                   .OrderByDescending(h => h.Date, StringComparer.Ordinal).Take(24).ToList();
            to.BadSeasons = Math.Max(to.BadSeasons, from.BadSeasons);
            if (to.TrialGroup == 0) to.TrialGroup = from.TrialGroup;
            to.VirtualCa += from.VirtualCa; to.VirtualPa += from.VirtualPa;
            foreach (var r in from.NatResults)
                if (!to.NatResults.Any(x => x.Tournament == r.Tournament && x.Year == r.Year)) to.NatResults.Add(r);
            foreach (var kv in from.NatSeen) to.NatSeen.TryAdd(kv.Key, kv.Value);
            foreach (var kv in from.NatGiven) to.NatGiven.TryAdd(kv.Key, kv.Value);
            if (to.Uid == 0) to.Uid = from.Uid;
            string seen = Seen(from);
            if (seen != null && string.CompareOrdinal(to.LastSeen ?? "", seen) < 0) to.LastSeen = seen;
        }

        // Dosya başına dizin önbelleği (10.12.2026 denetim: her lig ve her taşımadan sonra bütün durum dosyaları baştan okunuyordu).
        private static readonly Dictionary<string, (DateTime stamp, long size, List<(string Path, string Key, uint Uid, string Seen, bool Totals)> rows)> CarryCache
            = new Dictionary<string, (DateTime, long, List<(string, string, uint, string, bool)>)>(StringComparer.OrdinalIgnoreCase);

        private static List<(string Path, string Key, uint Uid, string Seen, bool Totals)> BuildCarryIndex(string save)
        {
            var list = new List<(string, string, uint, string, bool)>();
            foreach (var f in OwnFiles(Plugin.OutputFolder(), DataNames.State, save))
            {
                var fi = new FileInfo(f);
                if (CarryCache.TryGetValue(f, out var hit) && hit.stamp == fi.LastWriteTimeUtc && hit.size == fi.Length) { list.AddRange(hit.rows); continue; }
                SaveState st;
                try { st = Output.LoadState(f); } catch (IOException) { continue; }
                if (st == null) continue;
                var rows = new List<(string, string, uint, string, bool)>();
                foreach (var kv in st.Players)
                {
                    var p = kv.Value;
                    if (p.LoanedOut) continue;
                    bool totals = p.SeasonNet != 0 || p.SeasonPaRaised != 0 || p.TrialNet != 0 || p.PaCut != 0;
                    if (totals || p.History.Count > 0 || p.BadSeasons > 0 || p.VirtualCa != 0 || p.VirtualPa != 0 || p.NatGiven.Count > 0)
                        rows.Add((f, kv.Key, p.Uid, Seen(p), totals));
                }
                fi.Refresh();
                CarryCache[f] = (fi.LastWriteTimeUtc, fi.Length, rows);
                list.AddRange(rows);
            }
            return list;
        }

        /// <summary>
        /// Lig adı değişti (sponsor adı ya da oyunun dili; 10.12.2026 denetim: dosya adı ligin ekrandaki adından, geçmişi kayboluyordu):
        /// bu lig için ilk kez durum açılırken, adı artık katalogda olmayan bir lig dosyasının oyuncularının çoğu (oyun kimliğiyle,
        /// dilden bağımsız) bu ligde oynuyorsa o dosya bu ligin adına taşınır ve geçmiş sürer.
        /// </summary>
        private static void AdoptRenamedLeague(Cycle c, LeagueInfo info, GameRecord raw, GameRecord league, string statePath, string panelPath)
        {
            var uids = Snapshots.FromGame(league, out _).Where(p => p.Uid != 0 && !p.OutsideLeague).Select(p => p.Uid).ToHashSet();
            if (uids.Count < 20) return;
            string folder = Plugin.OutputFolder();
            // Katalog döngü başında okundu (bu okuma tek ligin; 10.12.2026 denetim: burada katalog hep boştu, hiçbir dosya alınmıyordu).
            var live = c.CatalogSlugs.Select(s => $"{DataNames.State}-{c.Save}-{s}.json").ToHashSet(StringComparer.OrdinalIgnoreCase);
            if (live.Count == 0) return; // katalog okunamadı: hangi dosyanın sahipsiz olduğu bilinmez
            string best = null; double bestShare = 0;
            foreach (var f in OwnFiles(folder, DataNames.State, c.Save))
            {
                if (live.Contains(Path.GetFileName(f))) continue; // hâlâ katalogda olan ligin dosyası
                var st = Output.LoadState(f);
                if (st == null || st.Players.Count == 0) continue;
                var theirs = st.Players.Values.Where(p => p.Uid != 0 && !p.LoanedOut).Select(p => p.Uid).ToHashSet();
                int common = theirs.Count(u => uids.Contains(u));
                double share = common / (double)uids.Count;
                if (common >= 20 && share >= 0.5 && share > bestShare) { best = f; bestShare = share; }
            }
            if (best == null) return;
            var current = File.Exists(statePath) ? Output.LoadState(statePath) : null;
            if (current != null && current.Players.Count > 0) return; // bu ligin kendi verisi var
            string oldSlug = Path.GetFileNameWithoutExtension(best).Substring($"{DataNames.State}-{c.Save}-".Length);
            File.Move(best, statePath, true);
            string oldPanel = Path.Combine(folder, $"{DataNames.Panel}-{c.Save}-{oldSlug}.json");
            if (File.Exists(oldPanel) && !File.Exists(panelPath)) File.Move(oldPanel, panelPath);
            Plugin.L.LogInfo($"{info.Key}: ligin adı değişmiş; \"{oldSlug}\" verisi bu lige taşındı (oyuncuların %{bestShare * 100:0}'ı aynı).");
        }

        private static string StatePath(Cycle c, LeagueInfo info) =>
            Path.Combine(Plugin.OutputFolder(), $"{DataNames.State}-{c.Save}-{info.Slug}.json");

        private void ProcessLeague(GameRecord raw, GameRecord league, LeagueInfo info, Cycle c)
        {
            var folder = Plugin.OutputFolder();
            var utf8Bom = new UTF8Encoding(true);
            var date = c.Date;
            int interval = Math.Max(Plugin.MinDaysBetweenUpdates.Value, Plugin.AutoIntervalDays.Value);
            string season = Snapshots.Text(league.Get("SeasonName")) ?? $"{(date.Month >= 7 ? date.Year : date.Year - 1)}";
            string statePath = StatePath(c, info);
            string panelPath = Path.Combine(folder, $"panel-{c.Save}-{info.Slug}.json");
            string ownClub = info.Own ? c.Club : null;

            // Tek ligli sürümden geçiş: kullanıcının liginin eski dosyaları yeni adlarına kopyalanır (eskiler yerinde kalır).
            // Hangi lig olduğu eski panelin alt başlığından ("Süper Lig · 2027/28 sezonu · ...") anlaşılır; panel yoksa kendi ligin.
            var oldState = Path.Combine(folder, $"{DataNames.State}-{c.Save}.json");
            var oldPanel = Path.Combine(folder, $"panel-{c.Save}.json");
            bool oldIsThis = info.Own && !File.Exists(statePath);
            if (!File.Exists(statePath) && File.Exists(oldState) && File.Exists(oldPanel))
            {
                try { oldIsThis = PanelData.FromJson(File.ReadAllText(oldPanel))?.Subtitle?.StartsWith(info.Name + " · ", StringComparison.Ordinal) == true; }
                catch (Exception) { }
            }
            if (oldIsThis)
            {
                if (!File.Exists(statePath) && File.Exists(oldState)) { File.Copy(oldState, statePath); Plugin.L.LogInfo($"{info.Key}: eski durum dosyası yeni düzene taşındı."); }
                if (!File.Exists(panelPath) && File.Exists(oldPanel)) File.Copy(oldPanel, panelPath);
            }

            if (!File.Exists(statePath) || new FileInfo(statePath).Length < 4096) // yeni ya da (oyuncusuz) küçük dosya
            {
                try { AdoptRenamedLeague(c, info, raw, league, statePath, panelPath); }
                catch (Exception e) { Plugin.L.LogWarning($"{info.Key}: eski adlı lig verisi aranamadı: {e.Message}"); }
            }
            var known = Output.LoadState(statePath);
            // Mayıs 2032 incelemesi: başarısız deneme okumalarından kalan, doğum tarihi okunamamış ("Ad|?") ve geçmişi olmayan
            // ~3900 kayıt (asıl kayıtlar ayrı, hesaba karışmamış). Geçmişi olmayanlar atılır; dosya bir sonraki kayıtta temizlenir.
            if (known != null)
            {
                var junk = known.Players.Where(kv => kv.Key.EndsWith("|?", StringComparison.Ordinal) && kv.Value.Windows.Count == 0
                                                     && kv.Value.SeasonNet == 0 && kv.Value.LastWritten == 0 && kv.Value.VirtualCa == 0)
                                        .Select(kv => kv.Key).ToList();
                foreach (var k in junk) known.Players.Remove(k);
                if (junk.Count > 0) Plugin.L.LogInfo($"{info.Key}: doğum tarihi okunamamış {junk.Count} boş kayıt temizlendi.");
            }
            if (known != null && known.HistoryVersion < 1)
            {
                try { BackfillHistory(c, info, known); }
                catch (Exception e) { Plugin.L.LogWarning($"{info.Key}: aylık kayıtlar doldurulamadı: {e.Message}"); }
                known.HistoryVersion = 1;
                Output.SaveState(statePath, known);
            }
            bool monthlyDue = true;
            string prevLastRead = null;
            // Ayın okuması "yapıldı" işareti, ligin bu ayki güncellemesi ertesi güne kaldıysa geri alınır (araştırma 01.12.2026: milli ödül
            // günü ve geç sezon kapanışı "lig güncellemesi ertesi gün" diyordu ama ay okunmuş sayıldığı için o ay güncelleme hiç yapılmıyordu).
            void Unmark(SaveState st)
            {
                if (st == null || Plugin.UpdateDayOfMonth.Value <= 0) return;
                st.LastRead = prevLastRead;
                Output.SaveState(statePath, st);
            }
            LoadSavedPanel(info, c);

            // Eksik okuma koruması (27.10.2030: oyuncuların çoğunun CA'sı/istatistiği yanıtsız kaldı): oyuncuların %10'undan fazlasının
            // CA'sı okunamadıysa bu lig bu döngüde işlenmez (hiçbir şey yazılmaz, durum ilerlemez); ertesi gün yeniden.
            {
                // Sıkı tamlık (14.11.2031: ilk okumada kadrolar yarım geldi ama CA bellekten doldurulunca "tam" sanıldı): oyunun
                // verdiği CA (doldurmadan ÖNCE), kariyer satırları ve boş kadrolar ayrı ayrı denetlenir.
                var q = InspectRead(league); // oyunun verdiği CA (doldurmadan önce) eksik okumanın en iyi göstergesi
                int filled = FillAbilitiesFromMemory(league);
                var check = Snapshots.FromGame(league, out _);
                // Notsuz maç (yalnızca kısa süre oyuna girmiş) eksik okuma sayılmaz; ama okuma süre sınırına takıldıysa ya da
                // oyuncuların %40'ından fazlasıysa (yaygın yanıtsızlık) sayılır.
                int noRating = check.Count(p => p.RatingAbsent && !p.LeagueRowAbsent);
                bool ratingOk = !c.BatchTimedOut && noRating <= check.Count * 4 / 10;
                int statsMissing = check.Count(p => p.LeagueStatsMissing && !p.LeagueRowAbsent && !(ratingOk && p.RatingAbsent));
                int noLeagueRow = check.Count(p => p.LeagueRowAbsent);
                // 12.09.2026: Bundesliga iki okumada da aynı 57 oyuncunun CA'sı oyundan gelmedi (gözlemci bilgisi yok gibi), bellekten
                // doluyordu ama lig "eksik" sayılıp atlandı. CA ölçütü artık bellekten doldurmadan SONRAKİ eksik; soğuk okumayı
                // kariyer listesi / istatistik / doğum tarihi / boş kadro ölçütleri yakalıyor (02.12 ve 26.11'de hep birlikte eksikti).
                int caAfter = check.Count(p => p.CA == null);
                int missingCa = Math.Max(Math.Max(Math.Max(caAfter, q.DobMissing), q.NoCareer), statsMissing);
                string detail = $"{check.Count} oyuncu, {q.Teams} takım: boş kadro {q.EmptyTeams}, oyunun vermediği CA {q.CaMissing}, kariyer listesi yok {q.NoCareer}, "
                                + $"istatistik yok {statsMissing}, notsuz maç {noRating}, lig satırı henüz yok {noLeagueRow}, bellekten CA/PA {filled}";
                Plugin.L.LogInfo($"{info.Key}: okuma ({detail}).");
                // Sezon adı okunamazsa ("2026" yedeği gerçek "2026/27" ile hiç eşleşmez) sahte sezon devri olurdu (araştırma 01.12.2026):
                // eksik okuma sayılır.
                bool seasonMissing = Snapshots.Text(league.Get("SeasonName")) == null;
                if (seasonMissing) Plugin.L.LogWarning($"{info.Key}: sezon adı okunamadı.");
                // Yeni eklenen lig sezon arasında (07.12.2026, sonn 15.06.2027: Danimarka, İsviçre, Kıbrıs, İspanya 2, Serie B): güncel aşama
                // yok, biten sezonun tablosu da gelmiyor -> 0 takım. Eksik okuma sayılıp her gün yeniden okunuyordu. Geçmişi olmayan ligde
                // bekleyecek bir şey yok: yeni sezon tablosu kurulunca (sıradaki kontrol) okunur.
                // İspanya 2. Lig (aynı gün): güncel aşama play-off (tablosuz eleme) olduğundan durum okumasında aşama var ama tablo yok ->
                // geçmişi olmayan lig bir kez yeniden okunur, yine boşsa aynı şekilde sıradaki kontrole kalır.
                // Geçmişi olan ligde de (sonn 15.06.2028: İspanya 2 play-off aşamasında 0 takım; "ertesi gün yeniden" yaz boyunca her gün
                // kilit ekranı olacaktı): yalnızca sezon arası/play-off penceresinde (Mayıs–Ağustos). Sezon içinde 0 takım eksik okuma
                // sayılmaya devam eder (11.09.2031 Eredivisie).
                // Denetim (07.12.2026): aşama var ama tablo yok (play-off; info.Year == null) yalnızca yeniden okumada ve bu pencerede;
                // aksi halde sezon ortasında eklenen ya da soğuk okunan lig sessizce iki ay atlanırdı.
                bool offSeasonWindow = date.Month >= 5 && date.Month <= 8;
                bool neverRead = known == null || known.Players.Count == 0;
                bool noTable = info.Year != null ? (neverRead || offSeasonWindow) : (info.Retried && offSeasonWindow);
                if (check.Count == 0 && q.Teams == 0 && noTable)
                {
                    // 08.12.2026 (sonn 2026/27): Serie BKT bütün sezon tablosuz geldi (kayıtta oynanabilir değil) ve her güncellemede
                    // "sezon arası" sanılıp sessizce atlandı; kullanıcı hiçbir uyarı görmedi. Hiç okunamamış ligde sezon içi (Eylül–Nisan)
                    // iki güncellemede tablo yoksa kullanıcı uyarılır ve lig kırmızı ("not playable") görünür. Okumaya devam edilir:
                    // tablo gelince (ilkbaharda başlayan lig, sonradan eklenen lig) işaret kendiliğinden kalkar.
                    if (neverRead && !offSeasonWindow && info.Year != null && !c.BatchTimedOut && !info.Probe)
                    {
                        known ??= new SaveState { HistoryVersion = 1 };
                        string month = date.IsoMonth();
                        if (known.NoTableMonth != month)
                        {
                            known.NoTableMonth = month;
                            known.NoTableCount++;
                            Output.SaveState(statePath, known);
                            if (known.NoTableCount == 2)
                            {
                                Plugin.L.LogWarning($"FMDY: {info.Key} için sezon boyunca lig tablosu yok (kariyerde oynanabilir lig olarak eklenmemiş olabilir); her güncellemede yeniden denenecek.");
                                _panel.Notify($"FMDY: {info.Key} has had no league table this season, so FMDY cannot read it. It is most likely not added as a playable league in this career. "
                                              + "FMDY keeps checking it at every update; you can turn it off with Ctrl+F9 > Leagues.", important: true);
                                _pgDirty = true;
                            }
                        }
                    }
                    Plugin.L.LogInfo($"{info.Key}: lig tablosu yok (sezon arası ya da tablosuz play-off aşaması); sıradaki kontrolde yeniden okunacak.");
                    c.Notes.Add($"{info.Name}: sezon arası, tablo yok");
                    return;
                }
                // 07.12.2026 (sonn, Şubat–Haziran 2030): süre sınırına takılan okumada oyuncuların sezon satırları gelmedi; "lig satırı
                // henüz yok" (Ağustos'ta meşru: lig maçı yok) sayılıp lig tam kabul edildi ve 18 ligde neredeyse kimse değerlendirilmedi.
                // Sezon içinde (Ekim–Haziran) ya da okuma süre sınırına takıldıysa, oyuncuların %10'undan fazlasında satır yoksa eksik okuma.
                bool inSeasonMonth = date.Month >= 10 || date.Month <= 6;
                // (İlkbaharda başlayan lig kış arasındayken meşru: ligde maç oynanmış olmalı.)
                bool rowsMissing = noLeagueRow > check.Count / 10 && ((inSeasonMonth && Snapshots.InSeason(league, out _)) || c.BatchTimedOut);
                if (rowsMissing) missingCa = Math.Max(missingCa, noLeagueRow);
                if (check.Count == 0 || q.Teams == 0 || q.EmptyTeams > 0 || missingCa > check.Count / 10 || seasonMissing || rowsMissing) // 0 oyuncu da eksik okuma (11.09.2031 Eredivisie)
                {
                    if (!info.Retried)
                    {
                        info.Retried = true;
                        c.Retry.Enqueue(info);
                        Plugin.L.LogWarning($"{info.Key}: okuma eksik ({check.Count} oyuncudan {missingCa}'inin verisi eksik); bu durakta tek başına yeniden okunacak.");
                        return;
                    }
                    Plugin.L.LogWarning($"{info.Key}: okuma yine eksik ({check.Count} oyuncudan {missingCa}'inin verisi eksik); bu lig atlandı, ertesi gün yeniden.");
                    c.Notes.Add($"{info.Name}: okuma eksik, atlandı");
                    c.Incomplete.Add(info.Name);
                    if (c.Next == null || c.Date.AddDays(1) < c.Next) c.Next = c.Date.AddDays(1);
                    return;
                }
                c.Complete.Add(info.Name);
                monthlyDue = MonthlyDue(known, date); // LastRead bu okumayla değişmeden önce
                prevLastRead = known?.LastRead;
                if (check.Count > 0)
                {
                    known ??= new SaveState();
                    known.LastRead = date.Iso();
                    if (known.NoTableCount > 0) { known.NoTableCount = 0; known.NoTableMonth = null; _pgDirty = true; } // tablo geldi: uyarı kalkar
                    Output.SaveState(statePath, known);
                }
                if (info.Retried) Plugin.L.LogInfo($"{info.Key}: yeniden okumada tam ({check.Count} oyuncu).");

                // Oynanabilir eklenmemiş lig (oyun ayrıntılı oynatmıyor; kadrolar uydurma oyuncularla dolu, istatistikler eksik):
                // değerlendirilmez, bu sezon atlanır; bir sonraki döngüde yerine itibar sırasındaki sıradaki lig okunur.
                string detailWhy = null;
                bool? detailed = Snapshots.InSeason(league, out _) ? Snapshots.Detailed(league, check, out detailWhy) : (bool?)null;
                if (detailed == false)
                {
                    int year = date.Month >= 7 ? date.Year : date.Year - 1;
                    known ??= new SaveState();
                    if (known.NotDetailedYear != year)
                    {
                        known.NotDetailedYear = year;
                        Output.SaveState(statePath, known);
                        if (info.Probe)
                            // Yoklama: yerine izlenen lig zaten bu döngüde okundu; uyarı ve "yarın yeniden" gerekmez.
                            Plugin.L.LogInfo($"{info.Key}: yoklandı, bu sezon da ayrıntılı oynatılmıyor; atlanıyor. {detailWhy}");
                        else
                        {
                            // Lig adı ülkeyle (birden çok "1. Lig"/"Premier Lig" var).
                            string msg = $"FMDY: {info.Key} oyunda ayrıntılı oynatılmıyor (kariyerde oynanabilir lig olarak eklenmemiş); bu sezon atlanıyor.";
                            Plugin.L.LogWarning(msg + " " + detailWhy);
                            _panel.Notify($"FMDY: {info.Key} is not played in full detail in this career (not added as a playable league), so it is skipped this season. You can turn it off with Ctrl+F9 > Leagues.");
                        }
                    }
                    if (!info.Probe) c.Notes.Add($"{info.Name}: oynanabilir lig değil, atlandı");
                    return;
                }
                if (info.Probe)
                {
                    // Şüpheli lig: ayrıntılı oynatıldığı görülene kadar değerlendirilmez (sezonu başlamadıysa bir sonraki döngüde yine yoklanır).
                    if (detailed != true) return;
                    known ??= new SaveState();
                    known.NotDetailedYear = 0;
                    Output.SaveState(statePath, known);
                    Plugin.L.LogInfo($"{info.Key}: artık ayrıntılı oynatılıyor; yeniden izlenen ligler arasında.");
                }
            }

            // Yazma ilk kez açıldı: izlerken biriken farklar (VirtualCa/Pa) önce oyuna yazılır, sonra normal akış. Önceden ilk yazmada
            // sıfırlanıyordu (07.12.2026: bos_test'te 2 sezonda 3.372 oyuncunun farkı kaybolacaktı; kullanıcı yazılmasını istedi).
            if (c.CanWrite && known != null && known.WritesSince == null)
            {
                if (HasPending(known))
                {
                    int before = c.Written;
                    FlushPending(league, known, statePath, c);
                    Plugin.L.LogInfo($"{info.Key}: yazma bu kariyerde başladı; izlerken biriken farklardan {c.Written - before} oyuncu oyuna yazıldı.");
                }
                known.WritesSince = date.Iso();
                Output.SaveState(statePath, known);
            }

            // Geriye dönük düzeltme uygulandıysa panel (sezon toplamları) bu döngüde yeniden kurulur ve kaydedilir.
            bool retroNow = ApplyRetro(league, info, c, known, statePath);

            // Tatil fotoğrafları: tarih sırasıyla normal güncelleme gibi işlenir, sonra bekleyen fark yazılır; bu döngüde ligin
            // normal güncellemesi yapılmaz (aynı okumadan ikinci yazma oyundaki CA ile uyuşmaz; ertesi gün sürer).
            if (ApplyHolidaySnapshots(league, info, c, ref known, statePath, panelPath, ownClub, interval)) return;

            // Kaçan sezon kapanışı: yeni sezona geçilmiş ama geçen sezon kapatılmamış -> önceki sezon satırlarıyla kapanış.
            if (known?.Season != null && known.LastUpdate != null && known.SeasonClosed != known.Season && season != known.Season && !info.NeedPrev)
            {
                // Önceki sezon satırları okunmadan kapanış denenmesin (veri yetersiz sayılıp kapanış kalıcı atlanırdı): yeniden oku.
                info.NeedPrev = true;
                c.Retry.Enqueue(info);
                return;
            }
            // Veri / değer kaydı kaçan kapanıştan ÖNCE (03.12.2026: 14.07.2028 kaçan kapanışında değer kaydı yazılmamıştı).
            if (Plugin.Diagnostics.Value) DumpLeague(league, info, c, folder);
            if (known?.Season != null && known.LastUpdate != null && known.SeasonClosed != known.Season && season != known.Season
                && LateClosing(league, info, c, known, statePath, panelPath, ownClub, interval)) { Unmark(known); return; }

            bool inSeason = Snapshots.InSeason(league, out var why);
            // 07.12.2026 denetimi (bos_test, 2aytest): Yunanistan'da normal sezon + play-off grupları ayrı aşamalar; takımlar aşamalar
            // boyunca toplandığı için (28 "takım") "bitti" ölçütü hiç tutmuyordu, Haziran'da kapanış yapılmıyor, Ağustos'ta "kaçan
            // kapanış"a kalıyordu. Ağustos-Mayıs ligi ("2026/27" biçimli sezon) 10 Haziran'dan sonra hâlâ "sürüyor" görünüyorsa bitmiş
            // sayılır. Takvim yılı ligleri ("2027") etkilenmez.
            if (inSeason && date.Month == 6 && date.Day >= 10 && season.Contains("/"))
            {
                inSeason = false;
                why = Snapshots.SeasonEndedText;
                Plugin.L.LogInfo($"{info.Key}: Haziran ortası, lig tablosu bitmiş görünmüyor (play-off aşamaları); sezon bitti sayıldı.");
            }
            // Play-off'lu ligler (Corum test 2026/27, Yunanistan: 26 maçlık normal sezon Nisan'da bitti, kapanış Nisan'da yapıldı, play-off
            // maçları Haziran'da kapanıştan sonra ayrıca değerlendirildi): ilkbaharda (20 Mayıs'tan önce) "bitti" görünen ligin kapanışı
            // bekler (play-off aşaması gelir); o ay güncelleme de yok. Takvim yılı ligleri (Kasım-Aralık'ta biter) etkilenmez.
            bool springEarly = date.Month >= 1 && (date.Month < 5 || (date.Month == 5 && date.Day < 20));
            bool final = !inSeason && why == Snapshots.SeasonEndedText && known?.Season != null
                         && known.LastUpdate != null && known.SeasonClosed != known.Season && !springEarly;
            if (!inSeason && why == Snapshots.SeasonEndedText && springEarly && known?.SeasonClosed != known?.Season)
            {
                // Corum test 2027/28: bekleme aylık güncellemeleri de durdurdu (Yunanistan Mart-Mayıs güncellenmedi, play-off maçları
                // Haziran'da 4 aylık tek dönemde: 113 değişiklik). Play-off sırasında sezon sürüyor sayılır; yalnızca kapanış bekler.
                inSeason = true;
                why = "normal sezon bitti, play-off sürüyor (sezon sonu değerlendirmesi 20 Mayıs'tan sonra)";
            }
            if (final) season = known.Season;

            var settings = NewSettings(interval);
            void Preview(string note)
            {
                if (_panel.HasLeague(info.Key) && !retroNow) return;
                var pp = Snapshots.FromGame(league, out _);
                if (pp.Count == 0) return;
                var copy = known;
                var preview = Engine.Run(pp, ref copy, date, known?.Season ?? season, settings, previewOnly: true);
                var pd = PanelDataBuilder.Build(preview, ownClub, info.Name, note, false, known);
                pd.League = info.Key; pd.OwnLeague = info.Own;
                _panel.SetData(pd, showToast: false);
                // Kayıtlı panel yok ya da eski sürüm: önizleme kaydedilir (bir sonraki oturumda yeniden okunmasın).
                if (SavedPanel(c, info) == null || retroNow)
                {
                    try { File.WriteAllText(panelPath, pd.ToJson(), new UTF8Encoding(false)); }
                    catch (Exception e) { Plugin.L.LogWarning("Panel kaydedilemedi: " + e.Message); }
                }
            }
            void Due(DateTime next) { if (c.Next == null || next < c.Next) c.Next = next; }

            // Milli turnuvalar (yaz): satırlar izlenir, 25 Temmuz'dan sonra turnuva başına bir kez ödül. Ödül yazıldıysa bu
            // döngüde lig güncellemesi yapılmaz (aynı okumadan ikinci yazma oyundaki CA'yla uyuşmaz; ertesi gün sürer).
            if (NationalSeason(date))
            {
                var natPlayers = Snapshots.FromGame(league, out _);
                var natState = known ?? new SaveState();
                bool migrated = MigrateNational(natState, folder, c.Save, info.Slug);
                bool observed = Engine.NationalObserve(natPlayers, natState, date);
                bool quals = Engine.ObserveQualifiers(natPlayers, natState, date, settings); // kıta kupası ön elemeleri (1 Tem - 17 Ağu)
                if (observed || migrated || quals) { Output.SaveState(statePath, natState); known = natState; }
                if (Engine.NationalDue(natState, date, settings))
                {
                    // Ödül döngü sonunda, bütün liglerin turnuva oyuncuları tek havuzda verilir; bu döngüde lig güncellemesi yok
                    // (aynı okumadan ikinci yazma oyundaki CA ile uyuşmaz). Lig güncellemesi ertesi gün.
                    c.National.Add((info, natPlayers, natState, statePath));
                    Unmark(natState);
                    Due(date.AddDays(1));
                    return;
                }
            }

            if (!c.Auto && !final && inSeason && !monthlyDue)
            {
                // 26.11.2031: elle okuma (Ctrl+F6) 14 günü geçince ay ortasında güncelleme yazdı. Ayda bir kuralı: bu ayın güncellemesi
                // yapıldıysa elle okuma yalnızca önizleme.
                if (c.FlushNow.Contains(info.Slug)) FlushPending(league, known, statePath, c); // kaybolan yazmalar
                Preview($"Önizleme ({date.Dmy()}): bu dönemin güncellemesi yapıldı; sıradaki {NextDue(date, interval).Dmy()}. Hiçbir şey yazılmadı.");
                c.Notes.Add($"{info.Name}: bu dönemin güncellemesi yapılmış, önizleme");
                return;
            }
            if (!c.Auto && !final && !inSeason)
            {
                // Araştırma (01.12.2026): sezon arasında elle güncelleme sezonu erken devirip "sezonun ilk güncellemesi"ni harcıyordu
                // (ilk gerçek güncelleme telafi alıyordu). Sezon oynanmıyorken elle okuma yalnızca önizleme.
                Preview($"{info.Name}: {why} ({date.Dmy()}); güncelleme yok. Tablolar okunan veriden, hiçbir şey yazılmadı.");
                c.Notes.Add($"{info.Name}: sezon oynanmıyor, önizleme");
                return;
            }
            if (c.Auto && !final)
            {
                if (!inSeason)
                {
                    FlushPending(league, known, statePath, c);
                    Due(NextDue(date, interval));
                    Preview($"{info.Name}: {why} ({date.Dmy()}); güncelleme yok. Tablolar okunan veriden, hiçbir şey yazılmadı.");
                    return;
                }
                if (known?.LastUpdate != null && known.Season == season
                    && DateTime.TryParseExact(known.LastUpdate, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
                                              System.Globalization.DateTimeStyles.None, out var last)
                    && date < NextDue(last, interval))
                {
                    if (c.FlushNow.Contains(info.Slug)) FlushPending(league, known, statePath, c); // kaybolan yazmalar
                    Due(NextDue(last, interval));
                    Preview($"Önizleme ({date.Dmy()}): son güncelleme {last.Dmy()}, sıradaki {NextDue(last, interval).Dmy()}. Hiçbir şey yazılmadı.");
                    return;
                }
            }

            var players = Snapshots.FromGame(league, out var source);
            if (players.Count == 0) { c.Notes.Add($"{info.Key}: oyuncu okunamadı"); Due(date.AddDays(1)); return; }
            if (inSeason && players.All(p => p.Apps == 0))
            {
                // Lig oynuyor ama hiçbir oyuncunun maçı yok: lig kariyerde ayrıntılı simüle edilmiyor (yüklenmemiş).
                c.Notes.Add($"{info.Key}: maç verisi yok (lig kariyerde yüklenmemiş olabilir), atlandı");
                Due(NextDue(date, interval));
                return;
            }

            var state = known ?? new SaveState();
            if (c.CanWrite && state.WritesSince == null)
            {
                foreach (var st in state.Players.Values) { st.VirtualCa = 0; st.VirtualPa = 0; }
                state.WritesSince = date.Iso();
            }
            // 10.12.2026: her güncellemede (sezon başında da: dosyalar henüz devredilmemişken yaz transferleri)
            {
                try { CarrySeasonTotals(c, info, players, state, statePath, season); }
                catch (Exception e) { Plugin.L.LogWarning($"{info.Key}: lig değiştirenlerin sezon toplamı taşınamadı: {e.Message}"); }
            }
            var result = Engine.Run(players, ref state, date, season, settings, forceCommit: final, seasonEnd: final);
            if (final && result.Committed) state.SeasonClosed = season;

            Writer.Report written = null;
            string note = c.WriteNote;
            if (c.CanWrite && result.Committed)
            {
                written = Writer.Apply(result, state);
                note += $": {written.Written} oyuncu yazıldı, {written.Skipped} atlandı, {written.Failed} yazılamadı";
                c.Written += written.Written;
                if (written.UnknownPosition > 0)
                {
                    note += $" ({written.UnknownPosition} oyuncunun mevkisi tanınmadı, yazılmadı)";
                    if (written.UnknownPosition * 2 >= written.UnknownPosition + written.Written && !_positionWarned)
                    {
                        _positionWarned = true;
                        Plugin.L.LogWarning("Mevkiler tanınmıyor (oyun dili Türkçe ya da İngilizce değil olabilir); oyuncular değiştirilmiyor.");
                        _panel.ShowSummaryToast("FMDY: player positions could not be recognised (FMDY supports the game in English or Turkish for now), so players were NOT changed. Switch FM's language to English to use FMDY.", important: true);
                    }
                }
            }
            else if (c.CanWrite) note = "önizleme: hiçbir şey yazılmadı";
            if (final) note = $"Sezon sonu (kapanış) güncellemesi, {season}. " + note;
            if (result.Committed) Output.SaveState(statePath, state);

            string stamp = $"{c.Save}-{info.Slug}-{date.Iso()}" + (result.Committed ? "" : "-preview");
            // Rapor dosyaları yazılamazsa (disk dolu) döngü durmaz (10.12.2026 denetim: hata kalan ligleri de atlatıyordu).
            try
            {
            File.WriteAllText(Path.Combine(folder, $"{DataNames.Decisions}-{stamp}.csv"), Output.Csv(result), utf8Bom);
            if (written != null && written.Written > 0)
                File.WriteAllText(Path.Combine(folder, $"{DataNames.Written}-{stamp}.csv"), written.Csv.ToString(), utf8Bom);
            File.WriteAllText(Path.Combine(folder, $"{DataNames.Summary}-{stamp}.txt"),
                Output.Summary(result, ownClub ?? "-", info.Name, source, written == null, note, written?.Lines), utf8Bom);
            }
            catch (IOException e) { Plugin.L.LogWarning($"{info.Key}: rapor dosyaları yazılamadı: {e.Message}"); }

            var panelData = PanelDataBuilder.Build(result, ownClub, info.Name, note, written != null, result.Committed ? state : null);
            panelData.League = info.Key; panelData.OwnLeague = info.Own;
            _panel.SetData(panelData, showToast: false);
            if (result.Committed)
            {
                try { File.WriteAllText(panelPath, panelData.ToJson(), new UTF8Encoding(false)); }
                catch (Exception e) { Plugin.L.LogWarning("Panel kaydedilemedi: " + e.Message); }
                c.Committed++;
                c.Ups += result.Proposals.Count(p => p.DeltaCa > 0);
                c.Downs += result.Proposals.Count(p => p.DeltaCa < 0);
                Due(NextDue(date, interval));
            }
            Plugin.L.LogInfo($"{info.Key}: {players.Count} oyuncu, {source}. {note}");
        }

        /// <summary>Analiz için ligin bütün oyuncuları (her okumada üzerine yazılır): veri-&lt;kayıt&gt;-&lt;lig&gt;.csv.</summary>
        private static void DumpLeague(GameRecord league, LeagueInfo info, Cycle c, string folder)
        {
            try
            {
                var players = Snapshots.FromGame(league, out _);
                var sb = new StringBuilder("Lig;Tarih;Oyuncu;Takim;Yas;Mevki;Grup;CA;PA;Mac;Dakika;Puan;SakatGun;KiralikDisarida;KulupMac;AvrupaMac;AvrupaPuan;Milli;KupaMac;KupaPuan\n");
                var inv = System.Globalization.CultureInfo.InvariantCulture;
                foreach (var p in players)
                    sb.Append(info.Key).Append(';').Append(c.Date.Iso()).Append(';').Append(p.Name).Append(';').Append(p.Team).Append(';')
                      .Append(p.Age).Append(';').Append(p.PositionRaw).Append(';').Append(p.Group).Append(';').Append(p.CA).Append(';').Append(p.PA).Append(';')
                      .Append(p.Apps).Append(';').Append(p.Minutes).Append(';').Append(p.Rating.ToString("0.00", inv)).Append(';')
                      .Append(p.DaysMissed).Append(';').Append(p.OutsideLeague ? 1 : 0).Append(';').Append(p.ClubApps).Append(';').Append(p.ContApps).Append(';')
                      .Append(p.ContRating.ToString("0.00", inv)).Append(';').Append(string.Join(" | ", p.National.Select(n => $"{n.Name} {n.Apps} {n.Rating.ToString("0.00", inv)}")))
                      .Append(';').Append(p.DomApps).Append(';').Append(p.DomRating.ToString("0.00", inv)).Append('\n');
                File.WriteAllText(Path.Combine(folder, $"{DataNames.Data}-{c.Save}-{info.Slug}.csv"), sb.ToString(), new UTF8Encoding(true));

                // Değer / itibar geçmişi (03.12.2026): veri dosyası her okumada üzerine yazıldığı için ayrı, biriken dosya.
                // Tarih başına bir kez eklenir (aynı gün ikinci okuma atlanır).
                string valuePath = Path.Combine(folder, $"{DataNames.Values}-{c.Save}-{info.Slug}.csv");
                string day = c.Date.Iso();
                // 10.12.2026 denetim (disk): dosya sınırsız büyüyor, her okumada baştan sona taranıyordu. 20 MB'ı geçince bir öncekine
                // ("-prev") devredilir; aynı gün denetimi yalnızca dosyanın sonuna bakar (satırlar tarih sırasıyla eklenir).
                if (File.Exists(valuePath) && new FileInfo(valuePath).Length > 20L * 1024 * 1024)
                    File.Move(valuePath, Path.ChangeExtension(valuePath, null) + "-prev.csv", true);
                if (players.Any(p => p.Rep != null || p.Value != null) && !(File.Exists(valuePath) && LastLine(valuePath).StartsWith(day + ";", StringComparison.Ordinal)))
                {
                    var vb = new StringBuilder();
                    if (!File.Exists(valuePath)) vb.Append('﻿').Append("Tarih;Lig;Kimlik;Oyuncu;Takim;Yas;CA;PA;Deger;DegerYazi;Itibar;DunyaItibar\n");
                    foreach (var p in players)
                        vb.Append(day).Append(';').Append(info.Key).Append(';').Append(p.Uid).Append(';').Append(p.Name).Append(';').Append(p.Team).Append(';')
                          .Append(p.Age).Append(';').Append(p.CA).Append(';').Append(p.PA).Append(';').Append(p.Value).Append(';')
                          .Append((p.ValueText ?? "").Replace(';', ',')).Append(';').Append(p.Rep).Append(';').Append(p.WorldRep).Append('\n');
                    File.AppendAllText(valuePath, vb.ToString(), new UTF8Encoding(false));
                }
            }
            catch (Exception e) { Plugin.L.LogWarning($"{info.Key}: veri dökümü yazılamadı: {e.Message}"); }
        }

        /// <summary>
        /// Bir kerelik geçiş (kullanıcı, 30.11.2026: 2028 ödülleri "yeni kuralla düzelt"): ilk sürümün verdiği ödüller
        /// milli-odul-*.txt dosyalarından NatGiven'a okunur ve o turnuvalar yeniden değerlendirilmek üzere açılır.
        /// </summary>
        private static bool MigrateNational(SaveState state, string folder, string save, string slug)
        {
            if (state.NatVersion >= 3) return false;
            if (state.NatVersion == 2)
            {
                // v3: ödülü verilmiş ama rapor kaydı (NatResults) olmayan turnuvalar yalnızca rapor için yeniden hesaplanır.
                state.NatVersion = 3;
                var reopen = state.NatAwarded.Where(k => !state.Players.Values.Any(st => st.NatResults.Any(r => $"{r.Tournament}|{r.Year}" == k))).ToList();
                foreach (var k in reopen) { state.NatAwarded.Remove(k); if (!state.NatReportOnly.Contains(k)) state.NatReportOnly.Add(k); }
                return reopen.Count > 0;
            }
            state.NatVersion = 3;
            bool hadAwards = state.NatAwarded.Count > 0;
            state.NatAwarded.Clear(); // ilk sürümün bütün ödülleri (ödül çıkmayan ligler dahil) yeniden değerlendirilir
            var line = new System.Text.RegularExpressions.Regex(@"CA (\d+) -> (\d+)  (.+?): \d+ maç");
            int count = 0;
            foreach (var file in Directory.GetFiles(folder, $"{DataNames.TournamentAward}-{save}-{slug}-*.txt"))
            {
                var stamp = Path.GetFileNameWithoutExtension(file);
                if (!int.TryParse(stamp.Substring(stamp.Length - 10, 4), out int year)) continue;
                foreach (var text in File.ReadAllLines(file, Encoding.UTF8))
                {
                    var m = line.Match(text);
                    if (!m.Success || text.Length < 30) continue;
                    string rest = text.Substring(2);
                    var st = state.Players.Values.Where(x => x.Name != null && rest.StartsWith(x.Name + " ", StringComparison.Ordinal))
                                                 .OrderByDescending(x => x.Name.Length).FirstOrDefault(); // en uzun ad (ör. "João Pedro", "João" değil)
                    if (st == null) continue;
                    string key = $"{m.Groups[3].Value}|{year}";
                    st.NatGiven[key] = (st.NatGiven.TryGetValue(key, out var g) ? g : 0) + int.Parse(m.Groups[2].Value) - int.Parse(m.Groups[1].Value);
                    state.NatAwarded.Remove(key);
                    count++;
                }
            }
            if (count > 0) Plugin.L.LogInfo($"{slug}: önceki {count} milli turnuva ödülü yeni kuralla yeniden değerlendirilecek.");
            return hadAwards || count > 0;
        }

        /// <summary>Kaçan sezon kapanışı (önceki sezon satırlarıyla); yapıldıysa (yazma + panel dahil) true.</summary>
        private bool LateClosing(GameRecord league, LeagueInfo info, Cycle c, SaveState state, string statePath, string panelPath, string ownClub, int interval)
        {
            var late = Engine.LateClosingPlayers(Snapshots.FromGame(league, out _), state);
            if (late.Count < 30)
            {
                // Önceki sezon satırı okunamadı (ya da oyuncular dağıldı): kapanış yapılamaz; bir daha denenmesin.
                Plugin.L.LogInfo($"{info.Key}: {state.Season} sezonunun kapanışı kaçmış; önceki sezon verisi yetersiz ({late.Count} oyuncu), kapanış atlandı.");
                state.SeasonClosed = state.Season;
                Output.SaveState(statePath, state);
                return false;
            }
            int startYear = state.Season.Length >= 4 && int.TryParse(state.Season.Substring(0, 4), out var y) ? y : c.Date.Year - 1;
            var date = new DateTime(startYear + 1, 6, 30);
            if (date > c.Date) date = c.Date;
            if (ParseDay(state.LastUpdate, out var lastUpdate) && date <= lastUpdate) date = lastUpdate.AddDays(1);
            var settings = NewSettings(interval);
            string season = state.Season;
            var r = Engine.Run(late, ref state, date, season, settings, forceCommit: true, seasonEnd: true);
            if (r.Committed) state.SeasonClosed = season;
            Writer.Report written = null;
            if (c.CanWrite && r.Committed)
            {
                written = Writer.Apply(r, state);
                c.Written += written.Written;
            }
            Output.SaveState(statePath, state);
            File.WriteAllText(Path.Combine(Plugin.OutputFolder(), $"{DataNames.Decisions}-{c.Save}-{info.Slug}-{date.Iso()}.csv"), Output.Csv(r), new UTF8Encoding(true));
            int ups = r.Proposals.Count(p => p.DeltaCa > 0), downs = r.Proposals.Count(p => p.DeltaCa < 0);
            c.Committed++; c.Ups += ups; c.Downs += downs;
            string note = $"Kaçan sezon kapanışı ({season}, önceki sezon verisiyle, {late.Count} oyuncu): {ups} ↑, {downs} ↓; "
                          + (written != null ? $"{written.Written} oyuncu oyuna yazıldı" : c.WriteNote);
            var pd = PanelDataBuilder.Build(r, ownClub, info.Name, note, written != null, state);
            pd.League = info.Key; pd.OwnLeague = info.Own;
            _panel.SetData(pd, showToast: false);
            try { File.WriteAllText(panelPath, pd.ToJson(), new UTF8Encoding(false)); } catch (Exception) { }
            c.Notes.Add($"{info.Name}: kaçan {season} kapanışı");
            Plugin.L.LogInfo($"{info.Key}: {note}");
            if (c.Next == null || c.Date.AddDays(1) < c.Next) c.Next = c.Date.AddDays(1);
            return true;
        }

        /// <summary>Tatil fotoğraflarını işler; en az bir güncelleme yapıldıysa (yazma + panel dahil) true.</summary>
        private bool ApplyHolidaySnapshots(GameRecord league, LeagueInfo info, Cycle c, ref SaveState known, string statePath,
                                           string panelPath, string ownClub, int interval)
        {
            var files = HolidayFiles(c.Save, info.Slug);
            if (files.Length == 0) return false;
            var settings = NewSettings(interval);
            var state = known ?? new SaveState();
            var folder = Plugin.OutputFolder();
            UpdateResult last = null;
            DateTime? first = null;
            int processed = 0, ups = 0, downs = 0;
            foreach (var file in files)
            {
                HolidaySnapshot snap = null;
                try { snap = HolidaySnapshot.FromJson(File.ReadAllText(file)); }
                finally { try { File.Delete(file); } catch (Exception) { } }
                if (snap == null || snap.Players == null || !ParseDay(snap.Date, out var d) || d > c.Date) continue;
                if (state.LastUpdate != null && ParseDay(state.LastUpdate, out var lastUpdate) && d <= lastUpdate) continue;
                UpdateResult r = null;
                if (snap.InSeason)
                    r = Engine.Run(snap.Players, ref state, d, snap.Season ?? state.Season ?? $"{(d.Month >= 7 ? d.Year : d.Year - 1)}", settings);
                else if (snap.Why == Snapshots.SeasonEndedText && state.Season != null && state.LastUpdate != null && state.SeasonClosed != state.Season)
                {
                    r = Engine.Run(snap.Players, ref state, d, state.Season, settings, forceCommit: true, seasonEnd: true);
                    if (r.Committed) state.SeasonClosed = state.Season;
                }
                if (NationalSeason(d)) Engine.NationalObserve(snap.Players, state, d);
                if (r == null || !r.Committed) continue;
                processed++;
                first ??= d;
                last = r;
                ups += r.Proposals.Count(p => p.DeltaCa > 0);
                downs += r.Proposals.Count(p => p.DeltaCa < 0);
                File.WriteAllText(Path.Combine(folder, $"{DataNames.Decisions}-{c.Save}-{info.Slug}-{d.Iso()}.csv"), Output.Csv(r), new UTF8Encoding(true));
            }
            Output.SaveState(statePath, state);
            known = state;
            if (processed == 0) return false;

            // Bekleyen fark (bütün fotoğrafların toplamı) şimdi, oyun boştayken, güncel okumaya göre yazılır.
            Writer.Report written = null;
            if (c.CanWrite)
            {
                var flush = new UpdateResult { Date = c.Date, Committed = true };
                foreach (var p in Snapshots.FromGame(league, out _))
                    if (state.Players.TryGetValue(p.Key, out var st) && (st.VirtualCa != 0 || st.VirtualPa != 0))
                        flush.Proposals.Add(new Proposal { P = p, Ca = p.CA, Pa = p.PA, DeltaCa = st.VirtualCa, DeltaPa = st.VirtualPa });
                written = Writer.Apply(flush, state);
                c.Written += written.Written;
                Output.SaveState(statePath, state);
            }
            c.Committed++;
            c.Ups += ups;
            c.Downs += downs;
            string note = $"Tatil fotoğraflarından {processed} güncelleme ({first.Dmy()} – {last.Date.Dmy()}): {ups} ↑, {downs} ↓; "
                          + (written != null ? $"{written.Written} oyuncu oyuna yazıldı" : c.WriteNote);
            var pd = PanelDataBuilder.Build(last, ownClub, info.Name, note, written != null, state);
            pd.League = info.Key; pd.OwnLeague = info.Own;
            _panel.SetData(pd, showToast: false);
            try { File.WriteAllText(panelPath, pd.ToJson(), new UTF8Encoding(false)); } catch (Exception) { }
            c.Notes.Add($"{info.Name}: tatilden {processed} güncelleme");
            Plugin.L.LogInfo($"{info.Key}: {note}");
            if (c.Next == null || c.Date.AddDays(1) < c.Next) c.Next = c.Date.AddDays(1);
            return true;
        }

        /// <summary>
        /// Sezon arasında bekleyen yazmalar (ör. oyunun ekranı yazmadan sonra aynı gün eski CA'yı gösterdiği için atlanan
        /// milli turnuva düzeltmeleri) lig güncellemesi beklenmeden yazılır. Yalnızca bekleyeni olan oyuncular.
        /// </summary>
        private static bool HasPending(SaveState s) => s.Players.Values.Any(st => st.VirtualCa != 0 || st.VirtualPa != 0);

        private static void FlushPending(GameRecord league, SaveState known, string statePath, Cycle c)
        {
            if (!c.CanWrite || known == null || !HasPending(known)) return;
            var result = new UpdateResult { Date = c.Date, Committed = true };
            foreach (var p in Snapshots.FromGame(league, out _))
                if (known.Players.TryGetValue(p.Key, out var st) && (st.VirtualCa != 0 || st.VirtualPa != 0))
                    result.Proposals.Add(new Proposal { P = p, Ca = p.CA, Pa = p.PA, DeltaCa = st.VirtualCa, DeltaPa = st.VirtualPa });
            if (result.Proposals.Count == 0) return;
            var written = Writer.Apply(result, known);
            if (written.Written == 0) return;
            c.Written += written.Written;
            Output.SaveState(statePath, known);
            Plugin.L.LogInfo($"Bekleyen {written.Written} yazma tamamlandı ({result.Proposals.Count} bekleyen; {written.Skipped} atlandı).");
        }

        /// <summary>
        /// 10.12.2026 denetim: turnuva ödülü verildikten sonra ödüllenmiş bir ligden başka bir lige geçen oyuncu (yaz transferi), yeni
        /// liginin ödül günü gelince ikinci kez değerlendiriliyordu (CA'sı ilk ödülü zaten içeriyor). Turnuvası, eski liginde
        /// (oyun kimliğiyle) değerlendirilmiş oyuncunun turnuva satırı bu ligde havuza girmez; verilen ödül kaydı da taşınır.
        /// </summary>
        private static void DropAwardedElsewhere(Cycle c, string folder)
        {
            var current = new HashSet<string>(c.National.Select(n => Path.GetFullPath(n.statePath)), StringComparer.OrdinalIgnoreCase);
            var open = c.National.SelectMany(n => n.state.Players.Values.Where(st => st.Uid != 0)
                                    .SelectMany(st => st.NatSeen.Keys.Where(t => !n.state.NatAwarded.Contains(t)).Select(t => (st, t)))).ToList();
            if (open.Count == 0) return;
            var awarded = new Dictionary<(uint, string), int>();
            foreach (var f in OwnFiles(folder, DataNames.State, c.Save))
            {
                if (current.Contains(Path.GetFullPath(f))) continue;
                SaveState other;
                try { other = Output.LoadState(f); } catch (IOException) { continue; }
                if (other == null || other.NatAwarded.Count == 0) continue;
                foreach (var st in other.Players.Values)
                    if (st.Uid != 0)
                        foreach (var t in st.NatSeen.Keys)
                            if (other.NatAwarded.Contains(t))
                                awarded[(st.Uid, t)] = st.NatGiven.TryGetValue(t, out var g) ? g : 0;
            }
            int dropped = 0;
            foreach (var (st, t) in open)
                if (awarded.TryGetValue((st.Uid, t), out var given))
                {
                    st.NatSeen.Remove(t);
                    if (given != 0 && !st.NatGiven.ContainsKey(t)) st.NatGiven[t] = given;
                    dropped++;
                }
            if (dropped > 0) Plugin.L.LogInfo($"Milli ödül: başka bir ligde zaten değerlendirilmiş {dropped} oyuncu-turnuva bu havuza alınmadı.");
        }

        /// <summary>Döngü sonunda milli turnuva ödülleri: bütün liglerin oyuncuları tek havuzda.</summary>
        private void AwardNational(Cycle c)
        {
            var folder = Plugin.OutputFolder();
            var settings = new Settings();
            try { DropAwardedElsewhere(c, folder); }
            catch (Exception e) { Plugin.L.LogWarning("Milli ödül: başka ligde ödüllenenler denetlenemedi: " + e.Message); }
            var input = c.National.Select(n => ((IReadOnlyList<PlayerSnapshot>)n.players, n.state)).ToList();
            var results = Engine.NationalAward(input, c.Date, settings);
            for (int i = 0; i < c.National.Count; i++)
            {
                var (info, _, state, statePath) = c.National[i];
                var result = results[i];
                Writer.Report written = null;
                if (c.CanWrite && result.Proposals.Count > 0)
                {
                    written = Writer.Apply(result, state);
                    c.Written += written.Written;
                }
                Output.SaveState(statePath, state);
                if (result.Proposals.Count == 0) continue;
                c.Committed++;
                c.Ups += result.Proposals.Count(p => p.DeltaCa > 0);
                c.Downs += result.Proposals.Count(p => p.DeltaCa < 0);
                var lines = new StringBuilder($"Milli turnuva ödülleri (havuz) — {info.Key}, {c.Date.Dmy()}" + Environment.NewLine);
                foreach (var pr in result.Proposals.OrderByDescending(p => p.DeltaCa))
                    lines.AppendLine($"  {pr.P.Name,-28} {pr.P.Team,-22} {pr.P.Age,2}y  CA {pr.Ca} => {pr.Ca + pr.DeltaCa}  {pr.Reason}  {pr.Written}");
                File.WriteAllText(Path.Combine(folder, $"{DataNames.TournamentAward2}-{c.Save}-{info.Slug}-{c.Date.Iso()}.txt"), lines.ToString(), new UTF8Encoding(true));
                c.Notes.Add($"{info.Name}: milli turnuva {result.Proposals.Count} oyuncu");
                Plugin.L.LogInfo(lines.ToString());
            }
            BuildNationalPanel(c);
        }

        /// <summary>Milli turnuva raporu: bütün liglerin durum dosyalarından (geçmiş turnuvalar dahil); panelde ayrı düğme.</summary>
        private void BuildNationalPanel(Cycle c)
        {
            var folder = Plugin.OutputFolder();
            string prefix = $"{DataNames.State}-{c.Save}-";
            var states = new List<(string league, SaveState state)>();
            // Denetim (05.12.2026): ham desen "Yeni_test" kariyerine "Yeni_test-2002095288"in dosyalarını da katıyordu -> OwnFiles.
            foreach (var file in OwnFiles(folder, DataNames.State, c.Save))
            {
                string slug = Path.GetFileNameWithoutExtension(file).Substring(prefix.Length);
                SaveState state;
                try { state = Output.LoadState(file); } catch (IOException) { continue; } // kilitli: bu raporda atlanır
                if (state == null) continue;
                states.Add((c.Chosen.FirstOrDefault(l => l.Slug == slug)?.Name ?? slug, state));
            }
            var pd = PanelDataBuilder.BuildNational(states, c.Date);
            if (pd.Tabs.Count == 0) return;
            try { File.WriteAllText(Path.Combine(folder, $"{DataNames.Panel}-{c.Save}-{DataNames.International}.json"), pd.ToJson(), new UTF8Encoding(false)); }
            catch (Exception e) { Plugin.L.LogWarning("Milli turnuva paneli kaydedilemedi: " + e.Message); }
            _panel.SetData(pd, showToast: false);
        }

        /// <summary>Kilit ekranındaki "İptal": döngü bırakılır (süren okuma biter, sonucu kullanılmaz); kalan ligler sonraki boş günde.</summary>
        private string _busyBase;
        private double _busyTickAt, _busyProgAt;
        private int _busyDone, _busyBatch, _busyTotal;

        // Yüzde çubuğu (kullanıcı, 04.12.2026: "yüzde dolunca güncelleme bitmiş olsun"): biten ligler + süren okumanın alınan/istenen
        // değer oranı. İstekler okuma sürdükçe arttığı için payda en az lig başına ~15 bin değer (10 lig tam okuma ~152 bin, günlük).
        // Bitmeden en fazla %97; %100 yalnızca FinishCycle'da (CompleteBusy).
        private const double ValuesPerLeague = 15000;

        private void UpdateBusyProgress()
        {
            if (!_panel.BusyShown || _panel.BusyFinishing || _cycle == null || _busyTotal <= 0) return;
            double now = _panel.BusySeconds;
            if (now - _busyProgAt < 0.2) return;
            _busyProgAt = now;
            double frac = 0;
            if (_reader.Busy)
            {
                double expected = Math.Max(_reader.Requested, ValuesPerLeague * Math.Max(1, _busyBatch));
                frac = Math.Min(1.0, _reader.Answered / expected);
            }
            double p = (_busyDone + frac * _busyBatch) / _busyTotal;
            _panel.SetBusyProgress(Math.Min(0.97, p * 0.97));
        }

        /// <summary>
        /// Kilit ekranında canlı sayaç (13.02.2032: 10 lig birlikte okunurken oyun uzun süre cevap vermedi, ekran hiç değişmediği için
        /// "donmuş" sanıldı ve güncelleme iptal edildi). Saniyede bir: alınan bilgi sayısı ve geçen süre.
        /// </summary>
        private void TickBusy()
        {
            UpdateBusyProgress();
            if (_cycle == null || !_panel.BusyShown || !_reader.Busy || _busyBase == null) return;
            double now = _panel.BusySeconds;
            if (now - _busyTickAt < 1) return;
            _busyTickAt = now;
            _panel.ShowBusy($"{_busyBase} — {_reader.Answered:N0} values read, {_reader.Seconds:0} s. "
                            + "The game may look frozen meanwhile; if the number goes up, it is working.", CancelCycle);
        }

        // ── Parçalı güncelleme (04.12.2026) ─────────────────────────────
        // Ölçüm (2aytest günlüğü): 10 lig birlikte ılık 45 sn (verinin kendisi ~15 sn), soğuk 100-190 sn; tek lig ılık ~4 sn. Kullanıcı:
        // "2 ayda bir oyunu durdurma, oyun ilerlerse yapamama ... mini parçalara bölerek çözebilir miyiz". Otomatik güncelleme artık
        // kilitsiz: oyun boştayken lig lig (her lig okunur, karar verilir, yazılır, kaydedilir). Kullanıcı Devam'a basınca süren okuma
        // hemen bırakılır (o lig yazılmaz), biten ligler kalıcıdır; kalanlar oyun bir sonraki durduğunda sürer (her ligin kendi
        // "bu dönem okundu" işareti var, oyuncuların dönem tabanları kişisel olduğu için ligler farklı günlerde okunabilir).
        // Güvence: dönem 10 günden fazla gecikirse ya da milli turnuva ödülü (tek havuz) varsa eski kilitli, tek seferlik güncelleme.

        private const int ForceAfterDays = 10;
        private string _chunkNotified, _chunkProgress, _periodKey;
        private int _pCommitted, _pUps, _pDowns, _pWritten, _pLeagues, _pauseStreak;
        private DateTime? _pauseDate;
        private double _chunkWatchAt;

        private static string PeriodKey(Cycle c) => $"{c.Save}|{Mark(c.Date).Iso()}";

        /// <summary>Oyun hâlâ döngünün gününde ve boşta mı (gün işlemiyor, maçta değil, kariyer açık).</summary>
        private bool StillIdle(Cycle c, out string why)
        {
            why = null;
            var b = GameReader.TryGetBindings();
            if (b == null || PlayerMemory.WorldLoaded() == false) { why = "kariyer kapandı"; return false; }
            if (GameReader.Peek(b, "GameProcessing") == "True") { why = "oyun ilerliyor (Devam)"; return false; }
            if (GameReader.Peek(b, "IsDuringMatch") == "True" || GameReader.Peek(b, "IsViewingMatch") == "True") { why = "maç"; return false; }
            var raw = GameReader.Peek(b, "CurrentGameDate");
            if (raw != null && GameText.TryParseGameDate(raw, out var d) && d != c.Date) { why = $"oyun tarihi değişti: {d.Dmy()}"; return false; }
            return true;
        }

        /// <summary>Her karede: parçalı okuma sürerken saniyede bir oyun hâlâ boşta mı; değilse okuma hemen bırakılır.</summary>
        private void WatchChunk()
        {
            var c = _cycle;
            if (c == null || !c.Chunked || !_reader.Busy) return;
            double now = _liveClock.Elapsed.TotalSeconds;
            if (now - _chunkWatchAt < 1) return;
            _chunkWatchAt = now;
            if (!StillIdle(c, out var why)) PauseCycle(c, why);
        }

        private void AddPeriod(Cycle c)
        {
            string k = PeriodKey(c);
            if (_periodKey != k) { _periodKey = k; _pCommitted = _pUps = _pDowns = _pWritten = _pLeagues = 0; }
            _pCommitted += c.Committed; _pUps += c.Ups; _pDowns += c.Downs; _pWritten += c.Written; _pLeagues += c.Complete.Count;
        }

        /// <summary>Parçalı döngüye ara: süren okuma bırakılır, biten ligler kalıcı; kalanlar oyun yeniden durunca.</summary>
        private void PauseCycle(Cycle c, string why)
        {
            if (_cycle != c) return;
            _cycle = null;
            _chunkProgress = null;
            if (_reader.Busy) _reader.Abort(why);
            _panel.HideBusy();
            AddPeriod(c);
            if (c.Complete.Count > 0)
            {
                try { SnapshotStates(c); }
                catch (Exception e) { Plugin.L.LogWarning("Durum kopyası alınamadı: " + e.Message); }
            }
            try { ShowSchedule(c); } catch (Exception) { }
            if (_pauseDate != c.Date) { _pauseDate = c.Date; _pauseStreak = 0; }
            _pauseStreak = c.Complete.Count > 0 ? 0 : _pauseStreak + 1;
            _nextAutoCheck = null;            // sıradaki yeni günde kesin devam
            _readSoon = _pauseStreak < 4;     // aynı günde de (oyun yeniden durunca); hiç ilerlemeyen 4 denemeden sonra ertesi güne kalır
            _askedRead = _readSoon;           // yarım kalan döngü otomatik güncelleme kapalıyken de sürsün
            int left = Math.Max(0, c.FullReads - c.Complete.Count - c.Incomplete.Count);
            Plugin.L.LogInfo($"Parçalı güncelleme ara verdi ({why}): bu durakta {c.Complete.Count} lig tamamlandı, ~{left} lig kaldı; oyun yeniden durunca sürecek.");
            _panel.SetStatus($"Form güncellemesi arka planda sürüyor: ~{left} lig kaldı (oyun durduğunda devam eder).");
        }

        /// <summary>
        /// Yarıda bırakılan döngü (iptal, tarih değişti, hata, zaman aşımı): bazı ligler yazılıp kaydedildiyse durum kopyası alınır
        /// (10.12.2026 denetim: kopya yoksa kayıt geri alınınca o dönem ikinci kez yazılıyordu).
        /// </summary>
        private static void SnapshotIfWritten(Cycle c)
        {
            if (c == null || (c.Complete.Count == 0 && c.Written == 0)) return;
            try { SnapshotStates(c); }
            catch (Exception e) { Plugin.L.LogWarning("Durum kopyası alınamadı: " + e.Message); }
        }

        private void CancelCycle()
        {
            SnapshotIfWritten(_cycle);
            if (_cycle != null) Plugin.L.LogInfo($"Güncelleme döngüsü kullanıcı tarafından iptal edildi ({_cycle.Leagues.Count} lig yapılmadı).");
            _cycle = null;
            _panel.HideBusy();
        }

        private void FinishCycle()
        {
            var c = _cycle;
            _cycle = null;
            _chunkProgress = null;
            // Çubuk %100 + "Done" (1,5 sn), sonra kilit kendiliğinden kalkar.
            if (c != null && _panel.BusyShown) _panel.CompleteBusy("FMDY: update done. The summary is in the corner.");
            else _panel.HideBusy();
            _busyTotal = 0;
            if (c == null) return;
            _pauseStreak = 0;
            // Milli ödül kopyadan ÖNCE (araştırma 01.12.2026: kopya ödülden önce alınıyordu; kayıt geri alınınca ödül yeniden veriliyordu).
            if (c.National.Count > 0)
            {
                try { AwardNational(c); }
                catch (Exception e) { Plugin.L.LogWarning("Milli turnuva ödülleri verilemedi: " + e); }
            }
            if (c.FullReads > 0)
            {
                try { SnapshotStates(c); }
                catch (Exception e) { Plugin.L.LogWarning("Durum kopyası alınamadı: " + e.Message); }
            }
            try { ShowSchedule(c); }
            catch (Exception e) { Plugin.L.LogWarning("Güncelleme tarihleri gösterilemedi: " + e.Message); }
            int interval = Math.Max(Plugin.MinDaysBetweenUpdates.Value, Plugin.AutoIntervalDays.Value);
            DateTime next = c.Next ?? NextDue(c.Date, interval);
            _nextAutoCheck = next;
            string notes = c.Notes.Count > 0 ? " Not: " + string.Join("; ", c.Notes) + "." : "";
            // Parçalı: dönemin önceki duraklarındaki ligler de özete girer.
            int committed = c.Committed, ups = c.Ups, downs = c.Downs, written = c.Written, complete = c.Complete.Count;
            if (c.Chunked && c.FullReads > 0)
            {
                AddPeriod(c);
                committed = _pCommitted; ups = _pUps; downs = _pDowns; written = _pWritten; complete = _pLeagues;
                _pCommitted = _pUps = _pDowns = _pWritten = _pLeagues = 0;
            }
            string quality = c.FullReads == 0 ? "" : c.Incomplete.Count == 0
                ? $" Veri tam ({complete}/{complete} lig)."
                : $" UYARI: {c.Incomplete.Count} lig eksik okundu ({string.Join(", ", c.Incomplete)}); oyun bir gün ilerleyince yeniden denenecek.";
            if (c.FullReads > 0) Plugin.L.LogInfo($"Veri tamlığı: tam {c.Complete.Count}, eksik {c.Incomplete.Count}" + (c.Incomplete.Count > 0 ? $" ({string.Join(", ", c.Incomplete)})" : "")
                                                  + (c.Chunked ? $" (parçalı; dönemde toplam {complete} lig)" : "") + ".");
            // Ekrandaki bildirim İngilizce; günlükteki satırlar Türkçe kalır (uygulamanın Bildirimler sayfası onları okur).
            string qualityEn = c.FullReads == 0 ? "" : c.Incomplete.Count == 0 ? ""
                : $" {c.Incomplete.Count} league(s) came back incomplete ({string.Join(", ", c.Incomplete)}); FMDY tries again after the next game day.";
            string nextEn = $" Next update: {next.ToString("d MMM yyyy", CultureInfo.InvariantCulture)}.";
            if (c.FullReads > 0 && committed == 0)
                _panel.ShowSummaryToast($"FMDY: update done ({c.FullReads} {(c.FullReads == 1 ? "league" : "leagues")} read, no changes).{qualityEn}{nextEn}" + (c.Chunked ? "" : " You can continue."));
            if (committed > 0)
            {
                string text = $"FMDY: bitti — {committed} lig güncellendi, {ups} ↑, {downs} ↓"
                              + (c.CanWrite ? $" ({written} oyuncu oyuna yazıldı)." : " (oyuna yazılmadı).") + quality + $" Sıradaki güncelleme {next.Dmy()} (tatil yapacaksan dönüşü bu tarihe ayarla)."
                              + (c.Chunked ? "" : " Devam edebilirsin.");
                _panel.ShowSummaryToast($"FMDY: update done — {committed} leagues, {ups} players improved, {downs} declined"
                                        + (c.CanWrite ? "." : " (nothing written to the game).") + qualityEn + nextEn
                                        + " Going on holiday? Set your return to this date." + (c.Chunked ? "" : " You can continue."));
                _panel.SetStatus($"Sıradaki otomatik kontrol: {next.Dmy()}.");
                Plugin.L.LogInfo(text + notes);
            }
            else
            {
                _panel.SetStatus($"Otomatik güncelleme açık; sıradaki kontrol {next.Dmy()}.{notes}");
                if (!c.Auto) _panel.Notify($"FMDY: no update due yet (or it is the off-season). Next check: {next.ToString("d MMM yyyy", CultureInfo.InvariantCulture)}.");
                Plugin.L.LogInfo($"Döngü bitti ({c.Date.Dmy()}): güncellenen lig yok; sıradaki kontrol {next.Dmy()}.{notes}");
            }
        }
    }
}
