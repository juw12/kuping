"""Earshot - pictures of the shell, drawn from the STL files that build_shell.py writes.

    python render_views.py        -> out/views.png

Needs numpy and Pillow. A small depth-buffer drawing with flat shading and outlines.
These are drawings of the CAD model for the README. The model itself is the STEP files.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "out"

SHELL = (143, 211, 199)
LID = (99, 179, 165)
PART_COLOURS = {
    "oled_glass": (26, 31, 43),
    "oled_board": (47, 95, 168),
    "microphone": (123, 79, 176),
    "touch_pad": (201, 37, 44),
    "charger": (58, 122, 92),
    "motor": (185, 182, 171),
    "led": (243, 236, 217),
    "led_chip": (255, 196, 64),
    "esp32_board": (29, 42, 68),
    "usb_socket": (150, 150, 150),
    "battery": (217, 164, 65),
}
PAPER = (250, 248, 242)
PIXELS_PER_MM = 14          # drawn at this scale, then halved for smooth edges


def read_stl(path):
    """Triangles of a binary STL as an array of shape (n, 3, 3)."""
    data = np.fromfile(
        path,
        dtype=np.dtype([("normal", "<f4", 3), ("points", "<f4", (3, 3)), ("attribute", "<u2")]),
        offset=84,
    )
    return data["points"].astype(float)


def camera(forward, up):
    forward = np.array(forward, dtype=float)
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, np.array(up, dtype=float))
    right /= np.linalg.norm(right)
    true_up = np.cross(right, forward)
    return right, true_up, forward


def draw(meshes, forward, up, size_mm, centre):
    """meshes: list of (triangles, colour). Returns an RGB picture."""
    right, true_up, forward = camera(forward, up)
    width = int(size_mm[0] * PIXELS_PER_MM)
    height = int(size_mm[1] * PIXELS_PER_MM)
    colour = np.empty((height, width, 3), dtype=float)
    colour[:] = PAPER
    depth = np.full((height, width), np.inf)
    light = right * 0.35 + true_up * 0.45 - forward * 0.82
    light /= np.linalg.norm(light)

    for triangles, base in meshes:
        relative = triangles - np.array(centre)
        xs = relative @ right * PIXELS_PER_MM + width / 2
        ys = height / 2 - relative @ true_up * PIXELS_PER_MM
        zs = relative @ forward
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        lengths = np.linalg.norm(normals, axis=1)
        lengths[lengths == 0] = 1.0
        normals /= lengths[:, None]
        shades = 0.42 + 0.58 * np.abs(normals @ light)
        for index in range(len(triangles)):
            x, y, z = xs[index], ys[index], zs[index]
            x0, x1 = int(max(np.floor(x.min()), 0)), int(min(np.ceil(x.max()), width - 1))
            y0, y1 = int(max(np.floor(y.min()), 0)), int(min(np.ceil(y.max()), height - 1))
            if x1 < x0 or y1 < y0:
                continue
            area = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0])
            if abs(area) < 1e-9:
                continue
            grid_x, grid_y = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w0 = ((x[1] - grid_x) * (y[2] - grid_y) - (x[2] - grid_x) * (y[1] - grid_y)) / area
            w1 = ((x[2] - grid_x) * (y[0] - grid_y) - (x[0] - grid_x) * (y[2] - grid_y)) / area
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not inside.any():
                continue
            pixel_depth = w0 * z[0] + w1 * z[1] + w2 * z[2]
            window = depth[y0:y1 + 1, x0:x1 + 1]
            nearer = inside & (pixel_depth < window - 1e-6)
            window[nearer] = pixel_depth[nearer]
            colour[y0:y1 + 1, x0:x1 + 1][nearer] = np.array(base) * shades[index]

    # outlines where the depth jumps
    finite = np.where(np.isfinite(depth), depth, 1e3)
    jump = np.zeros_like(finite, dtype=bool)
    jump[:, 1:] |= np.abs(np.diff(finite, axis=1)) > 0.35
    jump[1:, :] |= np.abs(np.diff(finite, axis=0)) > 0.35
    colour[jump] *= 0.35

    picture = Image.fromarray(np.clip(colour, 0, 255).astype(np.uint8))
    return picture.resize((width // 2, height // 2), Image.LANCZOS)


def caption(picture, text):
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 22)
    except OSError:
        font = ImageFont.load_default()
    framed = Image.new("RGB", (picture.width, picture.height + 44), PAPER)
    framed.paste(picture, (0, 44))
    ImageDraw.Draw(framed).text((14, 10), text, fill=(29, 42, 68), font=font)
    return framed


def main():
    tub = read_stl(OUT / "earshot_tub_print.stl")
    lid = read_stl(OUT / "earshot_lid_in_place.stl")
    parts = {name: read_stl(OUT / f"part_{name}.stl") for name in PART_COLOURS}
    all_parts = [(parts[name], PART_COLOURS[name]) for name in parts]
    front_layer = [
        (parts[name], PART_COLOURS[name]) for name in parts if name not in ("battery", "esp32_board", "usb_socket")
    ]
    centre = (0.0, 42.5, 7.8)

    panels = [
        caption(
            draw(
                [(tub, SHELL), (parts["oled_glass"], PART_COLOURS["oled_glass"]), (parts["led_chip"], PART_COLOURS["led_chip"])],
                (0, 0, 1),
                (0, 1, 0),
                (42, 92),
                centre,
            ),
            "Front",
        ),
        caption(
            draw(
                [(tub, SHELL), (lid, LID), (parts["oled_glass"], PART_COLOURS["oled_glass"])]
                + [(parts["usb_socket"], PART_COLOURS["usb_socket"]), (parts["led_chip"], PART_COLOURS["led_chip"])],
                (-0.55, 0.5, 1),
                (0, 1, 0.25),
                (62, 92),
                centre,
            ),
            "Closed, seen from below",
        ),
        caption(draw([(tub, SHELL)] + front_layer, (0, 0, -1), (0, 1, 0), (42, 92), centre), "Open: front layer"),
        caption(draw([(tub, SHELL)] + all_parts, (0, 0, -1), (0, 1, 0), (42, 92), centre), "Open: all parts"),
        caption(draw([(lid, LID)], (0, 0, 1), (0, 1, 0), (42, 92), centre), "Lid, inside"),
    ]
    sheet = Image.new("RGB", (sum(panel.width for panel in panels), panels[0].height), PAPER)
    x = 0
    for panel in panels:
        sheet.paste(panel, (x, 0))
        x += panel.width
    sheet.save(OUT / "views.png", optimize=True)
    print("wrote", OUT / "views.png", sheet.size)


if __name__ == "__main__":
    main()
