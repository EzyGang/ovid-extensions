use std::io::Cursor;

use zip::CompressionMethod::{Deflated, Stored};
use zip::ZipArchive;

use crate::DocumentError;

/// Opens a ZIP container and checks it before a parser reads it.
///
/// The declared uncompressed size of all entries must be within `max_size`, and every entry must
/// be stored or deflated.
pub(crate) fn open_archive(
    bytes: &[u8],
    max_size: u64,
) -> Result<ZipArchive<Cursor<&[u8]>>, DocumentError> {
    let mut archive = ZipArchive::new(Cursor::new(bytes))
        .map_err(|_| DocumentError::Damaged("The file is not a valid ZIP container".to_owned()))?;
    let mut declared = 0_u64;
    for index in 0..archive.len() {
        let entry = archive.by_index_raw(index).map_err(|_| {
            DocumentError::Damaged("The ZIP container has a corrupt entry".to_owned())
        })?;
        let method = entry.compression();
        if !matches!(method, Stored | Deflated) {
            return Err(DocumentError::Unsupported(format!(
                "The ZIP entry {} uses the unsupported compression method {method}",
                entry.name().unwrap_or_default()
            )));
        }
        declared = declared.saturating_add(entry.size());
    }
    if declared > max_size {
        return Err(DocumentError::TooLarge(format!(
            "The ZIP container expands beyond the decompressed size limit of {max_size} bytes"
        )));
    }

    Ok(archive)
}
