"""Read BIFF8/OfficeArt picture anchors; xlrd supplies all cells and styles.

Only JPEG/PNG/DIB pictures are supported. Unsupported drawings are skipped;
no macros, links, ActiveX, or other embedded objects are ever executed.
"""
from __future__ import annotations

from collections import defaultdict
from io import BytesIO
import struct
from pathlib import Path

import olefile
from PIL import Image

from .domain import Picture, Sheet


def _records(data: bytes):
    pos = 0
    while pos + 4 <= len(data):
        code, size = struct.unpack_from("<HH", data, pos)
        end = pos + 4 + size
        if end > len(data):
            break
        yield pos, code, data[pos + 4:end]
        pos = end


def _art(data: bytes):
    pos = 0
    while pos + 8 <= len(data):
        options, kind, length = struct.unpack_from("<HHI", data, pos)
        end = pos + 8 + length
        if end > len(data):
            break
        yield options, kind, data[pos + 8:end]
        pos = end


def _children(data: bytes, wanted: int, depth: int = 0):
    if depth > 24:
        return
    for options, kind, body in _art(data):
        if kind == wanted:
            yield options, body
        elif options & 15 == 15:
            yield from _children(body, wanted, depth + 1)


def _picture_data(body: bytes) -> bytes | None:
    # BSE contains at most one raster blip. Bound searches to that BSE, not the file.
    for signature in (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"):
        start = body.find(signature, 36)
        if start < 0:
            continue
        blob = body[start:]
        if signature.startswith(b"\xff"):
            end = blob.rfind(b"\xff\xd9")
            if end >= 0:
                blob = blob[:end + 2]
        try:
            with Image.open(BytesIO(blob)) as image:
                image.verify()
            return blob
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
    return None


def attach_xls_pictures(path: Path, sheets: list[Sheet]) -> int:
    """Attach pictures by BoundSheet offset/name. Returns unsupported-image count."""
    with olefile.OleFileIO(str(path)) as ole:
        stream_name = "Workbook" if ole.exists("Workbook") else "Book"
        data = ole.openstream(stream_name).read()
    records = list(_records(data))
    bounds: list[tuple[int, str]] = []
    global_drawing = bytearray()
    sheet_drawings: dict[str, bytearray] = defaultdict(bytearray)
    for _, code, payload in records:
        if code == 0x0085 and len(payload) >= 8:
            offset = struct.unpack_from("<I", payload)[0]
            length, unicode = payload[6], payload[7] & 1
            name = payload[8:8 + length * (2 if unicode else 1)].decode("utf-16le" if unicode else "latin1", "replace")
            bounds.append((offset, name))
    bounds.sort()
    current_name = None
    next_bound = 0
    continuation: bytearray | None = None
    for offset, code, payload in records:
        while next_bound < len(bounds) and offset >= bounds[next_bound][0]:
            current_name = bounds[next_bound][1]
            next_bound += 1
        if code == 0x00EB:
            global_drawing.extend(payload)
            continuation = global_drawing
        elif code == 0x00EC and current_name is not None:
            continuation = sheet_drawings[current_name]
            continuation.extend(payload)
        elif code == 0x003C and continuation is not None:
            continuation.extend(payload)
        elif code == 0x005D and current_name is not None:
            # OfficeArt can continue after an intervening OBJ, not just directly
            # after MSODRAWING. TXO deliberately resets this state below: its
            # CONTINUE records are text, not OfficeArt bytes.
            pass
        else:
            continuation = None
    blobs = [_picture_data(body) for _, body in _children(bytes(global_drawing), 0xF007)]
    unsupported = sum(blob is None for blob in blobs)
    by_name = {sheet.name: sheet for sheet in sheets}
    for name, drawing in sheet_drawings.items():
        sheet = by_name.get(name)
        if sheet is None:
            continue
        for _, shape in _children(bytes(drawing), 0xF004):
            image_id, anchor = None, None
            for options, kind, body in _art(shape):
                if kind == 0xF00B:
                    count = options >> 4
                    for pos in range(0, min(count * 6, len(body) - 5), 6):
                        prop, value = struct.unpack_from("<HI", body, pos)
                        if prop & 0x3FFF == 0x0104:
                            image_id = value - 1
                elif kind == 0xF010 and len(body) >= 18:
                    anchor = struct.unpack_from("<9H", body)
            if image_id is None or anchor is None or not 0 <= image_id < len(blobs):
                continue
            blob = blobs[image_id]
            if blob is None:
                continue
            _, c1, dx1, r1, dy1, c2, dx2, r2, dy2 = anchor
            if r1 >= sheet.row_count or c1 >= sheet.col_count or r2 < r1 or c2 < c1:
                continue
            cw = lambda c: 0 if c in sheet.hidden_cols else sheet.col_widths.get(c, sheet.default_width)
            rh = lambda r: 0 if r in sheet.hidden_rows else sheet.row_heights.get(r, sheet.default_height)
            x, y = cw(c1) * dx1 / 1024, rh(r1) * dy1 / 256
            width = sum(cw(c) for c in range(c1, c2)) + cw(c2) * dx2 / 1024 - x
            height = sum(rh(r) for r in range(r1, r2)) + rh(r2) * dy2 / 256 - y
            if width > 1 and height > 1:
                sheet.pictures.append(Picture(blob, r1, c1, width, height, x, y))
    return unsupported
