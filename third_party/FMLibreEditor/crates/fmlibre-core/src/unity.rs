//! The parts of Unity's file formats needed to read the pictures Football Manager 27 ships (see `game_pictures`):
//! asset bundles (UnityFS, cut into LZ4 blocks), the serialized files in them, read through the type trees they carry,
//! and the textures they hold (BC1, BC3 and BC7 blocks, or plain RGBA).
//!
//! Every read checks its bounds: a file this does not expect is an error, never a panic.

use std::collections::HashMap;
use std::fmt;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

/// Why a bundle, or something in it, could not be read.
#[derive(Debug)]
pub enum UnityError {
    Io(std::io::Error),
    /// The data is not laid out as expected: what was wrong.
    Format(&'static str),
}

impl fmt::Display for UnityError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            UnityError::Io(err) => write!(f, "{err}"),
            UnityError::Format(what) => f.write_str(what),
        }
    }
}

impl std::error::Error for UnityError {}

impl From<std::io::Error> for UnityError {
    fn from(err: std::io::Error) -> Self {
        UnityError::Io(err)
    }
}

pub type Result<T> = std::result::Result<T, UnityError>;

const PAST_THE_END: UnityError = UnityError::Format("read past the end");

/// Reads numbers and strings from bytes, big- or little-endian.
pub(crate) struct Reader<'a> {
    data: &'a [u8],
    pub(crate) pos: usize,
    big: bool,
}

macro_rules! number {
    ($name:ident, $type:ty) => {
        pub(crate) fn $name(&mut self) -> Result<$type> {
            let bytes = self.array()?;
            Ok(if self.big { <$type>::from_be_bytes(bytes) } else { <$type>::from_le_bytes(bytes) })
        }
    };
}

impl<'a> Reader<'a> {
    pub(crate) fn new(data: &'a [u8], big: bool) -> Self {
        Self { data, pos: 0, big }
    }

    pub(crate) fn at(data: &'a [u8], pos: usize, big: bool) -> Self {
        Self { data, pos, big }
    }

    pub(crate) fn bytes(&mut self, count: usize) -> Result<&'a [u8]> {
        let end = self.pos.checked_add(count).ok_or(PAST_THE_END)?;
        let bytes = self.data.get(self.pos..end).ok_or(PAST_THE_END)?;
        self.pos = end;
        Ok(bytes)
    }

    fn array<const N: usize>(&mut self) -> Result<[u8; N]> {
        let mut array = [0; N];
        array.copy_from_slice(self.bytes(N)?);
        Ok(array)
    }

    pub(crate) fn u8(&mut self) -> Result<u8> {
        Ok(self.bytes(1)?[0])
    }

    number!(u16, u16);
    number!(i16, i16);
    number!(u32, u32);
    number!(i32, i32);
    number!(u64, u64);
    number!(i64, i64);
    number!(f32, f32);
    number!(f64, f64);

    /// A count or a length written as a 32-bit number: never negative, and no more than there are bytes left.
    fn count(&mut self) -> Result<usize> {
        let count = usize::try_from(self.i32()?).map_err(|_| UnityError::Format("a negative count"))?;
        if count > self.data.len().saturating_sub(self.pos) {
            return Err(UnityError::Format("a count past the end"));
        }
        Ok(count)
    }

    /// A string ended by a zero byte.
    fn cstr(&mut self) -> Result<&'a str> {
        let rest = self.data.get(self.pos..).ok_or(PAST_THE_END)?;
        let len = memchr::memchr(0, rest).ok_or(PAST_THE_END)?;
        let text = std::str::from_utf8(&rest[..len]).map_err(|_| UnityError::Format("a string that is not UTF-8"))?;
        self.pos += len + 1;
        Ok(text)
    }

    /// Moves on to the next multiple of `size` (counted from the start of the data).
    fn align(&mut self, size: usize) {
        self.pos = self.pos.div_ceil(size) * size;
    }
}

// ---------------------------------------------------------------------------
// bundles

/// A UnityFS asset bundle. Its files lie in one stream cut into blocks, each compressed on its own, so that a part
/// of a file can be read without the rest.
#[derive(Debug)]
pub struct Bundle {
    path: PathBuf,
    blocks: Vec<Block>,
    files: Vec<BundleFile>,
}

#[derive(Debug)]
struct Block {
    /// Where its bytes are in the bundle file.
    at: u64,
    packed: u32,
    /// Its size once unpacked, and where that starts in the stream.
    size: u32,
    start: u64,
    compression: u32,
}

/// A file in a bundle: a serialized file (`CAB-…`), or the texture data that goes with one (`CAB-….resS`).
#[derive(Debug, Clone)]
pub struct BundleFile {
    pub name: String,
    /// Where it is in the bundle's stream.
    pub offset: u64,
    pub size: u64,
}

/// The block information is at the end of the file rather than after the header.
const BLOCKS_INFO_AT_END: u32 = 0x80;
/// The blocks start at a multiple of 16.
const BLOCKS_PADDED: u32 = 0x200;

impl Bundle {
    pub fn open(path: &Path) -> Result<Self> {
        let mut file = File::open(path)?;
        let len = file.metadata()?.len();
        // The header is a signature, a version, two version strings and three sizes: well under 256 bytes.
        let mut head = vec![0; usize::try_from(len.min(256)).unwrap_or(256)];
        file.read_exact(&mut head)?;
        let mut header = Reader::new(&head, true);
        if header.bytes(8)? != b"UnityFS\0" {
            return Err(UnityError::Format("not a UnityFS bundle"));
        }
        let version = header.u32()?;
        if !(6..=8).contains(&version) {
            return Err(UnityError::Format("a UnityFS version this does not know"));
        }
        header.cstr()?;
        header.cstr()?;
        header.i64()?;
        let info_packed = header.u32()?;
        let info_size = header.u32()?;
        let flags = header.u32()?;
        if version >= 7 {
            header.align(16);
        }
        let header_end = header.pos as u64;

        let info_at = if flags & BLOCKS_INFO_AT_END != 0 {
            len.checked_sub(u64::from(info_packed)).ok_or(PAST_THE_END)?
        } else {
            header_end
        };
        let mut packed = vec![0; info_packed as usize];
        file.seek(SeekFrom::Start(info_at))?;
        file.read_exact(&mut packed)?;
        let info = unpack(&packed, info_size as usize, flags & 0x3F)?;

        let mut data_at =
            if flags & BLOCKS_INFO_AT_END != 0 { header_end } else { header_end + u64::from(info_packed) };
        if flags & BLOCKS_PADDED != 0 {
            data_at = data_at.div_ceil(16) * 16;
        }
        let mut info = Reader::new(&info, true);
        info.bytes(16)?;
        let count = info.count()?;
        let mut blocks = Vec::with_capacity(count);
        let mut start = 0;
        for _ in 0..count {
            let size = info.u32()?;
            let packed = info.u32()?;
            let compression = u32::from(info.u16()? & 0x3F);
            blocks.push(Block { at: data_at, packed, size, start, compression });
            data_at += u64::from(packed);
            start += u64::from(size);
        }
        let count = info.count()?;
        let mut files = Vec::with_capacity(count);
        for _ in 0..count {
            let offset = u64::try_from(info.i64()?).map_err(|_| UnityError::Format("a negative offset"))?;
            let size = u64::try_from(info.i64()?).map_err(|_| UnityError::Format("a negative size"))?;
            info.u32()?;
            let name = info.cstr()?.to_owned();
            files.push(BundleFile { name, offset, size });
        }
        Ok(Self { path: path.to_owned(), blocks, files })
    }

    pub fn files(&self) -> &[BundleFile] {
        &self.files
    }

    /// The file of the bundle called `name`.
    pub fn file(&self, name: &str) -> Option<&BundleFile> {
        self.files.iter().find(|file| file.name == name)
    }

    /// `len` bytes of the stream, from `start`: only the blocks they are in are read and unpacked.
    pub fn read(&self, start: u64, len: usize) -> Result<Vec<u8>> {
        let end = start.checked_add(len as u64).ok_or(PAST_THE_END)?;
        let mut out = Vec::with_capacity(len);
        let mut file = File::open(&self.path)?;
        let first = self.blocks.partition_point(|block| block.start + u64::from(block.size) <= start);
        for block in self.blocks.iter().skip(first) {
            if block.start >= end || out.len() == len {
                break;
            }
            let mut packed = vec![0; block.packed as usize];
            file.seek(SeekFrom::Start(block.at))?;
            file.read_exact(&mut packed)?;
            let data = unpack(&packed, block.size as usize, block.compression)?;
            let from = usize::try_from(start.saturating_sub(block.start)).map_err(|_| PAST_THE_END)?;
            let to = usize::try_from(end - block.start).map_or(data.len(), |to| to.min(data.len()));
            out.extend_from_slice(data.get(from..to).ok_or(PAST_THE_END)?);
        }
        if out.len() != len {
            return Err(PAST_THE_END);
        }
        Ok(out)
    }

    /// The whole of one of its files.
    pub fn read_file(&self, file: &BundleFile) -> Result<Vec<u8>> {
        self.read(file.offset, usize::try_from(file.size).map_err(|_| PAST_THE_END)?)
    }
}

/// A block or the block information, unpacked to its `size`.
fn unpack(packed: &[u8], size: usize, compression: u32) -> Result<Vec<u8>> {
    match compression {
        0 if packed.len() == size => Ok(packed.to_vec()),
        // LZ4 and LZ4HC
        2 | 3 => {
            let mut out = vec![0; size];
            match lz4_flex::block::decompress_into(packed, &mut out) {
                Ok(written) if written == size => Ok(out),
                _ => Err(UnityError::Format("an LZ4 block that does not unpack")),
            }
        }
        _ => Err(UnityError::Format("a compression this does not know")),
    }
}

// ---------------------------------------------------------------------------
// serialized files

/// A serialized file of a bundle: objects of Unity's classes, each read through the type tree of its class.
pub struct SerializedFile {
    data: Vec<u8>,
    big: bool,
    trees: Vec<TypeTree>,
    objects: Vec<ObjectInfo>,
}

/// An object of a serialized file, not yet read.
#[derive(Debug, Clone, Copy)]
pub struct ObjectInfo {
    pub path_id: i64,
    pub class_id: i32,
    start: usize,
    size: usize,
    tree: usize,
}

struct TypeTree {
    class_id: i32,
    nodes: Vec<TypeNode>,
}

struct TypeNode {
    level: u8,
    /// Its type, e.g. `int`, `string`, `vector` or `Texture2D`.
    kind: String,
    name: String,
    /// The reader moves on to a multiple of four after it.
    aligned: bool,
    /// The index after the last node under it.
    end: usize,
}

/// Unity's common strings, which type trees name types and fields by: an offset into this list (with the top bit
/// set) rather than into their own strings. The offsets come from the order, so it must not change.
const COMMON_STRINGS: &str = "AABB\0AnimationClip\0AnimationCurve\0AnimationState\0Array\0Base\0BitField\0bitset\0\
bool\0char\0ColorRGBA\0Component\0data\0deque\0double\0dynamic_array\0FastPropertyName\0first\0float\0Font\0GameObject\0\
Generic Mono\0GradientNEW\0GUID\0GUIStyle\0int\0list\0long long\0map\0Matrix4x4f\0MdFour\0MonoBehaviour\0MonoScript\0\
m_ByteSize\0m_Curve\0m_EditorClassIdentifier\0m_EditorHideFlags\0m_Enabled\0m_ExtensionPtr\0m_GameObject\0m_Index\0\
m_IsArray\0m_IsStatic\0m_MetaFlag\0m_Name\0m_ObjectHideFlags\0m_PrefabInternal\0m_PrefabParentObject\0m_Script\0\
m_StaticEditorFlags\0m_Type\0m_Version\0Object\0pair\0PPtr<Component>\0PPtr<GameObject>\0PPtr<Material>\0\
PPtr<MonoBehaviour>\0PPtr<MonoScript>\0PPtr<Object>\0PPtr<Prefab>\0PPtr<Sprite>\0PPtr<TextAsset>\0PPtr<Texture>\0\
PPtr<Texture2D>\0PPtr<Transform>\0Prefab\0Quaternionf\0Rectf\0RectInt\0RectOffset\0second\0set\0short\0size\0SInt16\0\
SInt32\0SInt64\0SInt8\0staticvector\0string\0TextAsset\0TextMesh\0Texture\0Texture2D\0Transform\0TypelessData\0UInt16\0\
UInt32\0UInt64\0UInt8\0unsigned int\0unsigned long long\0unsigned short\0vector\0Vector2f\0Vector3f\0Vector4f\0\
m_ScriptingClassIdentifier\0Gradient\0Type*\0int2_storage\0int3_storage\0BoundsInt\0m_CorrespondingSourceObject\0\
m_PrefabInstance\0m_PrefabAsset\0FileSize\0Hash128\0RenderingLayerMask\0";

/// The common string at `offset`, if one starts there.
fn common_string(offset: usize) -> Option<&'static str> {
    let starts = offset == 0 || COMMON_STRINGS.as_bytes().get(offset.checked_sub(1)?) == Some(&0);
    let rest = COMMON_STRINGS.get(offset..).filter(|_| starts)?;
    rest.split('\0').next().filter(|name| !name.is_empty())
}

/// The class of the objects a script defines, which carry the script's id in their type.
const MONO_BEHAVIOUR: i32 = 114;

impl SerializedFile {
    /// Reads the header and the list of objects. Needs the type trees, which bundles built for the game carry.
    pub fn parse(data: Vec<u8>) -> Result<Self> {
        let mut r = Reader::new(&data, true);
        r.u32()?;
        r.u32()?;
        let version = r.u32()?;
        r.u32()?;
        // Version 22 came with Unity 2020.1; FM27 is built with Unity 6, which writes 22.
        if version < 22 {
            return Err(UnityError::Format("a serialized file older than this reads"));
        }
        let big = r.u8()? != 0;
        r.bytes(3)?;
        r.u32()?;
        r.u64()?;
        let data_offset = usize::try_from(r.u64()?).map_err(|_| PAST_THE_END)?;
        r.u64()?;
        r.big = big;
        r.cstr()?;
        r.i32()?;
        if r.u8()? == 0 {
            return Err(UnityError::Format("a serialized file without type trees"));
        }
        let count = r.count()?;
        let mut trees = Vec::with_capacity(count);
        for _ in 0..count {
            let class_id = r.i32()?;
            r.u8()?;
            r.i16()?;
            if class_id == MONO_BEHAVIOUR {
                r.bytes(16)?;
            }
            r.bytes(16)?;
            let node_count = r.count()?;
            let strings_size = r.count()?;
            let nodes = r.bytes(node_count.checked_mul(32).ok_or(PAST_THE_END)?)?;
            let strings = r.bytes(strings_size)?;
            if version >= 21 {
                let dependencies = r.count()?;
                r.bytes(dependencies.checked_mul(4).ok_or(PAST_THE_END)?)?;
            }
            trees.push(TypeTree { class_id, nodes: type_nodes(nodes, strings, big)? });
        }
        let count = r.count()?;
        let mut objects = Vec::with_capacity(count);
        for _ in 0..count {
            r.align(4);
            let path_id = r.i64()?;
            let start = usize::try_from(r.i64()?).map_err(|_| PAST_THE_END)?;
            let size = r.u32()? as usize;
            let tree = usize::try_from(r.i32()?).map_err(|_| PAST_THE_END)?;
            let class_id = trees.get(tree).ok_or(UnityError::Format("an object of a type not listed"))?.class_id;
            let start = data_offset.checked_add(start).ok_or(PAST_THE_END)?;
            objects.push(ObjectInfo { path_id, class_id, start, size, tree });
        }
        Ok(Self { data, big, trees, objects })
    }

    pub fn objects(&self) -> &[ObjectInfo] {
        &self.objects
    }

    /// Reads an object, field by field as its type tree has them; it must take up exactly its size.
    pub fn read(&self, object: &ObjectInfo) -> Result<Value> {
        let tree = self.trees.get(object.tree).ok_or(PAST_THE_END)?;
        let end = object.start.checked_add(object.size).ok_or(PAST_THE_END)?;
        let data = self.data.get(..end).ok_or(PAST_THE_END)?;
        let mut reader = Reader::at(data, object.start, self.big);
        if tree.nodes.is_empty() {
            return Err(UnityError::Format("an empty type tree"));
        }
        let value = read_value(&tree.nodes, 0, &mut reader, 0)?;
        if reader.pos != end {
            return Err(UnityError::Format("an object that does not match its type tree"));
        }
        Ok(value)
    }
}

/// The nodes of a type tree: 32 bytes each, naming their type and field by offsets into `strings` or the common
/// strings.
fn type_nodes(raw: &[u8], strings: &[u8], big: bool) -> Result<Vec<TypeNode>> {
    let name = |offset: u32| -> Result<String> {
        if offset & 0x8000_0000 != 0 {
            let name = common_string((offset & 0x7FFF_FFFF) as usize);
            return name.map(str::to_owned).ok_or(UnityError::Format("a common string this does not know"));
        }
        let rest = strings.get(offset as usize..).ok_or(PAST_THE_END)?;
        let len = memchr::memchr(0, rest).ok_or(PAST_THE_END)?;
        Ok(String::from_utf8_lossy(&rest[..len]).into_owned())
    };
    let mut nodes = Vec::with_capacity(raw.len() / 32);
    for chunk in raw.as_chunks::<32>().0 {
        let mut r = Reader::new(chunk, big);
        r.u16()?;
        let level = r.u8()?;
        r.u8()?;
        let kind = name(r.u32()?)?;
        let field = name(r.u32()?)?;
        r.i32()?;
        r.i32()?;
        let meta = r.u32()?;
        nodes.push(TypeNode { level, kind, name: field, aligned: meta & 0x4000 != 0, end: 0 });
    }
    // Where each node's subtree ends: at the next node on its level or above.
    for i in 0..nodes.len() {
        let level = nodes[i].level;
        let end = nodes[i + 1..].iter().position(|node| node.level <= level).map_or(nodes.len(), |at| i + 1 + at);
        nodes[i].end = end;
    }
    Ok(nodes)
}

/// A value read through a type tree.
#[derive(Debug, Clone, PartialEq)]
pub enum Value {
    Bool(bool),
    Int(i64),
    UInt(u64),
    Float(f64),
    Str(String),
    Bytes(Vec<u8>),
    Array(Vec<Value>),
    /// The fields of a class, in order.
    Object(Vec<(String, Value)>),
}

impl Value {
    /// A field of a class.
    pub fn get(&self, name: &str) -> Option<&Value> {
        match self {
            Value::Object(fields) => fields.iter().find(|(field, _)| field == name).map(|(_, value)| value),
            _ => None,
        }
    }

    pub fn int(&self) -> Option<i64> {
        match *self {
            Value::Int(value) => Some(value),
            Value::UInt(value) => i64::try_from(value).ok(),
            Value::Bool(value) => Some(i64::from(value)),
            _ => None,
        }
    }

    pub fn float(&self) -> Option<f64> {
        match *self {
            Value::Float(value) => Some(value),
            _ => self.int().map(|value| value as f64),
        }
    }

    pub fn str(&self) -> Option<&str> {
        match self {
            Value::Str(text) => Some(text),
            _ => None,
        }
    }

    pub fn array(&self) -> Option<&[Value]> {
        match self {
            Value::Array(items) => Some(items),
            _ => None,
        }
    }

    pub fn bytes(&self) -> Option<&[u8]> {
        match self {
            Value::Bytes(bytes) => Some(bytes),
            _ => None,
        }
    }

    /// The object a `PPtr` field points to in the same file (its path id); none for a null pointer or one into
    /// another file.
    pub fn local_object(&self) -> Option<i64> {
        let path_id = self.get("m_PathID")?.int()?;
        (self.get("m_FileID")?.int()? == 0 && path_id != 0).then_some(path_id)
    }
}

/// Type trees nest a few levels deep; this keeps a broken one from recursing without end.
const MAX_DEPTH: usize = 64;

fn read_value(nodes: &[TypeNode], i: usize, r: &mut Reader<'_>, depth: usize) -> Result<Value> {
    let node = nodes.get(i).ok_or(PAST_THE_END)?;
    if depth > MAX_DEPTH {
        return Err(UnityError::Format("a type tree nested too deep"));
    }
    let mut aligned = node.aligned;
    let first_child = (i + 1 < node.end).then_some(i + 1);
    let value = match node.kind.as_str() {
        "SInt8" => Value::Int(i64::from(r.u8()? as i8)),
        "UInt8" | "char" => Value::UInt(u64::from(r.u8()?)),
        "bool" => Value::Bool(r.u8()? != 0),
        "SInt16" | "short" => Value::Int(i64::from(r.i16()?)),
        "UInt16" | "unsigned short" => Value::UInt(u64::from(r.u16()?)),
        "SInt32" | "int" => Value::Int(i64::from(r.i32()?)),
        "UInt32" | "unsigned int" | "Type*" => Value::UInt(u64::from(r.u32()?)),
        "SInt64" | "long long" => Value::Int(r.i64()?),
        "UInt64" | "unsigned long long" | "FileSize" => Value::UInt(r.u64()?),
        "float" => Value::Float(f64::from(r.f32()?)),
        "double" => Value::Float(r.f64()?),
        "string" => {
            let len = r.count()?;
            let text = String::from_utf8_lossy(r.bytes(len)?).into_owned();
            aligned |= first_child.is_some_and(|child| nodes[child].aligned);
            Value::Str(text)
        }
        "TypelessData" => {
            let len = r.count()?;
            Value::Bytes(r.bytes(len)?.to_vec())
        }
        _ => match first_child {
            // A vector, map or set: an "Array" of a size and a "data" element, which repeats.
            Some(array) if nodes[array].kind == "Array" => {
                aligned |= nodes[array].aligned;
                let size = array + 1;
                let element = nodes.get(size).map(|node| node.end).filter(|&element| element < nodes[array].end);
                let element = element.ok_or(UnityError::Format("an array without its element"))?;
                let count = r.count()?;
                let leaf = nodes[element].end == element + 1;
                let byte = matches!(nodes[element].kind.as_str(), "UInt8" | "SInt8" | "char");
                if leaf && byte && !nodes[element].aligned {
                    Value::Bytes(r.bytes(count)?.to_vec())
                } else {
                    let mut items = Vec::with_capacity(count);
                    for _ in 0..count {
                        items.push(read_value(nodes, element, r, depth + 1)?);
                    }
                    Value::Array(items)
                }
            }
            _ => {
                let mut fields = Vec::new();
                let mut child = i + 1;
                while child < node.end {
                    fields.push((nodes[child].name.clone(), read_value(nodes, child, r, depth + 1)?));
                    child = nodes[child].end;
                }
                Value::Object(fields)
            }
        },
    };
    if aligned {
        r.align(4);
    }
    Ok(value)
}

// ---------------------------------------------------------------------------
// textures

/// How a texture's pixels are stored.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TextureFormat {
    Rgba32,
    /// DXT1: 8 bytes for 4×4 pixels.
    Bc1,
    /// DXT5: 16 bytes for 4×4 pixels.
    Bc3,
    /// 16 bytes for 4×4 pixels.
    Bc7,
}

impl TextureFormat {
    /// Unity's number for the format, as `m_TextureFormat` holds it.
    fn from_unity(format: i64) -> Option<Self> {
        Some(match format {
            4 => TextureFormat::Rgba32,
            10 => TextureFormat::Bc1,
            12 => TextureFormat::Bc3,
            25 => TextureFormat::Bc7,
            _ => return None,
        })
    }

    /// The side of a block and its size in bytes.
    fn block(self) -> (u32, usize) {
        match self {
            TextureFormat::Rgba32 => (1, 4),
            TextureFormat::Bc1 => (4, 8),
            TextureFormat::Bc3 | TextureFormat::Bc7 => (4, 16),
        }
    }
}

/// A texture of a bundle, and where its pixels are.
#[derive(Debug, Clone)]
pub struct Texture {
    pub width: u32,
    pub height: u32,
    pub format: TextureFormat,
    /// How many mipmap levels there are: each one is half the size of the one before.
    pub mips: u32,
    pixels: Pixels,
}

#[derive(Debug, Clone)]
enum Pixels {
    /// In the object itself.
    Inline(Vec<u8>),
    /// In another file of the bundle, usually the `.resS` that goes with the serialized file.
    Stream { file: String, offset: u64, size: u64 },
}

/// A part of a picture in pixels, counted from the first row stored, which is the bottom one.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PixelRect {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

/// Pixels as RGBA, row by row from the top.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Image {
    pub width: u32,
    pub height: u32,
    pub rgba: Vec<u8>,
}

impl Texture {
    /// The texture a `Texture2D` object describes; none in a format this cannot decode.
    pub fn from_value(value: &Value) -> Option<Self> {
        let width = u32::try_from(value.get("m_Width")?.int()?).ok().filter(|&width| width > 0)?;
        let height = u32::try_from(value.get("m_Height")?.int()?).ok().filter(|&height| height > 0)?;
        let format = TextureFormat::from_unity(value.get("m_TextureFormat")?.int()?)?;
        let mips = u32::try_from(value.get("m_MipCount")?.int()?).ok()?.max(1);
        let stream = value.get("m_StreamData");
        let stream_size = stream.and_then(|stream| stream.get("size")?.int()).unwrap_or(0);
        let pixels = if stream_size > 0 {
            let stream = stream?;
            let path = stream.get("path")?.str()?;
            Pixels::Stream {
                file: path.rsplit('/').next()?.to_owned(),
                offset: u64::try_from(stream.get("offset")?.int()?).ok()?,
                size: u64::try_from(stream_size).ok()?,
            }
        } else {
            Pixels::Inline(value.get("image data")?.bytes()?.to_vec())
        };
        Some(Self { width, height, format, mips, pixels })
    }

    /// The width and height of mipmap `level`.
    pub fn level_size(&self, level: u32) -> (u32, u32) {
        ((self.width >> level).max(1), (self.height >> level).max(1))
    }

    /// Where mipmap `level` starts in the texture's data, and how many bytes a row of its blocks takes.
    fn level_layout(&self, level: u32) -> (u64, usize) {
        let (side, bytes) = self.format.block();
        let row = |level: u32| {
            let (width, _) = self.level_size(level);
            width.div_ceil(side) as usize * bytes
        };
        let rows = |level: u32| u64::from(self.level_size(level).1.div_ceil(side));
        let start = (0..level).map(|before| row(before) as u64 * rows(before)).sum();
        (start, row(level))
    }

    /// Decodes `rect` of mipmap `level` (in that level's pixels), reading only the rows of blocks it covers.
    pub fn decode(&self, bundle: &Bundle, level: u32, rect: PixelRect) -> Result<Image> {
        let (level_width, level_height) = self.level_size(level);
        if level >= self.mips
            || rect.width == 0
            || rect.height == 0
            || rect.x.checked_add(rect.width).is_none_or(|right| right > level_width)
            || rect.y.checked_add(rect.height).is_none_or(|top| top > level_height)
        {
            return Err(UnityError::Format("a part of a texture outside it"));
        }
        let (side, block_bytes) = self.format.block();
        let (level_start, row_bytes) = self.level_layout(level);
        let (first_row, last_row) = (rect.y / side, (rect.y + rect.height - 1) / side);
        let from = level_start + u64::from(first_row) * row_bytes as u64;
        let len = (last_row - first_row + 1) as usize * row_bytes;
        let data = match &self.pixels {
            Pixels::Inline(bytes) => {
                let from = usize::try_from(from).map_err(|_| PAST_THE_END)?;
                bytes.get(from..from.checked_add(len).ok_or(PAST_THE_END)?).ok_or(PAST_THE_END)?.to_vec()
            }
            Pixels::Stream { file, offset, size } => {
                if from + len as u64 > *size {
                    return Err(PAST_THE_END);
                }
                let file = bundle.file(file).ok_or(UnityError::Format("a texture in a file the bundle lacks"))?;
                bundle.read(file.offset + offset + from, len)?
            }
        };

        let mut image = Image { width: rect.width, height: rect.height, rgba: vec![0; rect.area() * 4] };
        let mut block = [0u8; 64];
        for block_row in first_row..=last_row {
            for block_column in rect.x / side..=(rect.x + rect.width - 1) / side {
                let at = (block_row - first_row) as usize * row_bytes + block_column as usize * block_bytes;
                let source = data.get(at..at + block_bytes).ok_or(PAST_THE_END)?;
                let pitch = side as usize * 4;
                match self.format {
                    TextureFormat::Rgba32 => block[..4].copy_from_slice(source),
                    TextureFormat::Bc1 => bcdec_rs::bc1(source, &mut block, pitch),
                    TextureFormat::Bc3 => bcdec_rs::bc3(source, &mut block, pitch),
                    TextureFormat::Bc7 => bcdec_rs::bc7(source, &mut block, pitch),
                }
                for dy in 0..side {
                    let y = block_row * side + dy;
                    if y < rect.y || y >= rect.y + rect.height {
                        continue;
                    }
                    for dx in 0..side {
                        let x = block_column * side + dx;
                        if x < rect.x || x >= rect.x + rect.width {
                            continue;
                        }
                        // The data's first row is the picture's bottom one.
                        let row = (rect.height - 1 - (y - rect.y)) as usize;
                        let to = (row * rect.width as usize + (x - rect.x) as usize) * 4;
                        let from = (dy as usize * side as usize + dx as usize) * 4;
                        image.rgba[to..to + 4].copy_from_slice(&block[from..from + 4]);
                    }
                }
            }
        }
        Ok(image)
    }
}

impl PixelRect {
    fn area(&self) -> usize {
        self.width as usize * self.height as usize
    }
}

impl Image {
    /// Half the width and height, each pixel the mean of four, weighed by their alpha so that the transparent ones
    /// around a logo do not darken its edge.
    pub fn halved(&self) -> Image {
        let (width, height) = ((self.width / 2).max(1), (self.height / 2).max(1));
        let mut rgba = vec![0; width as usize * height as usize * 4];
        for y in 0..height {
            for x in 0..width {
                let mut sums = [0u32; 4];
                for (dx, dy) in [(0, 0), (1, 0), (0, 1), (1, 1)] {
                    let (sx, sy) = ((x * 2 + dx).min(self.width - 1), (y * 2 + dy).min(self.height - 1));
                    let at = (sy as usize * self.width as usize + sx as usize) * 4;
                    let alpha = u32::from(self.rgba[at + 3]);
                    for (sum, &value) in sums.iter_mut().zip(&self.rgba[at..at + 3]) {
                        *sum += u32::from(value) * alpha;
                    }
                    sums[3] += alpha;
                }
                let at = (y as usize * width as usize + x as usize) * 4;
                for (out, sum) in rgba[at..at + 3].iter_mut().zip(sums) {
                    *out = sum.checked_div(sums[3]).unwrap_or(0) as u8;
                }
                rgba[at + 3] = (sums[3] / 4) as u8;
            }
        }
        Image { width, height, rgba }
    }

    /// The image as a PNG file.
    pub fn png(&self) -> Option<Vec<u8>> {
        let mut out = Vec::new();
        let mut encoder = png::Encoder::new(&mut out, self.width, self.height);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        encoder.set_compression(png::Compression::Fast);
        let mut writer = encoder.write_header().ok()?;
        writer.write_image_data(&self.rgba).ok()?;
        writer.finish().ok()?;
        Some(out)
    }
}

/// The objects of a bundle's serialized file by path id, read through their type trees, for the classes in
/// `classes`; an object that cannot be read is left out.
pub fn read_objects(file: &SerializedFile, classes: &[i32]) -> HashMap<i64, (i32, Value)> {
    file.objects()
        .iter()
        .filter(|object| classes.contains(&object.class_id))
        .filter_map(|object| Some((object.path_id, (object.class_id, file.read(object).ok()?))))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_common_strings_by_offset() {
        assert_eq!(common_string(0), Some("AABB"));
        assert_eq!(common_string(5), Some("AnimationClip"));
        // Offsets Unity's own type trees use.
        assert_eq!(common_string(49), Some("Array"));
        assert_eq!(common_string(222), Some("int"));
        assert_eq!(common_string(427), Some("m_Name"));
        assert_eq!(common_string(795), Some("size"));
        assert_eq!(common_string(840), Some("string"));
        assert_eq!(common_string(981), Some("vector"));
        assert_eq!(common_string(1161), Some("Hash128"));
        assert_eq!(common_string(1), None, "not the start of a string");
        assert_eq!(common_string(100_000), None);
    }

    /// A type tree node of 32 bytes, little-endian, naming common strings.
    fn node(level: u8, kind: &str, name: &str, aligned: bool) -> Vec<u8> {
        let offset = |text: &str| {
            let mut at = 0;
            for word in COMMON_STRINGS.split('\0') {
                if word == text {
                    return at as u32 | 0x8000_0000;
                }
                at += word.len() + 1;
            }
            panic!("{text} is not a common string");
        };
        let mut bytes = Vec::new();
        bytes.extend_from_slice(&1u16.to_le_bytes());
        bytes.push(level);
        bytes.push(0);
        bytes.extend_from_slice(&offset(kind).to_le_bytes());
        bytes.extend_from_slice(&offset(name).to_le_bytes());
        bytes.extend_from_slice(&(-1i32).to_le_bytes());
        bytes.extend_from_slice(&0i32.to_le_bytes());
        bytes.extend_from_slice(&(if aligned { 0x4000u32 } else { 0 }).to_le_bytes());
        bytes.extend_from_slice(&0u64.to_le_bytes());
        bytes
    }

    #[test]
    fn reads_values_through_a_type_tree() {
        // class { string m_Name; vector<int> data (named "data"); UInt8 first; bool second (aligned) }
        let raw: Vec<u8> = [
            node(0, "Object", "Base", false),
            node(1, "string", "m_Name", false),
            node(2, "Array", "Array", true),
            node(3, "int", "size", false),
            node(3, "char", "data", false),
            node(1, "vector", "data", false),
            node(2, "Array", "Array", false),
            node(3, "int", "size", false),
            node(3, "int", "data", false),
            node(1, "UInt8", "first", false),
            node(1, "bool", "second", true),
        ]
        .concat();
        let nodes = type_nodes(&raw, b"", false).expect("nodes");
        assert_eq!(nodes[0].end, nodes.len());
        assert_eq!(nodes[1].end, 5);

        let mut data = Vec::new();
        data.extend_from_slice(&3i32.to_le_bytes());
        data.extend_from_slice(b"abc\0"); // three letters, aligned to four
        data.extend_from_slice(&2i32.to_le_bytes());
        data.extend_from_slice(&7i32.to_le_bytes());
        data.extend_from_slice(&(-8i32).to_le_bytes());
        data.extend_from_slice(&[5, 1, 0, 0]);
        let mut reader = Reader::new(&data, false);
        let value = read_value(&nodes, 0, &mut reader, 0).expect("value");
        assert_eq!(reader.pos, data.len());
        assert_eq!(value.get("m_Name").and_then(Value::str), Some("abc"));
        assert_eq!(value.get("data"), Some(&Value::Array(vec![Value::Int(7), Value::Int(-8)])));
        assert_eq!(value.get("first").and_then(Value::int), Some(5));
        assert_eq!(value.get("second"), Some(&Value::Bool(true)));

        // A count past the end is an error, not a panic.
        let mut short = data.clone();
        short[8..12].copy_from_slice(&1000i32.to_le_bytes());
        assert!(read_value(&nodes, 0, &mut Reader::new(&short, false), 0).is_err());
    }

    #[test]
    fn lays_out_mipmaps() {
        let texture = Texture {
            width: 512,
            height: 512,
            format: TextureFormat::Bc7,
            mips: 10,
            pixels: Pixels::Inline(Vec::new()),
        };
        assert_eq!(texture.level_layout(0), (0, 128 * 16));
        assert_eq!(texture.level_layout(1), (128 * 128 * 16, 64 * 16));
        assert_eq!(texture.level_layout(2), (128 * 128 * 16 + 64 * 64 * 16, 32 * 16));
        // The whole chain of a 512×512 BC7 texture, as m_CompleteImageSize gives it.
        let (end, _) = texture.level_layout(10);
        assert_eq!(end, 349_552);
        assert_eq!(texture.level_size(9), (1, 1));
    }

    #[test]
    fn decodes_a_part_bottom_row_last() {
        // A 2×3 RGBA texture whose pixels count up: the first row stored is the bottom one.
        let pixels: Vec<u8> = (0..6u8).flat_map(|n| [n, n, n, 255]).collect();
        let texture =
            Texture { width: 2, height: 3, format: TextureFormat::Rgba32, mips: 1, pixels: Pixels::Inline(pixels) };
        let bundle = Bundle { path: PathBuf::new(), blocks: Vec::new(), files: Vec::new() };
        let image = texture.decode(&bundle, 0, PixelRect { x: 1, y: 0, width: 1, height: 2 }).expect("image");
        assert_eq!((image.width, image.height), (1, 2));
        assert_eq!(image.rgba, vec![3, 3, 3, 255, 1, 1, 1, 255]);
        assert!(texture.decode(&bundle, 0, PixelRect { x: 1, y: 2, width: 1, height: 2 }).is_err());
    }

    #[test]
    fn halves_by_alpha() {
        // A white pixel beside three transparent black ones stays white, a quarter as opaque.
        let mut rgba = vec![0; 16];
        rgba[..4].copy_from_slice(&[255, 255, 255, 255]);
        let half = Image { width: 2, height: 2, rgba }.halved();
        assert_eq!(half.rgba, vec![255, 255, 255, 63]);
        assert!(half.png().is_some_and(|png| png.starts_with(b"\x89PNG")));
    }
}
