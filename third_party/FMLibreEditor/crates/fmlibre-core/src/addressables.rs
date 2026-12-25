//! The content catalog of Unity's Addressables, in the binary form of Addressables 2, as Football Manager 27 ships it
//! for the asset bundles of its pictures (`AddrData/catalog_info.bin`): which bundle, and which asset in it, each key
//! such as `club_728` names.
//!
//! The file is one buffer that everything points into by offset. A block of data (an array, a string) has its size
//! in bytes in the four bytes before it. A string offset with the top bit set is UTF-16; one with the next bit set is
//! a list of parts joined by a separator, each node holding a part and the node before it (so that strings with the
//! same start share it).

use std::path::Path;

use crate::unity::{Reader, Result, UnityError};

const MAGIC: u32 = 0x0DE3_8942;
const VERSION: u32 = 2;
const NONE: u32 = u32::MAX;
const UNICODE: u32 = 0x8000_0000;
const DYNAMIC: u32 = 0x4000_0000;
const OFFSET: u32 = 0x3FFF_FFFF;

/// A catalog, read whole.
pub struct Catalog {
    data: Vec<u8>,
    keys: u32,
}

/// Where a key's asset is.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Location {
    /// The asset's id within its bundle: for FM27's pictures, the GUID of the asset (32 hex digits).
    pub internal_id: String,
    /// The asset's class, e.g. `UnityEngine.Texture2D`.
    pub type_name: Option<String>,
    /// The internal ids of the locations it depends on: the bundles it is in, e.g.
    /// `{…}\club-eng_pl_assets_all.bundle`.
    pub dependencies: Vec<String>,
}

impl Catalog {
    pub fn read(path: &Path) -> Result<Self> {
        Self::parse(std::fs::read(path)?)
    }

    pub fn parse(data: Vec<u8>) -> Result<Self> {
        let mut header = Reader::new(&data, false);
        if header.u32()? != MAGIC || header.u32()? != VERSION {
            return Err(UnityError::Format("not a binary Addressables catalog of version 2"));
        }
        let keys = header.u32()?;
        Ok(Self { data, keys })
    }

    fn u32_at(&self, offset: u32) -> Result<u32> {
        Reader::at(&self.data, offset as usize, false).u32()
    }

    /// The block of data at `offset`, by the size before it.
    fn block(&self, offset: u32) -> Result<&[u8]> {
        let size_at = (offset as usize).checked_sub(4).ok_or(UnityError::Format("a block at the start"))?;
        let mut reader = Reader::at(&self.data, size_at, false);
        let size = reader.u32()? as usize;
        reader.bytes(size)
    }

    /// The offsets of an array of offsets.
    fn offsets(&self, offset: u32) -> Result<Vec<u32>> {
        if offset == NONE {
            return Ok(Vec::new());
        }
        let block = self.block(offset)?;
        Ok(block.as_chunks::<4>().0.iter().map(|&bytes| u32::from_le_bytes(bytes)).collect())
    }

    /// A string written whole, ASCII or UTF-16.
    fn plain_string(&self, id: u32) -> Result<String> {
        let block = self.block(id & OFFSET)?;
        if id & UNICODE != 0 {
            let units: Vec<u16> = block.as_chunks::<2>().0.iter().map(|&pair| u16::from_le_bytes(pair)).collect();
            return Ok(String::from_utf16_lossy(&units));
        }
        Ok(String::from_utf8_lossy(block).into_owned())
    }

    /// A string, written whole or in parts joined by `separator`.
    pub fn string(&self, id: u32, separator: char) -> Result<Option<String>> {
        if id == NONE {
            return Ok(None);
        }
        if id & DYNAMIC == 0 {
            return self.plain_string(id).map(Some);
        }
        let mut parts = Vec::new();
        let mut node = id & OFFSET;
        while node != NONE {
            // No string has this many parts: the nodes would be going round in a circle.
            if parts.len() > 1024 {
                return Err(UnityError::Format("a string of too many parts"));
            }
            parts.push(self.plain_string(self.u32_at(node)?)?);
            node = self.u32_at(node.checked_add(4).ok_or(UnityError::Format("a part past the end"))?)?;
        }
        parts.reverse();
        Ok(Some(parts.join(&separator.to_string())))
    }

    /// The class name of the type at `offset`, e.g. `System.String`.
    fn type_name(&self, offset: u32) -> Result<Option<String>> {
        if offset == NONE {
            return Ok(None);
        }
        let class = self.u32_at(offset.checked_add(4).ok_or(UnityError::Format("a type past the end"))?)?;
        self.string(class, '.')
    }

    /// Every key that is a string, with the offsets of its locations. A key that cannot be read is left out.
    pub fn keys(&self) -> Result<Vec<(String, Vec<u32>)>> {
        let block = self.block(self.keys)?;
        let mut keys = Vec::with_capacity(block.len() / 8);
        for &[a, b, c, d, e, f, g, h] in block.as_chunks::<8>().0 {
            let name = u32::from_le_bytes([a, b, c, d]);
            let locations = u32::from_le_bytes([e, f, g, h]);
            if let Ok(Some(name)) = self.key_name(name)
                && let Ok(locations) = self.offsets(locations)
            {
                keys.push((name, locations));
            }
        }
        Ok(keys)
    }

    /// A key's name when it is a string: the key is a type and a value, and a string's value is the string and
    /// the separator its parts are joined by.
    fn key_name(&self, offset: u32) -> Result<Option<String>> {
        let type_offset = self.u32_at(offset)?;
        if self.type_name(type_offset)?.as_deref() != Some("System.String") {
            return Ok(None);
        }
        let value = self.u32_at(offset.checked_add(4).ok_or(UnityError::Format("a key past the end"))?)?;
        let id = self.u32_at(value)?;
        let separator = char::from_u32(self.u32_at(value.checked_add(4).ok_or(UnityError::Format("past the end"))?)?);
        self.string(id, separator.unwrap_or('/'))
    }

    /// A location: its primary key, internal id, provider, dependencies, their hash, extra data and type.
    pub fn location(&self, offset: u32) -> Result<Location> {
        let mut reader = Reader::at(&self.data, offset as usize, false);
        let _primary_key = reader.u32()?;
        let internal_id = reader.u32()?;
        let _provider = reader.u32()?;
        let dependencies = reader.u32()?;
        let _dependency_hash = reader.u32()?;
        let _extra_data = reader.u32()?;
        let type_offset = reader.u32()?;
        let internal_id = self.string(internal_id, '/')?.ok_or(UnityError::Format("a location without an id"))?;
        let dependencies = self
            .offsets(dependencies)?
            .into_iter()
            .map(|dependency| {
                let mut reader = Reader::at(&self.data, dependency as usize, false);
                reader.u32()?;
                let id = reader.u32()?;
                self.string(id, '/')?.ok_or(UnityError::Format("a dependency without an id"))
            })
            .collect::<Result<Vec<_>>>()?;
        Ok(Location { internal_id, type_name: self.type_name(type_offset)?, dependencies })
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    /// Writes a catalog as Addressables 2 lays one out, for the tests.
    pub(crate) struct CatalogWriter {
        data: Vec<u8>,
    }

    impl CatalogWriter {
        pub(crate) fn new() -> Self {
            // The header: magic, version, the keys' offset (filled in by `finish`) and five offsets this does not read.
            let mut data = Vec::new();
            for word in [MAGIC, VERSION, 0, NONE, NONE, NONE, NONE, NONE] {
                data.extend_from_slice(&word.to_le_bytes());
            }
            Self { data }
        }

        fn offset(&self) -> u32 {
            u32::try_from(self.data.len()).expect("a small catalog")
        }

        /// A block of data with its size before it.
        fn block(&mut self, bytes: &[u8]) -> u32 {
            self.data.extend_from_slice(&u32::try_from(bytes.len()).expect("small").to_le_bytes());
            let at = self.offset();
            self.data.extend_from_slice(bytes);
            at
        }

        fn words(&mut self, words: &[u32]) -> u32 {
            let bytes: Vec<u8> = words.iter().flat_map(|word| word.to_le_bytes()).collect();
            self.block(&bytes)
        }

        /// A string in parts joined by `separator`, the way the catalog shares their start.
        fn dynamic(&mut self, text: &str, separator: char) -> u32 {
            let mut node = NONE;
            for part in text.split(separator) {
                let part = self.block(part.as_bytes());
                node = self.words(&[part, node]);
            }
            node | DYNAMIC
        }

        fn type_of(&mut self, class: &str) -> u32 {
            let assembly = self.block(b"mscorlib");
            let class = self.dynamic(class, '.');
            self.words(&[assembly, class])
        }

        /// A location of `internal_id` in `bundle`, of `class`.
        pub(crate) fn location(&mut self, internal_id: &str, bundle: &str, class: &str) -> u32 {
            let bundle_id = self.dynamic(bundle, '/');
            let bundle_location = self.words(&[NONE, bundle_id, NONE, NONE, 0, NONE, NONE]);
            let dependencies = self.words(&[bundle_location]);
            let id = self.block(internal_id.as_bytes());
            let class = self.type_of(class);
            self.words(&[NONE, id, NONE, dependencies, 0, NONE, class])
        }

        /// Writes the keys, each a string with its locations, and returns the catalog.
        pub(crate) fn finish(mut self, keys: &[(&str, Vec<u32>)]) -> Vec<u8> {
            let string_type = self.type_of("System.String");
            let mut pairs = Vec::new();
            for (name, locations) in keys {
                let id = self.dynamic(name, '_');
                let value = self.words(&[id, u32::from('_')]);
                let key = self.words(&[string_type, value]);
                let locations = self.words(locations);
                pairs.extend([key, locations]);
            }
            let keys = self.words(&pairs);
            self.data[8..12].copy_from_slice(&keys.to_le_bytes());
            self.data
        }
    }

    #[test]
    fn reads_keys_and_locations() {
        let mut writer = CatalogWriter::new();
        let logo = writer.location(
            "2364bfe421fd40349bac8f8c5997b51e",
            "{E3C4B39D6D5013477C98CD58236FED45}\\club-eng_pl_assets_all.bundle",
            "UnityEngine.Texture2D",
        );
        let data = writer.finish(&[("club_728", vec![logo])]);
        let catalog = Catalog::parse(data).expect("catalog");
        let keys = catalog.keys().expect("keys");
        assert_eq!(keys.len(), 1);
        assert_eq!(keys[0].0, "club_728");
        let location = catalog.location(keys[0].1[0]).expect("location");
        assert_eq!(location.internal_id, "2364bfe421fd40349bac8f8c5997b51e");
        assert_eq!(location.type_name.as_deref(), Some("UnityEngine.Texture2D"));
        assert_eq!(location.dependencies, ["{E3C4B39D6D5013477C98CD58236FED45}\\club-eng_pl_assets_all.bundle"]);
    }

    #[test]
    fn refuses_other_files() {
        assert!(Catalog::parse(b"UnityFS\0\0\0\0\x08".to_vec()).is_err());
        assert!(Catalog::parse(Vec::new()).is_err());
    }
}
