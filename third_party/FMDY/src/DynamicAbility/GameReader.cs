// Adapted from Season Review (MIT, https://github.com/fk4pl/fm27-season-review). See THIRD-PARTY-SeasonReview-LICENSE.txt.
// Change: the hidden-value filter is removed (this mod needs CurrentAbility/PotentialAbility).
using System;
using System.Collections.Generic;
using System.Linq;
using SI.Bindable;
using SI.Core;
using Il2CppCollections = Il2CppSystem.Collections;
using Il2CppMemory = Il2CppSystem.MemoryExtensions;

namespace DynamicAbility
{
    /// <summary>
    /// Reads game values through the game's own UI binding tree. Read-only towards the game.
    ///
    /// The tree has a permanent "game" node (a GameReference). Binding a property path under a
    /// node makes the game resolve it exactly as it does for its own screens; the value arrives
    /// some frames later. List values are enumerated and each item is parked on a private node
    /// (under one top-level node owned by this mod) so its properties can be bound the same way.
    /// The private nodes are removed when the read finishes. No values are ever written to
    /// game-owned nodes and no events are sent to the simulation.
    /// </summary>
    internal sealed class GameReader
    {
        private const string PrivateRoot = "DynamicAbilityMod";
        private const int MaxOpenRequests = 8000;  // throttle (DynamicAbility: 2500 -> 8000; hiç yanıt vermeyen istekler 6 sn yer tutuyordu)
        // Değişiklik (DynamicAbility): süreler kare yerine gerçek zamanla. Windows'ta oyun boştayken
        // saniyede yüzlerce kare çizebiliyor; 240 kare 1 saniyenin altında kalıp okuma erken bitiyordu.
        private const double IdleSeconds = 8;      // finish when nothing has arrived for this long
        private const double MaxSeconds = 300;     // hard stop (DynamicAbility: 90 -> 180; oyun yavaşken çoklu lig okuması; 14.06.2030 kapanışı 180 sn'ye takıldı -> 300)
        private const int MinFrames = 30;          // never finish before the game had a few frames to answer
        // Değişiklik (DynamicAbility): hiç yanıt vermeyen istekler (ör. kiralık olmayan oyuncunun "LoanClub.Name"ı)
        // istek sınırını doldurup kalan takımların okunmasını engelliyordu. Bu kadar beklenen istek bırakılır.
        private const double RequestTimeoutSeconds = 6; // 3 sn sezon içinde yetmedi (27.10.2030: oyuncu değerlerinin çoğu yanıtsız) -> 6
        private const int MaxScopes = 70000;       // safety cap on objects visited (DynamicAbility: oyuncu başına sezon/turnuva satırları)

        private sealed class Scope
        {
            public Bindings.Key Root;
            public Spec Spec;
            public GameRecord GameRecord;
            // Değişiklik (DynamicAbility): üst okumaların Export ettiği nesneler (alt listelerde bağlam olarak, Spec.Ref).
            public Dictionary<string, Il2CppSystem.Object> Exports = new();
        }

        private sealed class Request
        {
            public Bindings.Key Key;
            public string Path;
            public GameRecord GameRecord;
            public ListSpec List; // null for plain values
            public double OpenedAt;
            public Scope Scope;
            public bool Open = true; // Değişiklik (DynamicAbility): listeden O(n) silme yerine bayrak
            public int Seq;          // açılış sırası (uyarlanır zaman aşımı)
            public double EmptySince = -1; // ilk boş cevabın zamanı (boş kalan değer EmptyGraceSeconds sonra "boş" diye kapanır)
        }

        private readonly Queue<Scope> _scopes = new();
        private readonly List<Request> _open = new();
        private readonly List<Request> _bound = new();
        // Değişiklik (DynamicAbility, hız 01.12.2026): her cevapta bütün bekleyenleri taramak (ve Contains/Remove) 8000 bekleyen
        // istekte kareyi yavaşlatıyordu. Anahtara göre sözlük, açık sayacı, karede sınırlı yoklama.
        private readonly Dictionary<object, List<Request>> _byKey = new();
        private int _openCount, _pollIndex, _seq, _maxAnsweredSeq, _seqBaseline;
        // Uyarlanır zaman aşımı (02.12.2026): sabit 6 sn, oyun yavaşken (gün işlendikten hemen sonra) binlerce açık istekte sıranın
        // sonundakileri yanıt gelmeden düşürüyordu (5'li okumada 9 lig eksik). Şimdi bir istek ancak ondan SONRA açılmış bir istek
        // en az ExpireLagSeconds önce yanıtlandıysa (sırası geçtiyse) ya da HardTimeoutSeconds aşıldıysa düşer.
        private readonly Queue<(double time, int seq)> _seqHistory = new();
        private const double ExpireLagSeconds = 4;
        private const double HardTimeoutSeconds = 45;
        private const double StallSeconds = 2.5;
        private const double EmptyGraceSeconds = 3;
        private int _empty;

        /// <summary>Maçı 0 olan kategorinin reytingi ve kiralık oyuncusu olmayan kulübün kiralık listesi hiç yanıt vermez.</summary>
        // 13.02.2032: bekleme süresi 30 sn olunca kalan ölü istekler okumanın sonunu uzatmasın: menajer işsizken kulüp değerleri
        // ve maçı olduğu hâlde reytingi gelmeyen satırlar (okuma başına ~440) bir süre sonra kapanır.
        private bool NeverAnswers(Request r) =>
            r.Path.StartsWith("GameCurrentManagerClubTeam", StringComparison.Ordinal) ? Seconds - r.OpenedAt > 10
            : r.Path == "AverageRating" ? r.GameRecord.Get("Appearances") == "0" || (r.GameRecord.Get("Appearances") != null && Seconds - r.OpenedAt > 20)
            : r.Path == "ClubAverageRatingThisSeason" ? r.GameRecord.Get("ClubAppearancesThisSeason") == "0"
            : r.Path == "Team.Club.PlayersOutOnLoan" && r.GameRecord.Get("Team.Club.PlayersOutOnLoanCount") == "0";
        // Boş yuvalar (04.12.2026 ölçümü): 10 ligin ılık okumasında veri ~15 sn'de geliyor, okuma 45 sn sürüyordu. Kalan 30 sn, hiç
        // cevap gelmeyecek ~900 değerin (takımın olmayan 3.-7. turnuvası, kıta kupası olmayan kulüp, milli maç satırının boş turnuvası)
        // sabırlı okuma beklemesiydi. Okunacak başka hiçbir şey kalmadığında (bütün kadrolar, oyuncu değerleri gelmiş) ve bunlar hâlâ
        // açıksa boş sayılır: ılık okuma ~15 sn, soğuk okuma 30 sn kısalır. Okuma sürerken (başka değerler beklenirken) dokunulmaz.
        private static readonly HashSet<string> SlotPaths = new HashSet<string>(Snapshots.CupPaths, StringComparer.Ordinal)
            { "Competition.Name", "Competition.IsNational", "AverageRating" };
        private const double SlotGraceSeconds = 3;
        private int _slotsClosed;
        private bool _quiet;

        private static bool MaybeEmptySlot(Request r) =>
            r.List == null && SlotPaths.Contains(r.Path)
            && (r.Path.StartsWith("Team.", StringComparison.Ordinal) ? r.GameRecord.Get("Team.Name") != null : r.GameRecord.Get("Appearances") != null);

        private readonly Dictionary<string, int> _expiredByPath = new();
        private double _maxSeconds = MaxSeconds, _stallSeconds = StallSeconds;
        private const int PollBudget = 8000; // 26.11.2031: 2500 -> 8000 (açık istek sınırı kadar; her istek her karede yoklanır, kilit ekranında kare süresi önemsiz) // karede en fazla bu kadar bekleyen istek yoklanır (geri kalanı sıradaki karelerde)
        private Bindings _bindings;
        private Il2CppSystem.Object _owner;
        private Bindings.ValueChangedCallback _callback; // kept alive while bound
        private Action<GameRecord> _done;
        private GameRecord _result;
        private int _frames, _scopeCount, _privateCount, _answered, _requested, _expired;
        private readonly System.Diagnostics.Stopwatch _clock = new();
        private double _lastAnswerAt;

        public bool Busy => _bindings != null;
        public int Answered => _answered;
        public int Requested => _requested; // ilerleme çubuğu için (istekler okuma sürdükçe artar)
        public double Seconds => _clock.Elapsed.TotalSeconds;
        public string Progress => $"{_answered}/{_requested} values, {_expired} expired, {_scopeCount} objects, {_frames} frames, {_clock.Elapsed.TotalSeconds:0.0} s";

        public bool Start(Bindings bindings, Il2CppSystem.Object owner, Spec spec, Action<GameRecord> done, double maxSeconds = MaxSeconds, double stallSeconds = StallSeconds)
        {
            if (Busy) return false;
            _maxSeconds = maxSeconds;
            _stallSeconds = stallSeconds;

            var game = FindGameNode(bindings);
            if (game == null)
            {
                Plugin.L.LogWarning("Game data unavailable: no 'game' node in the binding tree (is a save loaded?).");
                return false;
            }

            _bindings = bindings;
            _owner = owner;
            _done = done;
            _result = new GameRecord();
            _frames = _scopeCount = _privateCount = _answered = _requested = _expired = _empty = _slotsClosed = 0;
            _quiet = false;
            _expiredByPath.Clear();
            _openCount = _pollIndex = _seq = _maxAnsweredSeq = _seqBaseline = 0;
            _seqHistory.Clear();
            _byKey.Clear();
            _lastAnswerAt = 0;
            _clock.Restart();
            _callback = (Action<Bindings.Key, TypedValue>)OnValue;

            _scopes.Enqueue(new Scope { Root = game.Key, Spec = spec, GameRecord = _result });
            return true;
        }

        /// <summary>
        /// Süren okumayı hemen bırakır (parçalı güncelleme: kullanıcı Devam'a bastı). Bütün istekler bırakılır, sonuç işlenmez.
        /// </summary>
        public void Abort(string why)
        {
            if (!Busy) return;
            Plugin.L.LogInfo($"Okuma bırakıldı ({why}): {Progress}.");
            _done = null;
            _quiet = true;
            Finish(false);
        }

        /// <summary>Call once per frame.</summary>
        public void Tick()
        {
            if (!Busy) return;
            _frames++;

            // Open more bindings while under the throttle.
            while (_scopes.Count > 0 && _openCount < MaxOpenRequests)
                OpenScope(_scopes.Dequeue());

            // Poll: values that were already cached do not always raise the callback. (DynamicAbility: karede sınırlı, sırayla.)
            double now = _clock.Elapsed.TotalSeconds;
            int polled = 0;
            for (int n = 0; n < _open.Count && polled < PollBudget; n++)
            {
                if (_pollIndex >= _open.Count) _pollIndex = 0;
                var r = _open[_pollIndex++];
                if (!r.Open) continue;
                polled++;
                try
                {
                    var key = r.Key;
                    Answer(r, _bindings.Get(ref key));
                }
                catch (Exception) { /* not ready yet */ }
            }
            // Too long without an answer: give up on it so it stops holding a throttle slot
            // (it stays in _bound and is unbound in Finish). Kapananlar listeden atılır.
            _seqHistory.Enqueue((now, _maxAnsweredSeq));
            while (_seqHistory.Count > 0 && now - _seqHistory.Peek().time > ExpireLagSeconds) _seqBaseline = _seqHistory.Dequeue().seq;
            int write = 0;
            for (int i = 0; i < _open.Count; i++)
            {
                var r = _open[i];
                // Listeler (ör. Team.Players) sırayla değil, oyun onları hesaplayınca gelir (01.08.2031, tatil dönüşü: 3'lü okumada takım
                // kadroları daha genç değerler yanıtlandığı için düşürüldü, oyuncuların çoğu okunamadı) -> listeler yalnızca sert zaman aşımıyla.
                // 11.10.2031: ayın ilk okumasında (soğuk veri) oyuncu değerleri sırasız ve geç geliyor; sıra kuralı yarısını düşürüyordu,
                // her lig iki kez okundu. Şimdi bir değer ancak oyun StallSeconds boyunca HİÇ yanıt vermediyse (akış durduysa) düşer.
                bool stalled = _answered > 0 && now - _lastAnswerAt > _stallSeconds && now - r.OpenedAt > _stallSeconds;
                if (r.Open && r.List == null && r.EmptySince >= 0 && now - r.EmptySince > EmptyGraceSeconds) { r.Open = false; _openCount--; _answered++; _empty++; }
                // Cevabı hiç gelmeyecek olanlar (21.11.2031: 10 ligde ~7800 reyting isteği okuyucuyu tıkıyordu): kardeş değeri belli.
                if (r.Open && NeverAnswers(r)) { r.Open = false; _openCount--; _answered++; _empty++; }
                if (r.Open && ((r.List == null && stalled) || now - r.OpenedAt > HardTimeoutSeconds))
                {
                    r.Open = false; _openCount--; _expired++;
                    _expiredByPath[r.Path] = _expiredByPath.TryGetValue(r.Path, out var n) ? n + 1 : 1;
                }
                if (r.Open) _open[write++] = r;
            }
            if (write < _open.Count) { _open.RemoveRange(write, _open.Count - write); if (_pollIndex > write) _pollIndex = 0; }

            // Yalnızca boş yuvalar kaldıysa (yukarıdaki açıklama) kapatılır.
            if (_scopes.Count == 0 && _openCount > 0 && _answered > 0 && now - _lastAnswerAt > SlotGraceSeconds)
            {
                bool onlySlots = true;
                foreach (var r in _open) if (r.Open && !MaybeEmptySlot(r)) { onlySlots = false; break; }
                if (onlySlots)
                {
                    foreach (var r in _open) if (r.Open) { r.Open = false; _openCount--; _answered++; _empty++; _slotsClosed++; }
                    _open.Clear(); _pollIndex = 0;
                }
            }

            bool finished = _openCount == 0 && _scopes.Count == 0;
            bool idle = _frames > MinFrames && _scopes.Count == 0 && now - _lastAnswerAt > Math.Max(IdleSeconds, _stallSeconds);
            if (finished || idle) Finish(false);
            else if (now > _maxSeconds) Finish(true);
        }

        private void OpenScope(Scope scope)
        {
            if (++_scopeCount > MaxScopes) return;
            foreach (var path in scope.Spec.Values) Bind(scope, path, null);
            foreach (var list in scope.Spec.Lists) Bind(scope, list.Path, list);
        }

        private void Bind(Scope scope, string path, ListSpec list)
        {
            if (list == null) scope.GameRecord.Values[path] = null;

            try
            {
                var root = scope.Root;
                var span = Il2CppMemory.AsSpan(path);
                var key = _bindings.Bind(ref root, ref span, _owner, _callback);
                var request = new Request { Key = key, Path = path, GameRecord = scope.GameRecord, List = list, OpenedAt = _clock.Elapsed.TotalSeconds, Scope = scope, Seq = ++_seq };
                _open.Add(request);
                _openCount++;
                object k = key.m_key;
                if (!_byKey.TryGetValue(k, out var same)) _byKey[k] = same = new List<Request>(1);
                same.Add(request);
                _bound.Add(request);
                _requested++;
            }
            catch (Exception e)
            {
                Plugin.L.LogWarning($"Could not request '{path}': {e.Message}");
            }
        }

        private void OnValue(Bindings.Key key, TypedValue value)
        {
            try
            {
                if (!_byKey.TryGetValue(key.m_key, out var same)) return;
                for (int i = same.Count - 1; i >= 0; i--) Answer(same[i], value);
            }
            catch (Exception) { /* never throw into the game's binding update */ }
        }

        private void Answer(Request r, TypedValue value)
        {
            if (value == null || !r.Open) return;

            if (r.List != null)
            {
                Il2CppSystem.Object obj = null;
                try { obj = value.Get(); } catch (Exception) { }
                if (obj == null) return; // list not delivered yet
                r.Open = false; _openCount--;
                if (r.Seq > _maxAnsweredSeq) _maxAnsweredSeq = r.Seq;
                _answered++;
                _lastAnswerAt = _clock.Elapsed.TotalSeconds;
                ExpandList(r, obj);
                return;
            }

            var text = value.AsString();
            if (text == null) return;
            r.GameRecord.Values[r.Path] = text;
            if (text.Length == 0)
            {
                // may be a placeholder; keep waiting for a real value. 20.11.2031: kiralık olmayan oyuncunun "LoanClub.Name"ı gibi
                // değerler hep boş; sonsuza dek açık kalıp istek sınırını (8000) tıkıyordu (10 lig birlikte 120 sn). Süre sonra kapanır.
                if (r.EmptySince < 0) r.EmptySince = _clock.Elapsed.TotalSeconds;
                return;
            }
            Flatten(r.GameRecord, r.Path, value);
            r.Open = false; _openCount--;
            if (r.Seq > _maxAnsweredSeq) _maxAnsweredSeq = r.Seq;
            _answered++;
            _lastAnswerAt = _clock.Elapsed.TotalSeconds;
        }

        private void ExpandList(Request r, Il2CppSystem.Object obj)
        {
            var records = new List<GameRecord>();
            r.GameRecord.Lists[r.List.Key] = records;
            string typeName = "?";
            try { typeName = obj.GetIl2CppType().FullName; } catch (Exception) { }

            List<Il2CppSystem.Object> items;
            try
            {
                items = Enumerate(obj, r.List.Skip + r.List.MaxItems);
                if (r.List.Skip > 0) items = items.Count > r.List.Skip ? items.GetRange(r.List.Skip, items.Count - r.List.Skip) : new List<Il2CppSystem.Object>();
            }
            catch (Exception e)
            {
                r.GameRecord.ListNotes[r.List.Key] = $"type {typeName}; cannot enumerate: {e.Message}";
                return;
            }
            if (items == null)
            {
                r.GameRecord.ListNotes[r.List.Key] = $"type {typeName}; not a collection";
                return;
            }

            string itemType = "-";
            foreach (var item in items)
            {
                if (item == null) continue;
                try
                {
                    // Lists hold either references directly or TypedValues wrapping them.
                    var payload = item;
                    var wrapped = item.TryCast<TypedValue>();
                    if (wrapped != null) payload = wrapped.Get();
                    if (payload == null) continue;
                    if (itemType == "-") itemType = payload.GetIl2CppType().FullName;

                    // A fresh holder, so removing our node can never release a game-owned value.
                    var holder = TypedValue.GetReferenceTypedValue();
                    holder.SetValue(payload);

                    // Private container: context values plus the object itself as "src".
                    string container = PrivateRoot + "." + (_privateCount++).ToString("X");
                    foreach (var context in r.List.Item.Contexts)
                    {
                        TypedValue contextValue;
                        if (ReferenceEquals(context.Value, Spec.Self))
                        {
                            var self = TypedValue.GetReferenceTypedValue();
                            self.SetValue(payload);
                            contextValue = self;
                        }
                        else if (context.Value is Spec.RefMarker reference)
                        {
                            if (r.Scope == null || !r.Scope.Exports.TryGetValue(reference.Name, out var exported)) continue;
                            var holderRef = TypedValue.GetReferenceTypedValue();
                            holderRef.SetValue(exported);
                            contextValue = holderRef;
                        }
                        else if (context.Value is bool flag) contextValue = TypedValue.Create(flag);
                        else contextValue = TypedValue.Create(Convert.ToInt32(context.Value));
                        var contextSpan = Il2CppMemory.AsSpan(container + "." + context.Key);
                        _bindings.Set(ref contextSpan, contextValue, Bindings.NodeFlags.None, (Bindings.SetFlags)0);
                    }
                    var span = Il2CppMemory.AsSpan(container + ".src");
                    var key = _bindings.Set(ref span, holder, Bindings.NodeFlags.None, (Bindings.SetFlags)0);

                    var record = new GameRecord();
                    records.Add(record);
                    if (wrapped != null) record.Values["."] = wrapped.AsString();
                    Flatten(record, "", wrapped);
                    var exports = r.Scope != null ? new Dictionary<string, Il2CppSystem.Object>(r.Scope.Exports) : new Dictionary<string, Il2CppSystem.Object>();
                    if (r.List.Item.ExportAs != null) exports[r.List.Item.ExportAs] = payload;
                    _scopes.Enqueue(new Scope { Root = key, Spec = r.List.Item, GameRecord = record, Exports = exports });
                }
                catch (Exception e)
                {
                    r.GameRecord.ListNotes[r.List.Key] = $"type {typeName}; item failed: {e.Message}";
                    return;
                }
            }
            r.GameRecord.ListNotes[r.List.Key] = $"type {typeName}; {records.Count} items of {itemType}";
        }

        /// <summary>
        /// Some values are small records (property id -> value) delivered in one piece. Their
        /// fields are copied into the record as "path.FieldName"; hidden values are skipped.
        /// </summary>
        private static void Flatten(GameRecord record, string path, TypedValue value, int depth = 0)
        {
            try
            {
                var dynamic = value?.Get()?.TryCast<DynamicReference>();
                if (dynamic == null) return;
                var dictionary = dynamic.Cast<Il2CppSystem.Collections.Generic.Dictionary<uint, TypedValue>>();
                int count = dictionary.Count;
                if (count == 0 || count > 200) return;
                var keys = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<uint>(count);
                dictionary.Keys.CopyTo(keys, 0);
                var identifiers = Bindings.Node.s_propertyIdentifierSet;
                foreach (uint id in keys)
                {
                    string name = identifiers?.GetInfo(id)?.Name ?? ("#" + id);
                    if (!dictionary.TryGetValue(id, out var field) || field == null) continue;
                    string fieldPath = path.Length == 0 ? name : path + "." + name;
                    record.Values[fieldPath] = field.AsString();
                    if (depth < 2) Flatten(record, fieldPath, field, depth + 1); // records inside records
                }
            }
            catch (Exception) { /* not a record, or not readable: keep the plain value */ }
        }

        private static List<Il2CppSystem.Object> Enumerate(Il2CppSystem.Object obj, int max)
        {
            var result = new List<Il2CppSystem.Object>();

            var list = obj.TryCast<Il2CppCollections.IList>();
            var collection = obj.TryCast<Il2CppCollections.ICollection>();
            if (list != null && collection != null)
            {
                int count = Math.Min(collection.Count, max);
                for (int i = 0; i < count; i++) result.Add(list[i]);
                return result;
            }

            var enumerable = obj.TryCast<Il2CppCollections.IEnumerable>();
            if (enumerable == null || obj.TryCast<Il2CppSystem.String>() != null)
            {
                result.Add(obj); // a single object: a list of one
                return result;
            }
            var enumerator = enumerable.GetEnumerator();
            while (result.Count < max && enumerator.MoveNext()) result.Add(enumerator.Current);
            return result;
        }

        /// <summary>Son okuma süre sınırına takıldı mı (bazı istekler hiç istenememiş olabilir).</summary>
        public bool LastTimedOut { get; private set; }

        private void Finish(bool timedOut)
        {
            LastTimedOut = timedOut;
            // Some values legitimately never answer (e.g. the competition of an objective that
            // has none), so unanswered values are only worth a warning on a hard timeout.
            if (_quiet) { }
            else if (timedOut)
                Plugin.L.LogWarning($"Game data read timed out ({Progress}); {_open.Count} values unanswered.");
            else if (_requested > 5) // otomatik izlemenin 5 sn'lik tek değerli tarih okumaları log'u şişirmesin
                Plugin.L.LogInfo($"Game data read finished: {Progress}, {_open.Count} without an answer, {_empty} empty"
                                 + (_slotsClosed > 0 ? $" ({_slotsClosed} boş yuva)" : "") + $", {(_clock.Elapsed.TotalSeconds > 0 ? _frames / _clock.Elapsed.TotalSeconds : 0):0} kare/sn.");
            if (!_quiet && _requested > 100) // 04.12.2026: durum okumasının (~300 değer) yanıtsızları da görülsün
            {
                foreach (var o in _open) if (o.Open) _expiredByPath[o.Path] = _expiredByPath.TryGetValue(o.Path, out var n) ? n + 1 : 1;
                if (_expiredByPath.Count > 0)
                    Plugin.L.LogInfo("Yanıtsız kalanlar: " + string.Join(", ", _expiredByPath.OrderByDescending(kv => kv.Value).Take(8).Select(kv => $"{kv.Key} {kv.Value}")));
            }
            _clock.Stop();

            foreach (var r in _bound)
            {
                try
                {
                    var key = r.Key;
                    if (key.IsValid()) _bindings.Unbind(ref key, _callback);
                }
                catch (Exception) { /* node may already be gone */ }
            }

            if (_privateCount > 0)
            {
                try
                {
                    var span = Il2CppMemory.AsSpan(PrivateRoot);
                    var key = Bindings.MakeKey(ref span);
                    _bindings.Remove(ref key);
                }
                catch (Exception e) { Plugin.L.LogWarning($"Could not remove private nodes: {e.Message}"); }
            }

            var done = _done;
            var result = _result;
            _bindings = null;
            _owner = null;
            _done = null;
            _callback = null;
            _result = null;
            _open.Clear();
            _byKey.Clear();
            _openCount = 0;
            _bound.Clear();
            _scopes.Clear();

            try { done?.Invoke(result); }
            catch (Exception e) { Plugin.L.LogWarning($"Result handler failed: {e}"); }
        }

        /// <summary>The game's UI binding tree, or null when no game is running.</summary>
        public static Bindings TryGetBindings()
        {
            try
            {
                if (GameSubsystems.TryGet<BindingSubsystem>(out var subsystem)) return subsystem;
            }
            catch (Exception) { }
            return null;
        }

        /// <summary>
        /// Reads a value the game's own UI already keeps under the "game" node (e.g.
        /// "CurrentGameDate"), without requesting anything. Null if it is not there.
        /// </summary>
        public static string Peek(Bindings bindings, string name)
        {
            try
            {
                var game = FindGameNode(bindings);
                for (var child = game?.FirstChild; child != null; child = child.NextSibling)
                    if (string.Equals(child.Name, name, StringComparison.Ordinal))
                        return child.Value?.AsString();
            }
            catch (Exception) { }
            return null;
        }

        /// <summary>Finds the permanent node named "game" near the top of the tree.</summary>
        private static Bindings.Node FindGameNode(Bindings bindings)
        {
            var root = bindings.m_root;
            if (root == null) return null;
            for (var top = root.FirstChild; top != null; top = top.NextSibling)
            {
                if (IsGame(top)) return top;
                for (var child = top.FirstChild; child != null; child = child.NextSibling)
                    if (IsGame(child)) return child;
            }
            return null;
        }

        private static bool IsGame(Bindings.Node node) =>
            string.Equals(node.Name, "game", StringComparison.Ordinal) && node.Value != null;
    }
}
