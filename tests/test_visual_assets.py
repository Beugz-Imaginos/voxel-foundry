import struct
import unittest
import zlib
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class VisualAssetTests(unittest.TestCase):
    def test_natural_material_sheet_is_a_square_cell_four_by_two_png(self):
        path = PROJECT_ROOT / "client" / "assets" / "natural-materials-sheet-v2.png"
        payload = path.read_bytes()
        self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", payload[16:24])
        self.assertEqual(width / 4, height / 2)
        self.assertGreater(len(payload), 500_000)

    def test_natural_material_sheet_is_preloaded_with_a_procedural_fallback(self):
        html = (PROJECT_ROOT / "client" / "index.html").read_text(encoding="utf-8")
        atlas = (PROJECT_ROOT / "client" / "js" / "texture_atlas.js").read_text(encoding="utf-8")
        self.assertIn('rel="preload" as="image" href="/assets/natural-materials-sheet-v2.png"', html)
        self.assertIn("texture.userData.naturalMaterialsFallback = true", atlas)
        self.assertIn("_enhanceNaturalMaterials", atlas)
        self.assertIn("Natural material sheet unavailable", atlas)

    def test_fantasy_material_sheet_is_an_exact_three_by_two_png(self):
        path = PROJECT_ROOT / "client" / "assets" / "fantasy-materials-sheet.png"
        payload = path.read_bytes()
        self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", payload[16:24])
        self.assertEqual((width, height), (1536, 1024))
        self.assertEqual(width // 3, height // 2)
        self.assertGreater(len(payload), 500_000)

    def test_material_sheet_is_preloaded_and_has_a_procedural_fallback(self):
        html = (PROJECT_ROOT / "client" / "index.html").read_text(encoding="utf-8")
        atlas = (PROJECT_ROOT / "client" / "js" / "texture_atlas.js").read_text(encoding="utf-8")
        self.assertIn('rel="preload" as="image" href="/assets/fantasy-materials-sheet.png"', html)
        self.assertIn("texture.userData.fantasyMaterialsFallback = true", atlas)
        self.assertIn("image.onerror", atlas)
        self.assertIn("Procedural fallback kept", atlas)

    def test_fantasy_flora_sheet_has_transparency_and_eight_occupied_cells(self):
        path = PROJECT_ROOT / "client" / "assets" / "fantasy-flora-sheet.png"
        width, height, alpha = _read_png_alpha(path)
        self.assertEqual((width, height), (1672, 941))
        self.assertEqual(alpha[0], 0)
        self.assertGreater(sum(value == 0 for value in alpha), width * height * 0.65)
        self.assertGreater(sum(value >= 220 for value in alpha), width * height * 0.15)

        for sprite in range(8):
            column = sprite % 4
            row = sprite // 4
            x1, x2 = round(column * width / 4), round((column + 1) * width / 4)
            y1, y2 = round(row * height / 2), round((row + 1) * height / 2)
            visible = sum(
                alpha[y * width + x] >= 180
                for y in range(y1, y2)
                for x in range(x1, x2)
            )
            self.assertGreater(visible, 10_000, f"flora sprite {sprite} is empty")

    def test_flora_sheet_is_preloaded_and_has_a_procedural_fallback(self):
        html = (PROJECT_ROOT / "client" / "index.html").read_text(encoding="utf-8")
        atlas = (PROJECT_ROOT / "client" / "js" / "texture_atlas.js").read_text(encoding="utf-8")
        self.assertIn('rel="preload" as="image" href="/assets/fantasy-flora-sheet.png"', html)
        self.assertIn("texture.userData.fantasyFloraFallback = true", atlas)
        self.assertIn("_enhanceFantasyFlora", atlas)


def _read_png_alpha(path):
    payload = path.read_bytes()
    if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AssertionError(f"Not a PNG: {path}")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", payload[16:26])
    if (bit_depth, color_type) != (8, 6):
        raise AssertionError(f"Expected 8-bit RGBA PNG, got depth={bit_depth} type={color_type}")

    offset = 8
    compressed = bytearray()
    while offset < len(payload):
        length = struct.unpack(">I", payload[offset:offset + 4])[0]
        chunk_type = payload[offset + 4:offset + 8]
        chunk_data = payload[offset + 8:offset + 8 + length]
        if chunk_type == b"IDAT":
            compressed.extend(chunk_data)
        offset += 12 + length

    raw = zlib.decompress(bytes(compressed))
    bytes_per_pixel = 4
    stride = width * bytes_per_pixel
    previous = bytearray(stride)
    alpha = []
    cursor = 0
    for _ in range(height):
        filter_type = raw[cursor]
        cursor += 1
        scanline = bytearray(raw[cursor:cursor + stride])
        cursor += stride
        for index in range(stride):
            left = scanline[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            above = previous[index]
            upper_left = previous[index - bytes_per_pixel] if index >= bytes_per_pixel else 0
            if filter_type == 1:
                scanline[index] = (scanline[index] + left) & 0xFF
            elif filter_type == 2:
                scanline[index] = (scanline[index] + above) & 0xFF
            elif filter_type == 3:
                scanline[index] = (scanline[index] + ((left + above) // 2)) & 0xFF
            elif filter_type == 4:
                scanline[index] = (scanline[index] + _paeth(left, above, upper_left)) & 0xFF
            elif filter_type != 0:
                raise AssertionError(f"Unsupported PNG filter {filter_type}")
        alpha.extend(scanline[3::4])
        previous = scanline
    return width, height, alpha


def _paeth(left, above, upper_left):
    estimate = left + above - upper_left
    distances = (abs(estimate - left), abs(estimate - above), abs(estimate - upper_left))
    return (left, above, upper_left)[distances.index(min(distances))]


if __name__ == "__main__":
    unittest.main()
