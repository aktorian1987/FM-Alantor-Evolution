using System;
using System.IO;
using System.Reflection;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using BepInEx.Unity.IL2CPP;
using UnityEngine;

namespace DynamicAbility.Loader
{
    /// <summary>
    /// Oyun açıkken güncelleme (kullanıcı, 30.11.2026: "her seferinde oyunu kapatıp açmak işlerimizi yavaşlatıyor").
    /// BepInEx yalnızca bu küçük yükleyiciyi yükler. Asıl kod <c>DynamicAbility.Logic.bin</c> dosyasından bayt olarak
    /// yüklenir (dosya kilitlenmez); dosya değişince, eklenti boştayken (okuma/yazma yokken) eski kod kapatılır, yenisi
    /// başlatılır. Yeni dosya yüklenemezse eski kod çalışmaya devam eder.
    /// </summary>
    [BepInPlugin(Guid, "Dynamic Ability", "0.9.0")]
    public class LoaderPlugin : BasePlugin
    {
        public const string Guid = "local.dynamicability.fm27"; // eskisiyle aynı: config dosyası değişmez

        internal static LoaderPlugin Instance;

        public override void Load()
        {
            Instance = this;
            AddComponent<LoaderBehaviour>();
            Log.LogInfo("Dynamic Ability yükleyicisi hazır (oyun açıkken güncellenebilir).");
        }

        internal ConfigFile ConfigFile => Config;
        internal ManualLogSource Logger => Log;
    }

    public class LoaderBehaviour : MonoBehaviour
    {
        private const string LogicFile = "DynamicAbility.Logic.bin";

        public LoaderBehaviour(IntPtr ptr) : base(ptr) { }

        private Action _update, _shutdown;
        private Func<bool> _canUnload;
        private DateTime _loadedStamp, _seenStamp;
        private long _seenSize = -1;
        private float _nextCheck;
        private int _generation;
        private bool _failedLogged;

        private void Update()
        {
            try
            {
                if (Time.unscaledTime >= _nextCheck)
                {
                    _nextCheck = Time.unscaledTime + 2f;
                    CheckFile();
                }
                _update?.Invoke();
            }
            catch (Exception e)
            {
                LoaderPlugin.Instance?.Logger.LogWarning("Dynamic Ability: " + e.Message);
            }
        }

        private void CheckFile()
        {
            string path = Path.Combine(Path.GetDirectoryName(typeof(LoaderBehaviour).Assembly.Location) ?? Paths.PluginPath, LogicFile);
            var info = new FileInfo(path);
            if (!info.Exists)
            {
                if (!_failedLogged) { _failedLogged = true; LoaderPlugin.Instance.Logger.LogWarning($"Dynamic Ability: {path} bulunamadı."); }
                return;
            }
            var stamp = info.LastWriteTimeUtc;
            if (_update != null && stamp == _loadedStamp) return;
            // Dosya yazılırken yüklenmesin: iki kontrolde (2 sn arayla) aynı boyut ve tarih.
            if (stamp != _seenStamp || info.Length != _seenSize) { _seenStamp = stamp; _seenSize = info.Length; return; }
            if (_canUnload != null && !_canUnload()) return; // okuma/yazma sürüyor: sonra

            Assembly assembly;
            Type entry;
            try
            {
                assembly = Assembly.Load(File.ReadAllBytes(path));
                entry = assembly.GetType("DynamicAbility.Entry", true);
            }
            catch (Exception e)
            {
                _loadedStamp = stamp; // aynı bozuk dosyayı tekrar tekrar deneme
                LoaderPlugin.Instance.Logger.LogWarning($"Dynamic Ability: yeni sürüm yüklenemedi, eskisi çalışmaya devam ediyor: {e.Message}");
                return;
            }

            bool reload = _update != null;
            try { _shutdown?.Invoke(); }
            catch (Exception e) { LoaderPlugin.Instance.Logger.LogWarning("Dynamic Ability: eski sürüm kapatılırken: " + e.Message); }
            _update = null; _shutdown = null; _canUnload = null;
            _loadedStamp = stamp;

            try
            {
                const BindingFlags flags = BindingFlags.Public | BindingFlags.Static;
                var start = (Action<ConfigFile, ManualLogSource, Il2CppSystem.Object, bool>)Delegate.CreateDelegate(
                    typeof(Action<ConfigFile, ManualLogSource, Il2CppSystem.Object, bool>), entry.GetMethod("Start", flags));
                var update = (Action)Delegate.CreateDelegate(typeof(Action), entry.GetMethod("Update", flags));
                var shutdown = (Action)Delegate.CreateDelegate(typeof(Action), entry.GetMethod("Shutdown", flags));
                var canUnload = (Func<bool>)Delegate.CreateDelegate(typeof(Func<bool>), entry.GetMethod("CanUnload", flags));
                start(LoaderPlugin.Instance.ConfigFile, LoaderPlugin.Instance.Logger, this, reload);
                _update = update; _shutdown = shutdown; _canUnload = canUnload;
            }
            catch (Exception e)
            {
                LoaderPlugin.Instance.Logger.LogWarning($"Dynamic Ability: kod başlatılamadı (dosya düzeltilince yeniden denenir): {e}");
                return;
            }
            _generation++;
            LoaderPlugin.Instance.Logger.LogInfo($"Dynamic Ability: kod {(reload ? "yeniden " : "")}yüklendi (sürüm {_generation}, {stamp.ToLocalTime():dd.MM.yyyy HH:mm:ss}).");
        }
    }
}
