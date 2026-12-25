//! Football Manager 27's own pictures: the club logos, faces, flags and competition logos it ships for the leagues
//! it has licences for, read from the asset bundles in its install folder. The app shows one where the user's
//! graphics packs have none.
//!
//! Nothing is copied out of the game: a picture is read from its files when it is asked for, and only kept in
//! memory. The catalog (`catalog_info.bin`) names each picture by the UID the editor already knows, e.g. `club_728`
//! for Tottenham's logo, `person_29179241` for a player's photo, `nation_logo_765` for a nation's flag and
//! `comp_1301394` for a competition's logo, and gives the bundle and the asset (by GUID) it is in.

use std::collections::{HashMap, VecDeque};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, PoisonError};

use crate::addressables::Catalog;
use crate::graphics::{GraphicsCounts, Picture};
use crate::unity::{Bundle, Image, PixelRect, SerializedFile, Texture, UnityError, Value, read_objects};

/// The catalog of the bundles in the game's `AddrData` folder.
const CATALOG: &str = "catalog_info.bin";

/// The pictures are made with their longer side brought down to no less than this, by mipmap levels or by halving:
/// the app shows them at 64 pixels at most, so this is enough on screens of twice the density.
const LONGER_SIDE: u32 = 120;

/// How many pictures are kept once made.
const KEPT: usize = 512;

const TEXTURE_2D: i32 = 28;
const SPRITE: i32 = 213;
const SPRITE_ATLAS: i32 = 687_078_895;
const ASSET_BUNDLE: i32 = 142;

/// The pictures of one install of the game.
pub struct GamePictures {
    folder: PathBuf,
    entries: HashMap<(Picture, u32), Entry>,
    bundles: Mutex<HashMap<String, Arc<OpenBundle>>>,
    made: Mutex<Made>,
}

/// Where a picture is: the bundle file, and the asset's GUID in it.
struct Entry {
    bundle: String,
    asset: String,
}

/// The pictures made lately, as PNG files, and the order they were made in.
#[derive(Default)]
struct Made {
    pictures: HashMap<(Picture, u32), Arc<Vec<u8>>>,
    order: VecDeque<(Picture, u32)>,
}

/// A bundle that was read, with the pictures in it by GUID.
struct OpenBundle {
    bundle: Bundle,
    assets: HashMap<String, Asset>,
}

/// What a picture is cut from: a texture, and the part of it the picture covers (the whole of it when none).
struct Asset {
    texture: Texture,
    rect: Option<PixelRect>,
}

impl GamePictures {
    /// The folder of the game's asset bundles, for its executable `exe`. Unity keeps a game's data beside its
    /// executable, in `fm_Data` for `fm.exe`, and in the app's `Contents/Resources/Data` on macOS.
    pub fn folder_of(exe: &Path) -> Option<PathBuf> {
        let parent = exe.parent()?;
        let contents = parent.parent();
        let data = if parent.file_name()? == "MacOS" && contents?.file_name()? == "Contents" {
            contents?.join("Resources").join("Data")
        } else {
            parent.join(format!("{}_Data", exe.file_stem()?.to_str()?))
        };
        Some(data.join("StreamingAssets").join("AddrData"))
    }

    /// Reads the catalog of the bundles in `folder`; the bundles themselves are read when a picture in them is
    /// first asked for.
    pub fn open(folder: &Path) -> Result<Self, UnityError> {
        let catalog = Catalog::read(&folder.join(CATALOG))?;
        let mut entries = HashMap::new();
        for (key, locations) in catalog.keys()? {
            let Some(picture) = picture_of(&key) else {
                continue;
            };
            // A face has two locations, its texture and its sprite: the same asset in the same bundle.
            let entry = locations.into_iter().find_map(|offset| {
                let location = catalog.location(offset).ok()?;
                let bundle = location.dependencies.first().and_then(|id| bundle_file(id))?;
                Some(Entry { bundle, asset: location.internal_id })
            });
            if let Some(entry) = entry {
                entries.entry(picture).or_insert(entry);
            }
        }
        Ok(Self {
            folder: folder.to_owned(),
            entries,
            bundles: Mutex::new(HashMap::new()),
            made: Mutex::new(Made::default()),
        })
    }

    pub fn folder(&self) -> &Path {
        &self.folder
    }

    /// How many pictures of each kind the game has.
    pub fn counts(&self) -> GraphicsCounts {
        let mut counts = GraphicsCounts::default();
        for (picture, _) in self.entries.keys() {
            match picture {
                Picture::ClubLogo => counts.club_logos += 1,
                Picture::Face => counts.faces += 1,
                Picture::Flag => counts.flags += 1,
                Picture::CompetitionLogo => counts.competition_logos += 1,
            }
        }
        counts
    }

    /// The UIDs of the pictures of a kind the game has, in no order.
    pub fn ids(&self, kind: Picture) -> Vec<u32> {
        self.entries.keys().filter(|(picture, _)| *picture == kind).map(|&(_, id)| id).collect()
    }

    /// A picture as a PNG file; none where the game has none, or it cannot be read.
    pub fn png(&self, picture: Picture, id: u32) -> Option<Arc<Vec<u8>>> {
        self.make(picture, id).ok().flatten()
    }

    /// A picture as a PNG file, none where the game has none; an error says why one it has could not be made.
    pub fn make(&self, picture: Picture, id: u32) -> Result<Option<Arc<Vec<u8>>>, UnityError> {
        let key = (picture, id);
        if let Some(png) = self.made.lock().unwrap_or_else(PoisonError::into_inner).pictures.get(&key) {
            return Ok(Some(png.clone()));
        }
        let Some(entry) = self.entries.get(&key) else {
            return Ok(None);
        };
        let open = self.bundle(&entry.bundle)?;
        let asset = open.assets.get(&entry.asset).ok_or(UnityError::Format("a picture its bundle does not hold"))?;
        let png =
            Arc::new(asset.image(&open.bundle)?.png().ok_or(UnityError::Format("a picture that will not encode"))?);

        let mut made = self.made.lock().unwrap_or_else(PoisonError::into_inner);
        if made.pictures.insert(key, png.clone()).is_none() {
            made.order.push_back(key);
        }
        while made.order.len() > KEPT {
            if let Some(oldest) = made.order.pop_front() {
                made.pictures.remove(&oldest);
            }
        }
        Ok(Some(png))
    }

    /// The bundle file `name`, read the first time it is asked for.
    fn bundle(&self, name: &str) -> Result<Arc<OpenBundle>, UnityError> {
        let mut bundles = self.bundles.lock().unwrap_or_else(PoisonError::into_inner);
        if let Some(open) = bundles.get(name) {
            return Ok(open.clone());
        }
        let open = Arc::new(OpenBundle::read(&self.folder.join(name))?);
        bundles.insert(name.to_owned(), open.clone());
        Ok(open)
    }
}

/// The picture a catalog key names: `club_<uid>`, `person_<uid>`, `nation_logo_<uid>` (the flag the game shows
/// beside a name; `nation_flag_<uid>` is the one on the pitch) or `comp_<uid>`.
fn picture_of(key: &str) -> Option<(Picture, u32)> {
    let (picture, id) = [
        ("club_", Picture::ClubLogo),
        ("person_", Picture::Face),
        ("nation_logo_", Picture::Flag),
        ("comp_", Picture::CompetitionLogo),
    ]
    .into_iter()
    .find_map(|(prefix, picture)| Some((picture, key.strip_prefix(prefix)?)))?;
    if id.is_empty() || !id.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    Some((picture, id.parse().ok()?))
}

/// The file of a bundle a catalog names by an id like `{E3C4B39D6D5013477C98CD58236FED45}\club-eng_pl_assets_all.bundle`.
fn bundle_file(id: &str) -> Option<String> {
    let name = id.rsplit(['/', '\\']).next()?;
    (name.ends_with(".bundle") && !name.starts_with('.')).then(|| name.to_owned())
}

impl OpenBundle {
    /// Reads a bundle's objects: its textures, sprites and sprite atlases, and the list of its assets by GUID.
    fn read(path: &Path) -> Result<Self, UnityError> {
        let bundle = Bundle::open(path)?;
        let file = bundle
            .files()
            .iter()
            .find(|file| !file.name.ends_with(".resS") && !file.name.ends_with(".resource"))
            .ok_or(UnityError::Format("a bundle without a serialized file"))?
            .clone();
        let serialized = SerializedFile::parse(bundle.read_file(&file)?)?;
        let objects = read_objects(&serialized, &[TEXTURE_2D, SPRITE, SPRITE_ATLAS, ASSET_BUNDLE]);

        let container = objects
            .values()
            .find(|(class, _)| *class == ASSET_BUNDLE)
            .and_then(|(_, bundle)| bundle.get("m_Container")?.array())
            .ok_or(UnityError::Format("a bundle without its list of assets"))?;
        // An asset can be a texture and a sprite on it: the sprite says which part of the texture it is.
        let mut by_guid: HashMap<&str, Vec<i64>> = HashMap::new();
        for entry in container {
            if let Some(guid) = entry.get("first").and_then(Value::str)
                && let Some(path_id) = entry.get("second").and_then(|info| info.get("asset")?.local_object())
            {
                by_guid.entry(guid).or_default().push(path_id);
            }
        }
        let mut assets = HashMap::new();
        for (guid, path_ids) in by_guid {
            let of_class = |class: i32| path_ids.iter().find(|id| objects.get(id).is_some_and(|(c, _)| *c == class));
            let asset = match of_class(SPRITE) {
                Some(sprite) => sprite_asset(&objects[sprite].1, &objects),
                None => of_class(TEXTURE_2D)
                    .and_then(|texture| Texture::from_value(&objects[texture].1))
                    .map(|texture| Asset { texture, rect: None }),
            };
            if let Some(asset) = asset {
                assets.insert(guid.to_owned(), asset);
            }
        }
        Ok(Self { bundle, assets })
    }
}

/// The part of a texture a sprite shows. A sprite packed in an atlas finds its place in the atlas's render data;
/// another one has it in its own. One the atlas turned to fit is left out.
fn sprite_asset(sprite: &Value, objects: &HashMap<i64, (i32, Value)>) -> Option<Asset> {
    let render = match sprite.get("m_SpriteAtlas").and_then(Value::local_object) {
        Some(atlas) => {
            let key = sprite.get("m_RenderDataKey")?;
            let map = objects.get(&atlas)?.1.get("m_RenderDataMap")?.array()?;
            map.iter().find(|pair| pair.get("first") == Some(key))?.get("second")?
        }
        None => sprite.get("m_RD")?,
    };
    // Bits 2 to 5 of the settings say how the sprite was turned or flipped to fit.
    if (render.get("settingsRaw")?.int()? >> 2) & 0xF != 0 {
        return None;
    }
    let texture = Texture::from_value(&objects.get(&render.get("texture")?.local_object()?)?.1)?;
    let rect = render.get("textureRect")?;
    let number = |name: &str| -> Option<u32> {
        let value = rect.get(name)?.float()?.round();
        (0.0..=f64::from(u16::MAX)).contains(&value).then_some(value as u32)
    };
    let rect = PixelRect { x: number("x")?, y: number("y")?, width: number("width")?, height: number("height")? };
    let fits = rect.width > 0
        && rect.height > 0
        && rect.x + rect.width <= texture.width
        && rect.y + rect.height <= texture.height;
    fits.then_some(Asset { texture, rect: Some(rect) })
}

impl Asset {
    /// The picture, from the smallest mipmap level that keeps it big enough, halved while it is still twice that.
    fn image(&self, bundle: &Bundle) -> Result<Image, UnityError> {
        let full =
            self.rect.unwrap_or(PixelRect { x: 0, y: 0, width: self.texture.width, height: self.texture.height });
        let (level, rect) = level_and_rect(&self.texture, full);
        let mut image = self.texture.decode(bundle, level, rect)?;
        while image.width.max(image.height) / 2 >= LONGER_SIDE {
            image = image.halved();
        }
        Ok(image)
    }
}

/// The smallest mipmap level at which `rect` keeps its longer side at `LONGER_SIDE` or more, and `rect` in it.
fn level_and_rect(texture: &Texture, rect: PixelRect) -> (u32, PixelRect) {
    let longer = rect.width.max(rect.height);
    let mut level = 0;
    while level + 1 < texture.mips && longer >> (level + 1) >= LONGER_SIDE {
        level += 1;
    }
    let (width, height) = texture.level_size(level);
    let scale = 1u32 << level;
    let (x, y) = (rect.x / scale, rect.y / scale);
    let right = (rect.x + rect.width).div_ceil(scale).min(width);
    let top = (rect.y + rect.height).div_ceil(scale).min(height);
    (level, PixelRect { x, y, width: right.saturating_sub(x).max(1), height: top.saturating_sub(y).max(1) })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::unity::TextureFormat;

    #[test]
    fn reads_keys() {
        assert_eq!(picture_of("club_728"), Some((Picture::ClubLogo, 728)));
        assert_eq!(picture_of("person_29179241"), Some((Picture::Face, 29_179_241)));
        assert_eq!(picture_of("nation_logo_765"), Some((Picture::Flag, 765)));
        assert_eq!(picture_of("comp_1301394"), Some((Picture::CompetitionLogo, 1_301_394)));
        assert_eq!(picture_of("nation_flag_765"), None, "the flag on the pitch");
        assert_eq!(picture_of("club_none_kits_back_outfield_home"), None);
        assert_eq!(picture_of("portrait_male-3-12-21-0-4"), None);
        assert_eq!(picture_of("club_"), None);
        assert_eq!(picture_of("club_+7"), None);
    }

    #[test]
    fn names_bundle_files() {
        assert_eq!(
            bundle_file("{E3C4B39D6D5013477C98CD58236FED45}\\club-eng_pl_assets_all.bundle").as_deref(),
            Some("club-eng_pl_assets_all.bundle")
        );
        assert_eq!(bundle_file("x/players-mex_assets_all.bundle").as_deref(), Some("players-mex_assets_all.bundle"));
        assert_eq!(bundle_file("..\\.bundle"), None);
        assert_eq!(bundle_file("catalog_info.bin"), None);
    }

    #[test]
    fn finds_the_data_folder() {
        assert_eq!(
            GamePictures::folder_of(Path::new(
                "/Steam/common/Football Manager 27/fm.app/Contents/MacOS/Football Manager 27"
            )),
            Some(PathBuf::from(
                "/Steam/common/Football Manager 27/fm.app/Contents/Resources/Data/StreamingAssets/AddrData"
            ))
        );
        assert_eq!(
            GamePictures::folder_of(Path::new("/Games/Football Manager 27/Content/fm.exe")),
            Some(PathBuf::from("/Games/Football Manager 27/Content/fm_Data/StreamingAssets/AddrData"))
        );
    }

    fn texture(width: u32, height: u32, mips: u32) -> Texture {
        Texture::from_value(&Value::Object(vec![
            ("m_Width".into(), Value::Int(width.into())),
            ("m_Height".into(), Value::Int(height.into())),
            ("m_TextureFormat".into(), Value::Int(25)),
            ("m_MipCount".into(), Value::Int(mips.into())),
            ("image data".into(), Value::Bytes(Vec::new())),
        ]))
        .expect("a texture")
    }

    #[test]
    fn picks_mipmap_levels() {
        let whole = |side| PixelRect { x: 0, y: 0, width: side, height: side };
        // A club logo: 512 pixels, ten levels; 128 is the smallest that keeps 120.
        assert_eq!(level_and_rect(&texture(512, 512, 10), whole(512)), (2, whole(128)));
        // A face: 250 pixels of a 256-pixel texture; 125 is enough.
        let face = level_and_rect(&texture(256, 256, 9), whole(250));
        assert_eq!(face, (1, whole(125)));
        // A flag in an atlas without levels stays at level 0.
        let flag = PixelRect { x: 260, y: 820, width: 256, height: 160 };
        assert_eq!(level_and_rect(&texture(2048, 2048, 1), flag), (0, flag));
        assert_eq!(texture(2048, 2048, 1).format, TextureFormat::Bc7);
    }

    #[test]
    fn reads_a_catalog_into_entries() {
        let folder = std::env::temp_dir().join(format!("fmlibre-game-pictures-{}", std::process::id()));
        std::fs::create_dir_all(&folder).expect("folder");
        let mut writer = crate::addressables::tests::CatalogWriter::new();
        let bundle = "{E3C4B39D6D5013477C98CD58236FED45}\\players-eng_pl_assets_all.bundle";
        let texture = writer.location("0c5b732f6d2e77d49b7bc2275eb5ad56", bundle, "UnityEngine.Texture2D");
        let sprite = writer.location("0c5b732f6d2e77d49b7bc2275eb5ad56", bundle, "UnityEngine.Sprite");
        let logo = writer.location("2364bfe421fd40349bac8f8c5997b51e", "{X}\\club-eng_pl_assets_all.bundle", "T");
        let kit = writer.location("1bf0d5a21fea33b438f2bafafd987d21", "{X}\\kits2d-eng_pl_assets_all.bundle", "T");
        let data = writer.finish(&[
            ("person_29179241", vec![texture, sprite]),
            ("club_728", vec![logo]),
            ("kit2d_728_home", vec![kit]),
        ]);
        std::fs::write(folder.join(CATALOG), data).expect("catalog");

        let pictures = GamePictures::open(&folder).expect("pictures");
        let counts = pictures.counts();
        assert_eq!((counts.club_logos, counts.faces, counts.flags, counts.competition_logos), (1, 1, 0, 0));
        assert_eq!(pictures.ids(Picture::ClubLogo), [728]);
        let face = &pictures.entries[&(Picture::Face, 29_179_241)];
        assert_eq!(
            (face.bundle.as_str(), face.asset.as_str()),
            ("players-eng_pl_assets_all.bundle", "0c5b732f6d2e77d49b7bc2275eb5ad56")
        );
        // The bundle is not there: the picture cannot be made, and that is an error, not a panic.
        assert!(pictures.make(Picture::ClubLogo, 728).is_err());
        assert_eq!(pictures.png(Picture::ClubLogo, 728), None);
        assert!(matches!(pictures.make(Picture::ClubLogo, 1), Ok(None)));
        std::fs::remove_dir_all(&folder).expect("clean up");
        assert!(GamePictures::open(&folder).is_err(), "no catalog, no pictures");
    }
}
