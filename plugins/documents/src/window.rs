/// The pages, sections or rows that one read selects.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct WindowRequest {
    /// The first unit, counted from 1.
    pub offset: usize,
    /// The number of units that the read asks for. `None` asks for all units from `offset`.
    pub limit: Option<usize>,
}

/// A bounded window of the units of one document as text.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub(crate) struct Window {
    pub text: String,
    /// The first unit of the window, counted from 1.
    pub offset: usize,
    /// The first unit after the window, when the document has more units.
    pub next_offset: Option<usize>,
    pub total: usize,
    /// `true` when a limit returned less than the request selects.
    pub truncated: bool,
}

impl WindowRequest {
    /// Returns the zero-based index of the first unit.
    pub(crate) fn start(&self) -> usize {
        self.offset.saturating_sub(1)
    }

    /// Returns the number of units to render, within `max_units`.
    pub(crate) fn take(&self, max_units: usize) -> usize {
        self.limit.unwrap_or(usize::MAX).min(max_units)
    }

    /// Joins `head` and the rendered `units` from `offset` in at most `max_chars` characters.
    ///
    /// The text keeps whole units. Only a first unit or a head that is longer than `max_chars` is
    /// cut inside the unit.
    pub(crate) fn fit(
        &self,
        head: Option<&str>,
        units: &[String],
        separator: &str,
        total: usize,
        max_chars: usize,
    ) -> Window {
        let mut text = BoundedText::new(max_chars);
        let mut count = 0_usize;
        let head_fits = head.is_none_or(|head| text.push("", head) == Fit::Whole);
        if head_fits {
            for unit in units {
                let separator = if text.text.is_empty() { "" } else { separator };
                let fit = text.push(separator, unit);
                if fit != Fit::Nothing {
                    count += 1;
                }
                if fit != Fit::Whole {
                    break;
                }
            }
        }

        let end = self.start() + count;
        let wanted = self
            .start()
            .saturating_add(self.limit.unwrap_or(total))
            .min(total);
        Window {
            text: text.text,
            offset: self.offset,
            next_offset: (count > 0 && end < total).then_some(end + 1),
            total,
            truncated: text.cut || end < wanted,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Fit {
    Whole,
    Part,
    Nothing,
}

struct BoundedText {
    text: String,
    chars: usize,
    max_chars: usize,
    cut: bool,
}

impl BoundedText {
    fn new(max_chars: usize) -> Self {
        Self {
            text: String::new(),
            chars: 0,
            max_chars,
            cut: false,
        }
    }

    /// Appends `separator` and `block` when both fit. An empty text takes the part of `block`
    /// that fits.
    fn push(&mut self, separator: &str, block: &str) -> Fit {
        let needed = separator.chars().count() + block.chars().count();
        if self.chars + needed <= self.max_chars {
            self.text.push_str(separator);
            self.text.push_str(block);
            self.chars += needed;
            return Fit::Whole;
        }

        self.cut = true;
        if !self.text.is_empty() {
            return Fit::Nothing;
        }
        let end = block
            .char_indices()
            .nth(self.max_chars)
            .map_or(block.len(), |(index, _)| index);
        self.text.push_str(&block[..end]);
        self.chars = self.max_chars;
        Fit::Part
    }
}
