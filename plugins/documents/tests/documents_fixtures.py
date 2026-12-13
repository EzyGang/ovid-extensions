import io
import struct
import zipfile


WORD_NAMESPACE = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
SHEET_NAMESPACE = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
RELATIONSHIPS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PACKAGE_RELATIONSHIPS = 'http://schemas.openxmlformats.org/package/2006/relationships'
CONTENT_TYPES = (
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/></Types>'
)
ODS_MIME_TYPE = 'application/vnd.oasis.opendocument.spreadsheet'
ODS_NAMESPACES = (
    'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
)
ODS_MANIFEST = (
    '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
    f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{ODS_MIME_TYPE}"/></manifest:manifest>'
)
END_OF_CHAIN = 0xFFFFFFFE
FREE_SECTOR = 0xFFFFFFFF
DOC_TEXT_AT = 1024


def build_pdf(pages: list[str], *, encrypted: bool = False) -> bytes:
    """Build a PDF with one Helvetica text line on each page.

    An encrypted PDF has a standard security handler that needs a user password.
    """
    kids = ' '.join(f'{4 + index * 2} 0 R' for index in range(len(pages)))
    objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        f'<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    for index, text in enumerate(pages):
        stream = f'BT /F1 12 Tf 72 720 Td ({text}) Tj ET'
        objects.append(
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            f'/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + index * 2} 0 R >>'
        )
        objects.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
    trailer = ''
    if encrypted:
        objects.append('<< /Filter /Standard /V 1 /R 2 /O <00> /U <00> /P -4 >>')
        trailer = f'/Encrypt {len(objects)} 0 R /ID [<00> <00>] '

    output = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f'{number} 0 obj\n{body}\nendobj\n'.encode()
    xref = len(output)
    output += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
    output += ''.join(f'{offset:010} 00000 n \n' for offset in offsets).encode()
    output += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R {trailer}>>\nstartxref\n{xref}\n%%EOF\n'.encode()
    return bytes(output)


def build_archive(entries: dict[str, str | bytes]) -> bytes:
    """Build a ZIP container. The `mimetype` entry is stored, and the other entries are deflated."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as container:
        for name, contents in entries.items():
            method = zipfile.ZIP_STORED if name == 'mimetype' else zipfile.ZIP_DEFLATED
            container.writestr(name, contents, compress_type=method)
    return buffer.getvalue()


def build_paragraph(text: str, style: str | None = None) -> str:
    properties = '' if style is None else f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
    return f'<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>'


def build_table(rows: list[list[str]]) -> str:
    cells = ''.join(
        '<w:tr>' + ''.join(f'<w:tc>{build_paragraph(value)}</w:tc>' for value in row) + '</w:tr>' for row in rows
    )
    return f'<w:tbl>{cells}</w:tbl>'


def build_list_item(text: str, *, numbered: bool = False) -> str:
    """Build a paragraph of the bulleted list 1, or of the numbered list 2."""
    return (
        f'<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="{2 if numbered else 1}"/></w:numPr></w:pPr>'
        f'<w:r><w:t>{text}</w:t></w:r></w:p>'
    )


def build_docx(body: str) -> bytes:
    """Build a DOCX document with the heading styles `Heading1` and `Heading2` and two lists."""
    document = f'<w:document xmlns:w="{WORD_NAMESPACE}"><w:body>{body}</w:body></w:document>'
    styles = ''.join(
        f'<w:style w:type="paragraph" w:styleId="Heading{level}"><w:name w:val="heading {level}"/>'
        f'<w:pPr><w:outlineLvl w:val="{level - 1}"/></w:pPr></w:style>'
        for level in (1, 2)
    )
    levels = ''.join(
        f'<w:abstractNum w:abstractNumId="{index}"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        f'<w:numFmt w:val="{kind}"/><w:lvlText w:val="{text}"/></w:lvl></w:abstractNum>'
        for index, (kind, text) in enumerate((('bullet', '*'), ('decimal', '%1.')))
    )
    lists = ''.join(f'<w:num w:numId="{index + 1}"><w:abstractNumId w:val="{index}"/></w:num>' for index in (0, 1))
    return build_archive(
        {
            '[Content_Types].xml': CONTENT_TYPES,
            'word/document.xml': document,
            'word/styles.xml': f'<w:styles xmlns:w="{WORD_NAMESPACE}">{styles}</w:styles>',
            'word/numbering.xml': f'<w:numbering xmlns:w="{WORD_NAMESPACE}">{levels}{lists}</w:numbering>',
        }
    )


def build_doc(paragraphs: list[tuple[int, str]], *, encrypted: bool = False) -> bytes:
    """Build a Word 97 DOC document with compressed text in one piece.

    Each paragraph has a style: 0 is "Normal" and 1 is "heading 1".
    """
    text = b''.join(paragraph.encode('latin-1') + b'\r' for _, paragraph in paragraphs)
    starts = [0]
    for _, paragraph in paragraphs:
        starts.append(starts[-1] + len(paragraph) + 1)
    fkp_at = -(-(DOC_TEXT_AT + len(text)) // 512) * 512

    # One page of paragraph properties: the paragraph bounds, then each paragraph's style.
    page = bytearray(512)
    count = len(paragraphs)
    struct.pack_into(f'<{count + 1}I', page, 0, *(DOC_TEXT_AT + start for start in starts))
    for index, (style, _) in enumerate(paragraphs):
        at = 504 - index * 4
        struct.pack_into('<BBH', page, at, 0, 1, style)
        page[4 * (count + 1) + index * 13] = at // 2
    page[511] = count

    # The table stream: one piece of compressed text, the paragraph property index, the styles.
    clx = struct.pack('<BIIIHIH', 0x02, 16, 0, len(text), 0, (DOC_TEXT_AT * 2) | 0x40000000, 0)
    papx = struct.pack('<III', DOC_TEXT_AT, DOC_TEXT_AT + len(text), fkp_at // 512)
    styles = struct.pack('<HHH', 18, 2, 10) + bytes(14)
    for identifier, name in ((0, 'Normal'), (1, 'heading 1')):
        style = struct.pack('<H', identifier) + bytes(8) + struct.pack('<H', len(name))
        style += name.encode('utf-16-le') + bytes(2)
        styles += struct.pack('<H', len(style)) + style
    table = clx + papx + styles

    # The File Information Block: identifier, version, flags, text length and table positions.
    word = bytearray(fkp_at + 512)
    struct.pack_into('<HHxxxxxxH', word, 0, 0xA5EC, 0x00C1, 0x0200 | (0x0100 if encrypted else 0))
    struct.pack_into('<H', word, 32, 14)
    struct.pack_into('<H', word, 62, 22)
    struct.pack_into('<I', word, 76, len(text))
    struct.pack_into('<H', word, 152, 93)
    for index, at, length in ((1, len(clx) + len(papx), len(styles)), (13, len(clx), len(papx)), (33, 0, len(clx))):
        struct.pack_into('<II', word, 154 + index * 8, at, length)
    word[DOC_TEXT_AT : DOC_TEXT_AT + len(text)] = text
    word[fkp_at:] = page
    return _build_compound_file({'WordDocument': bytes(word), '1Table': table})


def build_xlsx(sheet: str, rows: list[list[str]]) -> bytes:
    cells = ''.join(
        f'<row r="{row_number}">'
        + ''.join(
            f'<c r="{chr(65 + column)}{row_number}" t="inlineStr"><is><t>{value}</t></is></c>'
            for column, value in enumerate(row)
        )
        + '</row>'
        for row_number, row in enumerate(rows, start=1)
    )
    return build_archive(
        {
            '[Content_Types].xml': CONTENT_TYPES,
            '_rels/.rels': (
                f'<Relationships xmlns="{PACKAGE_RELATIONSHIPS}"><Relationship Id="rId1" '
                f'Type="{RELATIONSHIPS}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
            ),
            'xl/workbook.xml': (
                f'<workbook xmlns="{SHEET_NAMESPACE}" xmlns:r="{RELATIONSHIPS}"><sheets>'
                f'<sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ),
            'xl/_rels/workbook.xml.rels': (
                f'<Relationships xmlns="{PACKAGE_RELATIONSHIPS}"><Relationship Id="rId1" '
                f'Type="{RELATIONSHIPS}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
            ),
            'xl/worksheets/sheet1.xml': (
                f'<worksheet xmlns="{SHEET_NAMESPACE}"><sheetData>{cells}</sheetData></worksheet>'
            ),
        }
    )


def build_ods(sheet: str, rows: list[list[str]]) -> bytes:
    cells = ''.join(
        '<table:table-row>'
        + ''.join(
            f'<table:table-cell office:value-type="string"><text:p>{value}</text:p></table:table-cell>' for value in row
        )
        + '</table:table-row>'
        for row in rows
    )
    content = (
        f'<office:document-content {ODS_NAMESPACES}><office:body><office:spreadsheet>'
        f'<table:table table:name="{sheet}">{cells}</table:table></office:spreadsheet></office:body>'
        '</office:document-content>'
    )
    return build_archive({'mimetype': ODS_MIME_TYPE, 'META-INF/manifest.xml': ODS_MANIFEST, 'content.xml': content})


def build_xls(sheet: str, rows: list[list[str]]) -> bytes:
    """Build a BIFF8 XLS workbook with one sheet of label cells in a version 3 compound file."""

    def record(kind: int, data: bytes) -> bytes:
        return struct.pack('<HH', kind, len(data)) + data

    def build_bof(kind: int) -> bytes:
        return record(0x0809, struct.pack('<HH', 0x0600, kind) + bytes(12))

    name = struct.pack('<BB', len(sheet), 0) + sheet.encode('latin-1')
    globals_length = len(build_bof(0x0005)) + 4 + 6 + len(name) + 4
    stream = build_bof(0x0005) + record(0x0085, struct.pack('<IBB', globals_length, 0, 0) + name) + record(0x000A, b'')
    stream += build_bof(0x0010)
    for row_number, row in enumerate(rows):
        for column, value in enumerate(row):
            text = value.encode('latin-1')
            stream += record(0x0204, struct.pack('<HHHHB', row_number, column, 0, len(text), 0) + text)
    stream += record(0x000A, b'')
    return _build_compound_file({'Workbook': stream})


def _build_compound_file(streams: dict[str, bytes]) -> bytes:
    """Build a version 3 compound file with at most three streams at its root.

    Each stream fills whole 512-byte sectors and has at least 4096 bytes, so no stream is in the mini stream.
    """
    names = sorted(streams, key=lambda name: (len(name), name.upper()))
    padded = [streams[name].ljust(max(4096, -(-len(streams[name]) // 512) * 512), b'\0') for name in names]
    header = (
        b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
        + bytes(16)
        + struct.pack('<HHHHH', 0x3E, 3, 0xFFFE, 9, 6)
        + bytes(6)
        + struct.pack('<10I', 0, 1, 1, 0, 4096, END_OF_CHAIN, 0, END_OF_CHAIN, 0, 0)
        + struct.pack('<108I', *[FREE_SECTOR] * 108)
    )
    fat = [0xFFFFFFFD, END_OF_CHAIN]
    directory = _build_directory_entry('Root Entry', kind=5, right=FREE_SECTOR, child=1, start=END_OF_CHAIN, size=0)
    for index, (name, data) in enumerate(zip(names, padded, strict=True)):
        start = len(fat)
        fat += [*range(start + 1, start + len(data) // 512), END_OF_CHAIN]
        right = index + 2 if index + 1 < len(names) else FREE_SECTOR
        directory += _build_directory_entry(name, kind=2, right=right, child=FREE_SECTOR, start=start, size=len(data))
    empty = bytes(66) + struct.pack('<BBIII', 0, 1, FREE_SECTOR, FREE_SECTOR, FREE_SECTOR) + bytes(48)
    directory += empty * (3 - len(names))
    fat += [FREE_SECTOR] * (128 - len(fat))
    return header + struct.pack('<128I', *fat) + directory + b''.join(padded)


def _build_directory_entry(name: str, *, kind: int, right: int, child: int, start: int, size: int) -> bytes:
    encoded = name.encode('utf-16-le')
    return (
        encoded.ljust(64, b'\0')
        + struct.pack('<HBB', len(encoded) + 2, kind, 1)
        + struct.pack('<III', FREE_SECTOR, right, child)
        + bytes(36)
        + struct.pack('<III', start, size, 0)
    )
