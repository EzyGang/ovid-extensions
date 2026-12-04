use std::borrow::Cow;

use chardetng::{EncodingDetector, Iso2022JpDetection, Utf8Detection};
use encoding_rs::{CoderResult, Encoding};

use crate::documents::{CancelToken, DocumentError};

/// Decodes a text with the encoding of its byte order mark, as UTF-8, or with the detected
/// encoding, in this order. Returns the text and the name of the encoding.
///
/// Malformed input becomes `U+FFFD`.
pub(crate) fn decode_text<'a>(
    bytes: &'a [u8],
    cancel: &CancelToken,
) -> Result<(Cow<'a, str>, &'static str), DocumentError> {
    if let Some((encoding, bom_length)) = Encoding::for_bom(bytes) {
        let text = decode(encoding, &bytes[bom_length..], cancel)?;
        return Ok((Cow::Owned(text), encoding.name()));
    }
    if let Ok(text) = std::str::from_utf8(bytes) {
        return Ok((Cow::Borrowed(text), encoding_rs::UTF_8.name()));
    }

    let mut detector = EncodingDetector::new(Iso2022JpDetection::Deny);
    for chunk in bytes.chunks(DECODE_CHUNK) {
        cancel.checkpoint()?;
        detector.feed(chunk, false);
    }
    detector.feed(&[], true);
    let encoding = detector.guess(None, Utf8Detection::Allow);

    Ok((
        Cow::Owned(decode(encoding, bytes, cancel)?),
        encoding.name(),
    ))
}

/// Decodes `bytes` in chunks and checks `cancel` before each chunk.
fn decode(
    encoding: &'static Encoding,
    bytes: &[u8],
    cancel: &CancelToken,
) -> Result<String, DocumentError> {
    let mut decoder = encoding.new_decoder_without_bom_handling();
    let mut text = String::new();
    let mut offset = 0_usize;
    loop {
        cancel.checkpoint()?;
        let end = offset.saturating_add(DECODE_CHUNK).min(bytes.len());
        let last = end == bytes.len();
        let chunk = &bytes[offset..end];
        text.reserve(chunk.len().saturating_mul(3).saturating_add(16));
        let (result, read, _) = decoder.decode_to_string(chunk, &mut text, last);
        offset += read;
        if last && result == CoderResult::InputEmpty {
            return Ok(text);
        }
    }
}

const DECODE_CHUNK: usize = 64 * 1024;
