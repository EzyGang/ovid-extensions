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


def pdf(pages: list[str], *, encrypted: bool = False) -> bytes:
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


def archive(entries: dict[str, str | bytes]) -> bytes:
    """Build a ZIP container. The `mimetype` entry is stored, and the other entries are deflated."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as container:
        for name, contents in entries.items():
            method = zipfile.ZIP_STORED if name == 'mimetype' else zipfile.ZIP_DEFLATED
            container.writestr(name, contents, compress_type=method)
    return buffer.getvalue()


def paragraph(text: str, style: str | None = None) -> str:
    properties = '' if style is None else f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>'
    return f'<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>'


def table(rows: list[list[str]]) -> str:
    cells = ''.join('<w:tr>' + ''.join(f'<w:tc>{paragraph(value)}</w:tc>' for value in row) + '</w:tr>' for row in rows)
    return f'<w:tbl>{cells}</w:tbl>'


def docx(body: str) -> bytes:
    document = f'<w:document xmlns:w="{WORD_NAMESPACE}"><w:body>{body}</w:body></w:document>'
    return archive({'[Content_Types].xml': CONTENT_TYPES, 'word/document.xml': document})


def xlsx(sheet: str, rows: list[list[str]]) -> bytes:
    cells = ''.join(
        f'<row r="{row_number}">'
        + ''.join(
            f'<c r="{chr(65 + column)}{row_number}" t="inlineStr"><is><t>{value}</t></is></c>'
            for column, value in enumerate(row)
        )
        + '</row>'
        for row_number, row in enumerate(rows, start=1)
    )
    return archive(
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


def ods(sheet: str, rows: list[list[str]]) -> bytes:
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
    return archive({'mimetype': ODS_MIME_TYPE, 'META-INF/manifest.xml': ODS_MANIFEST, 'content.xml': content})


def xls(sheet: str, rows: list[list[str]]) -> bytes:
    """Build a BIFF8 XLS workbook with one sheet of label cells in a version 3 compound file."""

    def record(kind: int, data: bytes) -> bytes:
        return struct.pack('<HH', kind, len(data)) + data

    def bof(kind: int) -> bytes:
        return record(0x0809, struct.pack('<HH', 0x0600, kind) + bytes(12))

    name = struct.pack('<BB', len(sheet), 0) + sheet.encode('latin-1')
    globals_length = len(bof(0x0005)) + 4 + 6 + len(name) + 4
    stream = bof(0x0005) + record(0x0085, struct.pack('<IBB', globals_length, 0, 0) + name) + record(0x000A, b'')
    stream += bof(0x0010)
    for row_number, row in enumerate(rows):
        for column, value in enumerate(row):
            text = value.encode('latin-1')
            stream += record(0x0204, struct.pack('<HHHHB', row_number, column, 0, len(text), 0) + text)
    stream += record(0x000A, b'')
    return _compound_file(stream.ljust(4096, b'\0'))


def _compound_file(stream: bytes) -> bytes:
    """Build a compound file with 512-byte sectors and one `Workbook` stream of 4096 bytes."""
    header = (
        b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
        + bytes(16)
        + struct.pack('<HHHHH', 0x3E, 3, 0xFFFE, 9, 6)
        + bytes(6)
        + struct.pack('<10I', 0, 1, 1, 0, 4096, END_OF_CHAIN, 0, END_OF_CHAIN, 0, 0)
        + struct.pack('<108I', *[FREE_SECTOR] * 108)
    )
    fat = [0xFFFFFFFD, END_OF_CHAIN, *range(3, 10), END_OF_CHAIN]
    fat += [FREE_SECTOR] * (128 - len(fat))
    directory = (
        _directory_entry('Root Entry', kind=5, child=1, start=END_OF_CHAIN, size=0)
        + _directory_entry('Workbook', kind=2, child=FREE_SECTOR, start=2, size=len(stream))
        + _directory_entry('', kind=0, child=FREE_SECTOR, start=FREE_SECTOR, size=0) * 2
    )
    return header + struct.pack('<128I', *fat) + directory + stream


def _directory_entry(name: str, *, kind: int, child: int, start: int, size: int) -> bytes:
    encoded = name.encode('utf-16-le')
    length = len(encoded) + 2 if name else 0
    links = struct.pack('<III', FREE_SECTOR, FREE_SECTOR, child)
    return (
        encoded.ljust(64, b'\0')
        + struct.pack('<HBB', length, kind, 1)
        + links
        + bytes(36)
        + struct.pack('<III', start, size, 0)
    )
