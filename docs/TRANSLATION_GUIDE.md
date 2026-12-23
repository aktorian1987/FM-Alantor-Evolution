# FMAE Community Translation Guide

FM Alantor Evolution (FMAE) uses a data-driven JSON localization system so community translators can add new languages without writing Python code or rebuilding the application.

## 1. Create a New Language File

1. Copy `fmde_desktop/locales/en.json` as your starting template.
2. Rename the copy using a standard **BCP 47** language tag:
   - Single-region or neutral: `de.json`, `es.json`, `fr.json`, `it.json`, `ja.json`, `ko.json`
   - Region/script-specific: `zh-CN.json`, `zh-TW.json`, `pt-BR.json`, `es-419.json`
3. Save the file as **UTF-8 (without BOM)** JSON.

## 2. Metadata (`meta`)

Update the `meta` object at the top of your JSON file:

```json
"meta": {
  "code": "de",
  "native_name": "Deutsch",
  "english_name": "German",
  "short_label": "DE",
  "locale_tags": ["de", "de-DE", "de-AT", "de-CH"],
  "decimal_sep": ",",
  "thousands_sep": ".",
  "date_format": "%d.%m.%Y",
  "qt_date_format": "dd.MM.yyyy",
  "contributors": ["YourGitHubName"]
}
```

- `code`: Canonical BCP 47 tag (matches the filename).
- `native_name`: Displayed in the language switcher in its own language.
- `locale_tags`: OS locale tags that should auto-detect this language on first launch.
- `decimal_sep`, `thousands_sep`, `date_format`, `qt_date_format`: Local number and date formatting.

## 3. Translating `strings` & Placeholder Rules

- Translate only the **values** in `"strings"`; never rename the keys.
- Preserve every `{placeholder}` **verbatim** (same spelling and braces), e.g. `{chg}`, `{excl}`, `{cap}`, `{rel}`, `{val}`, `{matched}`.
  - Any key with mismatched placeholders is automatically skipped at load time and falls back to English.
- Keep technical Football Manager terms (`CA`, `PA`, `ΔPA`, `UID`, `FMAE`, `RollSeason`) consistent throughout the file.
- Missing keys safely fall back to **English (`en`) → Turkish (`tr`) → key**.

## 4. Translating Engine Reasons (`reason_phrases`)

The `fmde_v2.2` engine emits Turkish diagnostic reason strings. You can localize them via `"reason_phrases"` — an ordered list of `[turkish_source, translated_target]` pairs:

```json
"reason_phrases": [
  ["beklentinin üstünde", "über Erwartung"],
  ["düşük aktiflik kaybı", "Aktivitätsverlust"]
]
```

**Important:** Place longer phrases **before** shorter phrases so shorter substrings cannot corrupt longer expressions.

## 5. Testing Locally (No Rebuild Required)

1. Place your `.json` file into the `locales/` folder **next to `FMAE.exe`** (for portable builds) or `<repo_root>/locales/` (when running from source).
2. Restart FMAE — your language will appear automatically in the top-right language switcher and in **Settings → Interface Language**.
3. Built-in languages (`tr`, `en`, `zh-CN`) cannot be overwritten by external files; external files must be pure JSON (scripts/executables are ignored).

## 6. Validating Your Translation

From a source checkout, run:

```powershell
python -c "from fmde_desktop import i18n; print(i18n.validate_locale_coverage('de', 'en')); print(i18n.get_locale_diagnostics())"
```

Verify that:
- `missing_keys` is empty (or intentionally deferred to English fallback),
- `placeholder_mismatches` is empty (`[]`),
- `get_locale_diagnostics()` reports no JSON/UTF-8 errors.

## 7. Contributing Back

Open a Pull Request or GitHub Issue attaching your validated `<code >.json` file. All translations distributed with FMAE are licensed under **GNU GPL v3.0**, and contributors are credited in `CREDITS.md` and release notes.
