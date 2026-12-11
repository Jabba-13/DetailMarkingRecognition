"""Deterministic procedural Cyrillic metal stamps, height-map shading, Paddle labels.

No source photographs or network calls. This is an approximate relief renderer,
not a calibrated simulation of steel plastic deformation or a real test set.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import platform
import sys
import shutil

import cv2
import numpy as np
import PIL
import fontTools
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont

CYRILLIC = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
ALPHABET = CYRILLIC + "0123456789-./ "
# This predecessor differs only in restart bookkeeping, not rendering or RNG.
RESUME_COMPATIBLE_SHA256 = {'b8d50ff4deae39d1ab5aaa016701c438e64b662198080b9efe5a444b02fb3313'}
LEVELS = {
    "easy": dict(jitter=1.0, angle=2.5, damage=1, scratches=45, blur=.25, noise=.8, perspective=.025, warp=.45, pits=15),
    "medium": dict(jitter=2.0, angle=5, damage=4, scratches=110, blur=.55, noise=1.8, perspective=.045, warp=1.05, pits=70),
    "hard": dict(jitter=3.5, angle=8, damage=8, scratches=220, blur=.9, noise=3, perspective=.065, warp=1.7, pits=150),
}


def fingerprint(lines):
    return hashlib.sha256(json.dumps(lines, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def split_for(lines):
    value = int(fingerprint(lines)[:8], 16) % 100
    return "train" if value < 80 else "val" if value < 90 else "test"


def random_lines(rng):
    mode = int(rng.integers(3))
    if mode == 0:
        # Formats only; the interpretation of the photographed fields is unknown.
        return [f"{rng.choice(['ЭИ', 'ЭП', 'ХН', 'АМ'])} {rng.integers(100, 1000)}",
                f"{rng.choice(['Э', 'П', 'А', 'К'])} {rng.integers(0, 1000000):06d}",
                str(rng.integers(1, 500))]
    if mode == 1:
        return [f"{rng.integers(100, 2000)}-{rng.integers(0, 100):02d}-{rng.integers(0, 10000):04d}",
                f"ТС{rng.integers(1, 10)}" + (" ПР." if rng.random() < .25 else ""),
                str(rng.integers(1, 500))]
    # Exercise the full Russian alphabet rather than learn only ЭИ and Э.
    return ["".join(rng.choice(list(CYRILLIC), int(rng.integers(2, 5)))) + f" {rng.integers(0, 10000):04d}",
            "".join(rng.choice(list(CYRILLIC), 1)) + f" {rng.integers(0, 1000000):06d}",
            str(rng.integers(1, 500))]


def find_fonts(paths, required):
    if not paths:
        paths = [str(p) for p in [Path("C:/Windows/Fonts/arial.ttf"),
                                  Path("C:/Windows/Fonts/ARIALN.TTF"),
                                  Path("C:/Windows/Fonts/bahnschrift.ttf"),
                                  Path("C:/Windows/Fonts/segoeui.ttf"),
                                  Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                                  Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf")] if p.is_file()]
    if not paths:
        raise ValueError("No fonts found. Pass --font path/to/a/Cyrillic.ttf (repeatable).")
    valid = []
    for name in paths:
        path = Path(name).resolve()
        with TTFont(path) as font:
            missing = sorted(c for c in required if not c.isspace() and ord(c) not in font.getBestCmap())
            os2 = font.get('OS/2')
            panose = os2.panose if os2 is not None else None
            # OpenType OS/2: Latin Text PANOSE styles 11..15 are sans serif;
            # IBM family class 8 is a fallback when PANOSE is unspecified.
            sans = panose is not None and (
                (panose.bFamilyType == 2 and 11 <= panose.bSerifStyle <= 15)
                or (panose.bFamilyType in (0, 1, 2) and panose.bSerifStyle in (0, 1)
                    and (os2.sFamilyClass >> 8) == 8))
            if not sans:
                raise ValueError(f'Font {path} is serif or has no verified sans-serif classification; choose a sans-serif font')
        if missing:
            raise ValueError(f"Font {path} lacks glyphs: {''.join(missing)}")
        valid.append(path)
    return valid


def weather_glyph(mask, rng, difficulty, wear, style='subtle'):
    """Subtle mode preserves the mask exactly; damaged mode is opt-in."""
    p = LEVELS[difficulty]
    mask = np.pad(mask, 6).astype(np.float32)
    if style == 'subtle':
        return mask
    h, w = mask.shape
    y, x = np.mgrid[:h, :w].astype(np.float32)
    amplitude = p['warp'] * wear
    flow = [cv2.resize(rng.normal(0, amplitude, (5, 5)).astype(np.float32), (w, h),
                       interpolation=cv2.INTER_CUBIC) for _ in range(2)]
    mask = cv2.remap(mask, x+flow[0], y+flow[1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    # Uneven edges: smoothly blend the eroded and original outline.
    eroded = cv2.erode(mask, np.ones((3, 3), np.uint8))
    edge_wear = cv2.resize(rng.uniform(0, min(.85, wear*.55), (5, 5)).astype(np.float32), (w, h))
    mask = np.clip(mask*(1-edge_wear) + eroded*edge_wear, 0, 1)
    yy, xx = np.where(mask > .2)
    attenuation = np.ones_like(mask)
    if len(xx):
        for _ in range(int(rng.integers(round(p['damage']*wear)+1))):
            j = int(rng.integers(len(xx)))
            cv2.ellipse(attenuation, (int(xx[j]), int(yy[j])),
                        (int(rng.integers(1, 5)), int(rng.integers(1, 4))),
                        float(rng.uniform(0, 180)), 0, 360, float(rng.uniform(.06, .55)), -1)
        if difficulty != 'easy' and rng.random() < min(.6, wear*.3):
            j = int(rng.integers(len(xx)))
            origin = (int(xx[j]), int(yy[j]))
            end = (origin[0]+int(rng.integers(-9, 10)), origin[1]+int(rng.integers(-9, 10)))
            cv2.line(attenuation, origin, end, float(rng.uniform(.05, .35)), 1)
    mask *= attenuation
    # Faint adjacent impression from an imperfect second strike.
    if rng.random() < min(.3, wear*.12):
        shift = np.float32([[1, 0, rng.uniform(-2.5, 2.5)], [0, 1, rng.uniform(-1.5, 1.5)]])
        ghost = cv2.warpAffine(mask, shift, (w, h)) * float(rng.uniform(.08, .2))
        mask = np.maximum(mask, ghost)
    return mask


def partial_strike(mask, rng, probability=.18, strength=1., min_opacity=.15):
    """One to three irregular low-opacity patches with broad soft shoulders."""
    factor = np.ones_like(mask, dtype=np.float32)
    if not np.isfinite(min_opacity) or not 0 < min_opacity <= 1:
        raise ValueError('min_opacity must be finite and in (0, 1]')
    if probability <= 0 or strength <= 0 or min_opacity == 1 or rng.random() >= probability:
        return factor, None
    binary = (mask > .3).astype(np.uint8)
    # Pick a medial ridge to weaken both edges of a stroke together.
    distance_to_edge = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
    ridge = (distance_to_edge >= cv2.dilate(distance_to_edge, np.ones((3, 3), np.uint8)) - 1e-5) & (binary > 0)
    stroke_ys = np.where(binary > 0)[0]
    if not len(stroke_ys):
        return factor, None
    y0, y1 = int(stroke_ys.min()), int(stroke_ys.max())
    yy = np.arange(mask.shape[0])[:, None]
    interior = ridge & (yy >= y0 + .18*(y1-y0)) & (yy <= y1 - .18*(y1-y0))
    ys, xs = np.where(interior if interior.any() else ridge)
    if not len(xs):
        return factor, None
    selected = int(rng.integers(len(xs)))
    cx, cy = int(xs[selected]), int(ys[selected])
    h, w = mask.shape
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    dx, dy = xx-cx, yy-cy
    # Estimate the local stroke direction; stretch the fade along that stroke.
    local = (dx*dx + dy*dy <= 49) & (binary > 0)
    coordinates = np.column_stack((dx[local], dy[local]))
    if len(coordinates) >= 3:
        weights = np.exp(-np.sum(coordinates**2, axis=1)/32)
        mean = np.average(coordinates, axis=0, weights=weights)
        centred = coordinates-mean
        covariance = (centred.T * weights) @ centred / weights.sum()
        _, vectors = np.linalg.eigh(covariance)
        tangent = vectors[:, -1]
        angle = float(np.arctan2(tangent[1], tangent[0]))
    else:
        angle = 0.
    angle += float(rng.uniform(-.15, .15))
    patch_count = int(rng.choice([1, 2, 3], p=[.25, .55, .20]))
    centres = [(cx, cy)]
    for _ in range(patch_count-1):
        for _ in range(20):
            selected = int(rng.integers(len(xs)))
            point = (int(xs[selected]), int(ys[selected]))
            if all(np.hypot(point[0]-a, point[1]-b) >= 10 for a,b in centres):
                centres.append(point)
                break
    cloud = cv2.resize(rng.uniform(-1, 1, (4, 4)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    cloud = cv2.GaussianBlur(cloud, (0, 0), 2)
    edge_distance = np.minimum.reduce([xx, yy, w-1-xx, h-1-yy])
    border_support = np.clip(edge_distance/6, 0, 1)
    border_support = border_support**2*(3-2*border_support)
    patches = []
    for px,py in centres:
        patches.append(dict(center=[px,py], radii=[float(rng.uniform(12, 18)),
                                                  max(float(rng.uniform(10, 14)), float(distance_to_edge[py,px])*3+4)],
                            angle_deg=float(np.degrees(angle)+rng.uniform(-20, 20)),
                            profile_min=float(rng.uniform(.005, .025))))
    # Keep broad smooth shoulders, but retain a faint impression at the centre.
    loss_budget = .60
    for attempt in range(18):
        opacity = np.ones_like(mask, dtype=np.float32)
        for patch in patches:
            px,py = patch['center']
            pa = np.radians(patch['angle_deg'])
            pu = (xx-px)*np.cos(pa)+(yy-py)*np.sin(pa)
            pv = -(xx-px)*np.sin(pa)+(yy-py)*np.cos(pa)
            rx,ry = patch['radii']
            distance = np.sqrt((pu/rx)**2+(pv/ry)**2)
            # Slightly asymmetric patch boundaries, with a finite low-opacity
            # core and a long smooth transition back to the intact contour.
            distance *= np.clip(1+.20*cloud, .75, 1.25)
            transition = np.clip((distance-.30)/1.0, 0, 1)
            transition = transition**2*(3-2*transition)
            opacity *= patch['profile_min']+(1-patch['profile_min'])*transition
        # Remap the combined field rather than clipping it: overlapping patches
        # cannot multiply the opacity back towards zero, and the fade stays smooth.
        opacity = min_opacity + (1-min_opacity)*opacity
        # Return smoothly to full opacity in the empty padded border; otherwise
        # pasting neighbouring glyph fields could leave a rectangular cutoff.
        factor = (1-strength*(1-opacity)*border_support).astype(np.float32)
        lost = float(np.sum(mask*(1-factor))/max(float(mask.sum()),1e-6))
        if lost <= loss_budget:
            first = patches[0]
            near_zero = float(np.sum(mask*(factor<.05))/max(float(mask.sum()),1e-6))
            return factor, dict(center=first['center'], radii=first['radii'], strength=strength,
                                requested_strength=strength, loss_budget=loss_budget,
                                lost_depth_fraction=lost, angle_deg=first['angle_deg'],
                                opacity_min=float(factor[mask>.3].min()), near_zero_fraction=near_zero,
                                min_opacity_requested=min_opacity,
                                patches=patches, profile='patchy-opacity-v9-visible')
        # First drop extra spots; keep the primary one and its smooth shoulders.
        if len(patches)>1:
            patches.pop()
        else:
            patches[0]['radii'] = [r*.92 for r in patches[0]['radii']]
    return np.ones_like(mask, dtype=np.float32), None


def stamp_line(text, font_path, rng, difficulty, wear=.6, glyph_style='subtle',
               incomplete_prob=.18, incomplete_strength=1., *, return_attenuation=False,
               incomplete_min_opacity=.15):
    """A different pose and indentation depth for every individual punch."""
    p = LEVELS[difficulty]
    size = int(rng.integers(50, 69))
    font = ImageFont.truetype(str(font_path), size)
    cap_bounds = font.getbbox('0', anchor='ls')
    baseline = 24 - cap_bounds[1]
    spacing = float(rng.uniform(2, 7))
    widths = [float(font.getlength(c)) for c in text]
    width = int(sum(widths) + spacing * len(text) + 50)
    height = size + 54
    coverage = np.zeros((height, width), np.float32)
    rim_coverage = np.zeros_like(coverage)
    depths = np.zeros_like(coverage)
    strike_attenuation = np.ones_like(coverage)
    incomplete_events = []
    character_bounds = []
    cursor = 18.0
    for char_index, (char, advance) in enumerate(zip(text, widths)):
        if not char.isspace():
            glyph = Image.new("L", (size * 2, size * 2))
            # Keep font bearings: cropping every punch to its ink and then
            # top-aligning it incorrectly puts hyphens/dots at the cap top.
            ImageDraw.Draw(glyph).text((size // 2, size), char, font=font, fill=255, anchor='ls')
            punch_angle = p['angle'] * (1 if glyph_style == 'damaged' else .25)
            glyph = glyph.rotate(float(rng.uniform(-punch_angle, punch_angle)), Image.Resampling.BICUBIC,
                                 center=(size//2+advance/2, size+(cap_bounds[1]+cap_bounds[3])/2))
            bbox = glyph.getbbox()
            if bbox is None:
                raise ValueError(f"Empty glyph for {char!r}")
            glyph = glyph.crop(bbox)
            mask = np.asarray(glyph).astype(np.float32) / 255
            mask = weather_glyph(mask, rng, difficulty, wear, glyph_style)
            jitter = p['jitter'] * (1 if glyph_style == 'damaged' else .3)
            # weather_glyph adds a six-pixel border around the cropped mask.
            x = round(cursor + bbox[0] - size//2 - 6 + rng.uniform(-jitter, jitter))
            y = round(baseline + bbox[1] - size - 6 + rng.uniform(-jitter, jitter))
            h, w = mask.shape
            character_bounds.append((x, x+w))
            if x < 0 or y < 0 or x + w > width or y + h > height:
                raise ValueError("Glyph exceeds generated line canvas")
            if glyph_style == 'subtle':
                depth = float(rng.uniform(1.9, 2.5))
                variation = min(.2, wear*.08)
                # Slow depth variation changes edge brightness without erasing strokes.
                local_depth = cv2.resize(rng.uniform(1-variation, 1+variation, (2, 3)).astype(np.float32), (w, h))
            else:
                depth = float(rng.uniform(1.3, 3.2))
                local_depth = cv2.resize(rng.uniform(max(.25, 1-wear*.45), 1.15, (5, 5)).astype(np.float32), (w, h))
            # Independent effect RNG keeps font/layout/light identical when this
            # effect is disabled, making complete/partial comparisons meaningful.
            effect_rng = np.random.default_rng(int(rng.integers(0, 2**32)))
            partial, event = partial_strike(mask, effect_rng, incomplete_prob, incomplete_strength, incomplete_min_opacity)
            if event is not None:
                incomplete_events.append(dict(character_index=char_index, character=char, **event))
            coverage[y:y+h, x:x+w] = np.maximum(coverage[y:y+h, x:x+w], mask)
            rim_coverage[y:y+h, x:x+w] = np.maximum(rim_coverage[y:y+h, x:x+w], mask)
            depths[y:y+h, x:x+w] = np.maximum(depths[y:y+h, x:x+w], mask * depth * local_depth)
            strike_attenuation[y:y+h, x:x+w] = np.minimum(strike_attenuation[y:y+h, x:x+w], partial)
        else:
            character_bounds.append((cursor, cursor+advance))
        cursor += advance + spacing
    yy, xx = np.where(coverage > .1)
    if len(xx) == 0:
        raise ValueError("Text has no visible glyphs")
    x0, x1 = max(0, int(xx.min()) - 6), min(width, int(xx.max()) + 7)
    y0, y1 = max(0, int(yy.min()) - 6), min(height, int(yy.max()) + 7)
    coverage = coverage[y0:y1, x0:x1]
    rim_coverage = rim_coverage[y0:y1, x0:x1]
    depths = depths[y0:y1, x0:x1]
    strike_attenuation = strike_attenuation[y0:y1, x0:x1]
    # An indented stroke with a slightly raised displaced-material rim.
    groove = cv2.GaussianBlur(depths, (0, 0), float(rng.uniform(.55, 1.15)))
    dilated = cv2.dilate(rim_coverage, np.ones((5, 5), np.uint8))
    rim = cv2.GaussianBlur(np.maximum(dilated - rim_coverage, 0), (0, 0), .7)
    relief = -groove + rim * float(rng.uniform(.0, .04))
    if return_attenuation:
        return relief, incomplete_events, strike_attenuation, [(max(0,a-x0), min(x1-x0,b-x0)) for a,b in character_bounds]
    return relief * strike_attenuation, incomplete_events


def render_block(lines, font_path, rng, difficulty, target_w, target_h, wear=.6, glyph_style='subtle',
                 incomplete_prob=.18, incomplete_strength=1., incomplete_min_opacity=.15, field_spec=None):
    rendered = [stamp_line(text, font_path, rng, difficulty, wear, glyph_style, incomplete_prob, incomplete_strength,
                           return_attenuation=True, incomplete_min_opacity=incomplete_min_opacity) for text in lines]
    for i, factor in enumerate((field_spec or {}).get('line_scales', [1.0]*len(lines))):
        if not .5 <= factor <= 2:
            raise ValueError('Invalid field line scale')
        if factor != 1:
            relief, events, fade, bounds = rendered[i]
            h0,w0 = relief.shape
            width,height = round(w0*factor),round(h0*factor)
            rendered[i] = (cv2.resize(relief,(width,height)),events,
                           cv2.resize(fade,(width,height)),[(round(a*width/w0),round(b*width/w0)) for a,b in bounds])
    heights = [r[0] for r in rendered]
    gap = int(rng.integers(20, 38))
    pad = 32
    w = max(h.shape[1] for h in heights) + pad * 2
    h = sum(a.shape[0] for a in heights) + gap * (len(lines) - 1) + pad * 2
    canvas = np.zeros((h, w), np.float32)
    attenuation = np.ones((h, w), np.float32)
    annotations = []
    y = pad
    for index, (text, heightmap) in enumerate(zip(lines, heights)):
        hh, ww = heightmap.shape
        x = pad + int(rng.integers(0, max(1, w - ww - pad * 2 + 1)))
        canvas[y:y+hh, x:x+ww] += heightmap
        attenuation[y:y+hh, x:x+ww] = rendered[index][2]
        quad = [[x, y], [x+ww-1, y], [x+ww-1, y+hh-1], [x, y+hh-1]]
        annotations.append(dict(text=text, line_index=index, points=quad, incomplete_characters=rendered[index][1]))
        if field_spec:
            annotations[-1]['field_spans'] = []
            for span in field_spec['spans']:
                if span['line_index'] != index:
                    continue
                bounds = rendered[index][3]
                left = max(0, bounds[span['start']][0]-3)
                right = min(ww-1, bounds[span['end']-1][1]+3)
                points = [[x+left,y],[x+right,y],[x+right,y+hh-1],[x+left,y+hh-1]]
                annotations[-1]['field_spans'].append(dict(**span, text=text[span['start']:span['end']], points=points))
        y += hh + gap
    scale = min((target_w - 30) / w, (target_h - 30) / h, 1.25)
    nw, nh = max(2, round(w * scale)), max(2, round(h * scale))
    canvas = cv2.resize(canvas, (nw, nh))
    attenuation = cv2.resize(attenuation, (nw, nh))
    for item in annotations:
        item['points'] = (np.asarray(item['points']) * [nw/w, nh/h]).tolist()
        for span in item.get('field_spans', []):
            span['points'] = (np.asarray(span['points']) * [nw/w, nh/h]).tolist()
    return canvas, annotations, attenuation


def transform_points(points, matrix):
    return cv2.perspectiveTransform(np.asarray(points, np.float32)[None], matrix)[0]


def part_face(relief, annotations, rng, shape):
    """Place the complete marking on a larger, independently shaped part face."""
    if shape == 'mixed':
        shape = str(rng.choice(['round', 'rectangle', 'irregular']))
    h, w = relief.shape
    margin = int(rng.integers(20, 45))
    if shape == 'round':
        side = int(np.ceil(np.hypot(w, h)*1.08)) + margin*2
        fw, fh = side, side
    else:
        fw, fh = w+margin*2, h+margin*2
    x, y = (fw-w)//2, (fh-h)//2
    heightmap = np.zeros((fh, fw), np.float32)
    heightmap[y:y+h, x:x+w] = relief
    translated = [{**a, 'points':(np.asarray(a['points']) + [x, y]).tolist()} for a in annotations]
    for a in translated:
        for span in a.get('field_spans', []):
            span['points'] = (np.asarray(span['points']) + [x,y]).tolist()
    face = np.zeros((fh, fw), np.float32)
    if shape == 'round':
        angles = np.linspace(0, 2*np.pi, 96, endpoint=False)
        phase = float(rng.uniform(0, 2*np.pi))
        radius = min(fw, fh)*.48*(1+.012*np.sin(angles*7+phase)+.006*np.sin(angles*17))
        contour = np.column_stack([fw/2+radius*np.cos(angles), fh/2+radius*np.sin(angles)])
    elif shape == 'irregular':
        cut = int(rng.integers(5, margin))
        contour = np.array([[cut, 2], [fw-cut-1, 3], [fw-3, cut], [fw-2, fh-cut-1],
                            [fw-cut-1, fh-3], [cut, fh-2], [2, fh-cut-1], [3, cut]], np.float32)
        contour += rng.uniform(-2, 2, contour.shape)
    else:
        cut = int(rng.integers(3, 12))
        contour = np.array([[cut, 1], [fw-cut-1, 1], [fw-2, cut], [fw-2, fh-cut-1],
                            [fw-cut-1, fh-2], [cut, fh-2], [1, fh-cut-1], [1, cut]], np.float32)
    cv2.fillPoly(face, [np.round(contour).astype(np.int32)], 1.)
    if not all(face[round(py), round(px)] > 0 for a in translated for px, py in a['points']):
        raise ValueError('Part contour would clip marking')
    # Raised part and bevel normals make the actual outer edge visible.
    bevel = cv2.GaussianBlur(face, (0, 0), float(rng.uniform(1, 2.5))) * float(rng.uniform(2, 5))
    heightmap += bevel
    return heightmap, face, translated, contour, shape


def sample_angle(rng, rotation, fixed_angle, angle_jitter):
    if fixed_angle is not None:
        return float(fixed_angle)
    mode = rotation
    if mode == 'mixed':
        mode = str(rng.choice(['small', 'moderate', 'right-angle'], p=[.85, .10, .05]))
    if mode == 'moderate':
        return float(rng.uniform(-35, 35))
    if mode == 'small':
        return float(rng.uniform(-12, 12))
    if mode == 'right-angle':
        return float(rng.choice([0, 90, 180, 270]) + rng.uniform(-angle_jitter, angle_jitter))
    return float(rng.uniform(-180, 180))


def scene(blocks, fonts, rng, difficulty, width, height, *, wear=.6, rotation='mixed',
          fixed_angle=None, angle_jitter=0., part_shape='mixed', glyph_style='subtle', lighting_variation=.35,
          incomplete_prob=.18, incomplete_strength=1., return_opacity=False, incomplete_min_opacity=.15,
          metal_texture=None, texture_part_contours=False, field_specs=None):
    p = LEVELS[difficulty]
    yy, xx = np.mgrid[:height, :width].astype(np.float32)
    # Multiscale surface roughness, machining streaks, and scratched grooves.
    rough = cv2.resize(rng.normal(0, .055, (max(2, height//8), max(2, width//8))).astype(np.float32), (width, height))
    theta = float(rng.uniform(-1.2, 1.2))
    coord = xx * np.cos(theta) + yy * np.sin(theta)
    surface = rough + np.sin(coord * rng.uniform(.7, 1.7)) * .025
    scratches = np.zeros_like(surface)
    surface_factor = .4 if glyph_style == 'subtle' else 1.
    scratch_count = round(p['scratches'] * surface_factor)
    pit_count = round(p['pits'] * surface_factor)
    for _ in range(scratch_count):
        x, y = int(rng.integers(width)), int(rng.integers(height))
        length = float(rng.uniform(20, width * .75))
        angle = theta + rng.normal(0, .18)
        end = (round(x + np.sin(angle)*length), round(y - np.cos(angle)*length))
        cv2.line(scratches, (x, y), end, -float(rng.uniform(.08, .65))*surface_factor, int(rng.integers(1, 3)))
    surface += cv2.GaussianBlur(scratches, (0, 0), .6)
    pits = np.zeros((height, width), np.float32)
    for _ in range(pit_count):
        cv2.ellipse(pits, (int(rng.integers(width)), int(rng.integers(height))),
                    (int(rng.integers(1, 5)), int(rng.integers(1, 4))), float(rng.uniform(0, 180)),
                    0, 360, -float(rng.uniform(.1, .65))*surface_factor, -1)
    surface += cv2.GaussianBlur(pits, (0, 0), .7)
    stamps = np.zeros_like(surface)
    plain_stamps = np.zeros_like(surface)
    contrast_attenuation = np.ones_like(surface)
    plate_mask = np.zeros_like(surface)
    part_ids = np.zeros((height, width), np.uint8)
    all_lines, block_metadata = [], []
    cell_width = width / len(blocks)
    for block_id, lines in enumerate(blocks):
        font = fonts[int(rng.integers(len(fonts)))]
        text_relief, annotations, attenuation = render_block(lines, font, rng, difficulty, cell_width * .87, height * .78,
                                                              wear, glyph_style, incomplete_prob, incomplete_strength, incomplete_min_opacity,
                                                              (field_specs or {}).get(fingerprint(lines)))
        relief = text_relief
        relief, face, annotations, contour, shape = part_face(relief, annotations, rng, part_shape)
        hh, ww = relief.shape
        th, tw = text_relief.shape
        tx, ty = (ww-tw)//2, (hh-th)//2
        plain_relief = relief.copy()
        plain_relief[ty:ty+th, tx:tx+tw] -= text_relief
        fade_face = np.ones_like(relief)
        fade_face[ty:ty+th, tx:tx+tw] = attenuation
        center = (cell_width * (block_id + .5), height * float(rng.uniform(.44, .56)))
        source = np.float32([[0, 0], [ww-1, 0], [ww-1, hh-1], [0, hh-1]])
        angle_deg = sample_angle(rng, rotation, fixed_angle, angle_jitter)
        angle = angle_deg * np.pi / 180
        rotation_matrix = np.float32([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        destination = (source - [(ww-1)/2, (hh-1)/2]) @ rotation_matrix.T
        destination += rng.uniform(-p['perspective'], p['perspective'], (4, 2)) * [ww, hh]
        extent = np.ptp(destination, axis=0)
        destination *= min(1., cell_width*.92/max(float(extent[0]), 1), height*.88/max(float(extent[1]), 1))
        destination -= (destination.min(axis=0)+destination.max(axis=0))/2
        center = (center[0], float(np.clip(center[1], 6-destination[:,1].min(), height-7-destination[:,1].max())))
        destination += center
        matrix = cv2.getPerspectiveTransform(source, destination.astype(np.float32))
        projected = [transform_points(a['points'], matrix) for a in annotations]
        if any(np.any(q[:, 0] < 2) or np.any(q[:, 0] >= width-2) or np.any(q[:, 1] < 2) or np.any(q[:, 1] >= height-2) for q in projected):
            raise ValueError("Projected text extends outside frame; increase --width/--height")
        stamps += cv2.warpPerspective(relief, matrix, (width, height))
        plain_stamps += cv2.warpPerspective(plain_relief, matrix, (width, height))
        contrast_attenuation = np.minimum(contrast_attenuation, cv2.warpPerspective(fade_face, matrix, (width, height), borderValue=1))
        warped_face = cv2.warpPerspective(face, matrix, (width, height))
        plate_mask = np.maximum(plate_mask, warped_face)
        binary_face = cv2.warpPerspective(face.astype(np.uint8), matrix, (width, height), flags=cv2.INTER_NEAREST)
        part_ids[binary_face > 0] = block_id+1
        for a, q in zip(annotations, projected):
            for span in a.get('field_spans', []):
                span['points'] = transform_points(span['points'], matrix).round(3).tolist()
            all_lines.append({**a, 'points':q.round(3).tolist(), 'block_id':block_id})
        block_metadata.append(dict(block_id=block_id, lines=lines, text_group=fingerprint(lines), font=str(font),
                                   shape=shape, angle_deg=angle_deg, polygon=destination.round(3).tolist(),
                                   part_contour=transform_points(contour, matrix).round(3).tolist()))
    # A shallow global curvature affects normals and hence highlights.
    surface += float(rng.uniform(-.000015, .000015)) * (xx-width/2)**2
    def surface_normals(heightmap):
        dx = cv2.Sobel(heightmap.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3) / 8
        dy = cv2.Sobel(heightmap.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3) / 8
        normals = np.stack([-dx, -dy, np.ones_like(dx)], -1)
        return normals / np.linalg.norm(normals, axis=-1, keepdims=True)
    normals = surface_normals(surface + stamps)
    plain_normals = surface_normals(surface + plain_stamps)
    # Predominantly upper-left illumination makes a recessed stroke visually stable.
    azimuth = float(rng.uniform(3.5, 4.4))
    elevation = float(rng.uniform(.18, .7))
    light = np.float32([np.cos(azimuth)*np.cos(elevation), np.sin(azimuth)*np.cos(elevation), np.sin(elevation)])
    half_vector = light + [0, 0, 1]
    half_vector /= np.linalg.norm(half_vector)
    diffuse = np.maximum(normals @ light, 0)
    exponent = float(rng.uniform(14, 60))
    specular = np.maximum(normals @ half_vector, 0) ** exponent
    plain_diffuse = np.maximum(plain_normals @ light, 0)
    plain_specular = np.maximum(plain_normals @ half_vector, 0) ** exponent
    cloud = cv2.resize(rng.uniform(-1, 1, (5, 7)).astype(np.float32), (width, height), interpolation=cv2.INTER_CUBIC)
    cloud *= 20*lighting_variation
    base = float(rng.uniform(95, 150))
    specular_scale = float(rng.uniform(35, 85))
    gray = base + 75*(diffuse-float(light[2])) + specular_scale*specular + cloud
    # Shallow occlusion in the groove; no opaque ink is painted over the text.
    occlusion_scale = float(rng.uniform(6, 11))
    # Depth relative to the unmarked face, independent of the raised part's height.
    gray -= np.clip(plain_stamps-stamps, 0, 4) * occlusion_scale
    plain_gray = base + 75*(plain_diffuse-float(light[2])) + specular_scale*plain_specular + cloud
    # Blend the two equally illuminated metal surfaces. Depth-only fading left
    # saturated highlights until an abrupt threshold; here both bright and dark
    # stroke edges lose contrast continuously without new cap highlights.
    stroke_contrast = contrast_attenuation*(gray-plain_gray)
    gray = plain_gray + stroke_contrast
    gray += 12*np.sin(coord * .035)
    tint = np.array([rng.uniform(.96, 1.05), rng.uniform(.95, 1.03), rng.uniform(.91, 1.02)], np.float32)
    rgb = gray[..., None] * tint
    # Patchy dark abrasion/oxidation, separate from the engraved text itself.
    stains = cv2.resize(rng.uniform(0, 1, (9, 13)).astype(np.float32), (width, height), interpolation=cv2.INTER_CUBIC)
    stain_strength = {'easy':6, 'medium':18, 'hard':32}[difficulty] * surface_factor
    rgb -= np.clip((stains-.57)*3, 0, 1)[..., None] * np.array([stain_strength*.55, stain_strength*.8, stain_strength])
    mask = cv2.GaussianBlur(plate_mask, (0, 0), 1.2)[..., None]
    shadow = np.clip(gray*.45, 15, 90)[..., None] * np.array([.95, 1., 1.03])
    cast_shadow = cv2.warpAffine(plate_mask, np.float32([[1, 0, 8], [0, 1, 12]]), (width, height))
    cast_shadow = cv2.GaussianBlur(cast_shadow, (0, 0), 3)[..., None]
    shadow *= 1-.4*cast_shadow
    rgb = rgb*mask + shadow*(1-mask)
    if metal_texture is not None:
        if metal_texture.shape != (height,width,3):
            raise ValueError('Metal texture must match scene dimensions')
        # The photograph supplies the actual surface. Transfer only the lighting
        # difference caused by engraving; no solid ink or synthetic background.
        rgb = metal_texture.astype(np.float32) + stroke_contrast[...,None]*tint
        if texture_part_contours:
            rgb = rgb*mask + metal_texture.astype(np.float32)*(.42-.12*cast_shadow)*(1-mask)
    blur = float(rng.uniform(.15, p['blur'] + .15))
    rgb = cv2.GaussianBlur(rgb.astype(np.float32), (0, 0), blur)
    rgb += rng.normal(0, p['noise'], rgb.shape)
    rgb = np.clip(rgb, 0, 255).astype(np.uint8)
    quality = int(rng.integers(65 if difficulty == 'hard' else 85, 101))
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format='JPEG', quality=quality)
    rgb = np.asarray(Image.open(io.BytesIO(buffer.getvalue())).convert('RGB'))
    result = (rgb, all_lines, block_metadata, dict(light=light.tolist(), blur_sigma=blur, jpeg_quality=quality,
                                               wear=wear, glyph_style=glyph_style, lighting_variation=lighting_variation,
                                               incomplete_prob=incomplete_prob, incomplete_strength=incomplete_strength,
                                               incomplete_min_opacity=incomplete_min_opacity,
                                               incomplete_rendering='surface-contrast-blend', relief_type='recessed',
                                               background='metal_photo' if metal_texture is not None else 'procedural',
                                               part_contours_visible=metal_texture is None or texture_part_contours,
                                               scratch_count=scratch_count, pit_count=pit_count), part_ids)
    return (*result, contrast_attenuation) if return_opacity else result


def highpass(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    difference = gray - cv2.GaussianBlur(gray, (0, 0), 5)
    # Percentile clipping flattened the strongest stroke edges to black/white,
    # hiding gradual contrast loss. Preserve the complete tonal range here.
    lo, hi = float(difference.min()), float(difference.max())
    return np.clip((difference-lo)*255/max(float(hi-lo), 1e-6), 0, 255).astype(np.uint8)


def crop_line(rgb, points):
    q = np.asarray(points, np.float32)
    w = max(2, round(max(np.linalg.norm(q[1]-q[0]), np.linalg.norm(q[2]-q[3]))))
    h = max(2, round(max(np.linalg.norm(q[3]-q[0]), np.linalg.norm(q[2]-q[1]))))
    matrix = cv2.getPerspectiveTransform(q, np.float32([[0,0], [w-1,0], [w-1,h-1], [0,h-1]]))
    return cv2.warpPerspective(rgb, matrix, (w, h))


def load_custom(path):
    if path is None:
        return None
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, list) or not data:
        raise ValueError('--texts-file must be a JSON list of nonempty lists of strings')
    for block in data:
        if not isinstance(block, list) or not 1 <= len(block) <= 5:
            raise ValueError('Each block must contain 1..5 lines')
        for line in block:
            if not isinstance(line, str) or not line.strip() or len(line) > 40 or any(c in line for c in '\t\r\n'):
                raise ValueError('Lines must be nonempty strings, at most 40 characters, without tabs/newlines')
            if line == '###':
                raise ValueError('### is reserved as the Paddle ignore label')
    return data


def preview(output, examples):
    font_path = next((p for p in [Path('C:/Windows/Fonts/arial.ttf'), Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')] if p.exists()), None)
    font = ImageFont.truetype(str(font_path), 17) if font_path else ImageFont.load_default()
    sheet = Image.new('RGB', (1000, len(examples)*300), 'white')
    draw = ImageDraw.Draw(sheet)
    for row, (rgb, record) in enumerate(examples):
        for col, image in enumerate([rgb, highpass(rgb)]):
            picture = Image.fromarray(image).convert('RGB')
            picture.thumbnail((490, 230))
            sheet.paste(picture, (col*500+(500-picture.width)//2, row*300+30))
        angles = ', '.join(f"{b.get('angle_deg', 0):.0f}deg" for b in record['blocks'])
        draw.text((10, row*300+3), f"{record['id']} | {record['difficulty']} | {angles} | original / high-pass", fill='black', font=font)
        label = '  ||  '.join(' / '.join(b['lines']) for b in record['blocks'])
        draw.text((10, row*300+270), label[:95], fill='black', font=font)
    sheet.save(output/'preview.jpg', quality=94)


def main():
    cv2.setNumThreads(1)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=Path('output/synthetic_stamps'))
    parser.add_argument('--count', type=int, default=100, help='Number of base scenes, not number of crops')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--width', type=int, default=960)
    parser.add_argument('--height', type=int, default=640)
    parser.add_argument('--blocks', type=int, choices=[1, 2], default=1)
    parser.add_argument('--difficulty', choices=['mixed', *LEVELS], default='mixed')
    parser.add_argument('--glyph-style', choices=['subtle', 'damaged'], default='subtle', help='Preserve strokes or explicitly enable contour damage')
    parser.add_argument('--wear', type=float, default=.6, help='Depth variation in subtle mode; damage strength in damaged mode, 0..2.5')
    parser.add_argument('--lighting-variation', type=float, default=.35, help='Slow spatial illumination variation, 0..1')
    parser.add_argument('--incomplete-prob', type=float, default=.18, help='Probability of a small incomplete impression per non-space character, 0..1')
    parser.add_argument('--incomplete-strength', type=float, default=1., help='Peak contrast reduction of a smooth extended fade, 0..1')
    parser.add_argument('--incomplete-min-opacity', type=float, default=.15, help='Retained stroke contrast at weakest spots, (0,1]; default .15')
    angle_group = parser.add_mutually_exclusive_group()
    angle_group.add_argument('--rotation', choices=['small', 'right-angle', 'free', 'mixed'], default='mixed')
    angle_group.add_argument('--angle', type=float, help='Fixed part rotation in degrees, e.g. 90')
    parser.add_argument('--angle-jitter', type=float, default=0., help='Jitter around cardinal rotations, 0..15 degrees')
    parser.add_argument('--part-shape', choices=['mixed', 'round', 'rectangle', 'irregular'], default='mixed')
    parser.add_argument('--font', action='append', help='Sans-serif Cyrillic TTF/OTF file; checked via OS/2 metadata; repeatable')
    parser.add_argument('--texts-file', type=Path, help='JSON list of marking blocks; each block is a list of lines')
    parser.add_argument('--field-specs', type=Path, help='Semantic spans and article-based splits keyed by text fingerprint')
    default_textures = Path(__file__).resolve().parents[1]/'data/metal_textures/manifest.json'
    parser.add_argument('--texture-manifest',type=Path,default=default_textures if default_textures.exists() else None,
                        help='Manifest of real metal backgrounds, partitioned by source file')
    parser.add_argument('--procedural-background',action='store_true',help='Use the original procedural surface only')
    parser.add_argument('--texture-part-contours',action='store_true',help='Add synthetic part outlines to photo textures')
    parser.add_argument('--paired-highpass', action='store_true', help='Save aligned high-pass images and crops in the same split')
    parser.add_argument('--image-format',choices=['png','jpg'],default='png',help='Full scene format; recognition crops remain lossless PNG')
    parser.add_argument('--resume',action='store_true',help='Reuse complete scene records and rebuild interrupted labels')
    args = parser.parse_args()
    if args.count < 1 or args.width < 480 or args.height < 320 or args.seed < 0:
        parser.error('count >= 1, width >= 480, height >= 320 and seed >= 0 required')
    if not np.isfinite(args.wear) or not 0 <= args.wear <= 2.5 or not np.isfinite(args.angle_jitter) or not 0 <= args.angle_jitter <= 15:
        parser.error('wear must be 0..2.5 and angle-jitter 0..15; finite numbers required')
    if args.angle is not None and not np.isfinite(args.angle):
        parser.error('angle must be finite')
    if not np.isfinite(args.lighting_variation) or not 0 <= args.lighting_variation <= 1:
        parser.error('lighting-variation must be finite and 0..1')
    if not all(np.isfinite(v) and 0 <= v <= 1 for v in [args.incomplete_prob, args.incomplete_strength]):
        parser.error('incomplete-prob and incomplete-strength must be finite and 0..1')
    if not np.isfinite(args.incomplete_min_opacity) or not 0 < args.incomplete_min_opacity <= 1:
        parser.error('incomplete-min-opacity must be finite and in (0,1]')
    custom = load_custom(args.texts_file)
    field_specs = json.loads(args.field_specs.read_text(encoding='utf-8')) if args.field_specs else {}
    def chosen_split(lines):
        return field_specs[fingerprint(lines)]['split'] if field_specs else split_for(lines)
    required = set(''.join(line for block in custom for line in block)) if custom else set(ALPHABET)
    fonts = find_fonts(args.font, required)
    textures = None
    if args.texture_manifest and not args.procedural_background:
        from metal_backgrounds import MetalBackgrounds
        textures = MetalBackgrounds(args.texture_manifest)
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()) and not args.resume:
        parser.error(f'Output must be empty or new; refusing to overwrite {out}')
    out.mkdir(parents=True, exist_ok=True)
    cached = {}
    if args.resume:
        backup = out/'manifest.before_resume.jsonl'
        current = out/'manifest.jsonl'
        if current.exists() and not backup.exists():
            shutil.copy2(current,backup)
        for path in [backup,current]:
            if not path.exists():continue
            rows=path.read_text(encoding='utf-8').splitlines()
            for n,row in enumerate(rows):
                try:r=json.loads(row)
                except json.JSONDecodeError:
                    if n==len(rows)-1:continue
                    raise
                index=int(r['id']);assert r['seed']==[args.seed,index]
                paths=[r['part_mask'],r['opacity_mask'],*r['variants'].values()]
                paths += [f"crops/{r['id']}_{i:02d}_{v}.png" for v in r['variants'] for i in range(len(r['lines']))]
                if all((out/p).is_file() and (out/p).stat().st_size>0 for p in paths):cached[index]=r
        print(f'Resuming {len(cached)} completed scenes',flush=True)
    for folder in ['images', 'crops', 'overlays', 'masks', 'det', 'rec']:
        (out/folder).mkdir(exist_ok=args.resume)
    counts, characters = Counter(), Counter()
    incomplete_character_count = 0
    split_characters = {s:Counter() for s in ['train', 'val', 'test']}
    handles = {(task, split): (out/task/f'{split}.txt').open('w', encoding='utf-8', newline='\n')
               for task in ['det', 'rec'] for split in ['train', 'val', 'test']}
    examples = []
    try:
        with (out/'manifest.jsonl').open('w', encoding='utf-8', newline='\n') as manifest:
            for index in range(args.count):
                if index in cached:
                    record=cached[index];split=record['split'];lines=record['lines'];identifier=record['id']
                    labels=[dict(transcription=a['text'],points=a['points']) for a in lines]
                    for variant,path in record['variants'].items():
                        handles['det',split].write(path+'\t'+json.dumps(labels,ensure_ascii=False)+'\n')
                        for i,a in enumerate(lines):
                            handles['rec',split].write(f'crops/{identifier}_{i:02d}_{variant}.png\t'+a['text']+'\n')
                            counts[f'rec_{split}']+=1
                        counts[f'det_{split}']+=1
                    counts[f'scenes_{split}']+=1
                    for a in lines:
                        characters.update(a['text']);split_characters[split].update(a['text'])
                        incomplete_character_count+=len(a['incomplete_characters'])
                    manifest.write(json.dumps(record,ensure_ascii=False)+'\n')
                    if len(examples)<6:
                        with Image.open(out/record['variants']['original']) as im:examples.append((np.asarray(im.convert('RGB')).copy(),record))
                    continue
                rng = np.random.default_rng(np.random.SeedSequence([args.seed, index]))
                first = custom[int(rng.integers(len(custom)))] if custom else random_lines(rng)
                split = chosen_split(first)
                blocks = [first]
                if args.blocks == 2:
                    if custom:
                        pool = [b for b in custom if chosen_split(b) == split]
                        blocks.append(pool[int(rng.integers(len(pool)))])
                    else:
                        while True:
                            second = random_lines(rng)
                            if split_for(second) == split:
                                blocks.append(second)
                                break
                difficulty = list(LEVELS)[index % 3] if args.difficulty == 'mixed' else args.difficulty
                texture, texture_record = None, None
                if textures:
                    texture, texture_record = textures.sample(split,
                        np.random.default_rng(np.random.SeedSequence([args.seed,index,9182])),args.width,args.height)
                rgb, lines, block_metadata, render, part_ids, opacity = scene(blocks, fonts, rng, difficulty, args.width, args.height,
                                                                    wear=args.wear, rotation=args.rotation, fixed_angle=args.angle,
                                                                    angle_jitter=args.angle_jitter, part_shape=args.part_shape,
                                                                    glyph_style=args.glyph_style, lighting_variation=args.lighting_variation,
                                                                    incomplete_prob=args.incomplete_prob, incomplete_strength=args.incomplete_strength,
                                                                    incomplete_min_opacity=args.incomplete_min_opacity,
                                                                    metal_texture=texture,texture_part_contours=args.texture_part_contours,
                                                                    return_opacity=True, field_specs=field_specs)
                render['metal_texture'] = texture_record
                identifier = f'{index:06d}'
                mask_path = f'masks/{identifier}_parts.png'
                Image.fromarray(part_ids).save(out/mask_path)
                opacity_path = f'masks/{identifier}_opacity.png'
                Image.fromarray(np.round(np.clip(opacity,0,1)*255).astype(np.uint8)).save(out/opacity_path)
                record = dict(id=identifier, seed=[args.seed, index], split=split, difficulty=difficulty,
                              blocks=block_metadata, lines=lines, render=render, part_mask=mask_path,
                              opacity_mask=opacity_path, variants={})
                variants = {'original': rgb}
                if args.paired_highpass:
                    variants['highpass'] = highpass(rgb)
                labels = [dict(transcription=a['text'], points=a['points']) for a in lines]
                for variant, pixels in variants.items():
                    image_path = f'images/{identifier}_{variant}.{args.image_format}'
                    Image.fromarray(pixels).save(out/image_path,**({'quality':95} if args.image_format=='jpg' else {}))
                    record['variants'][variant] = image_path
                    handles['det', split].write(image_path+'\t'+json.dumps(labels, ensure_ascii=False)+'\n')
                    for line_id, annotation in enumerate(lines):
                        path = f'crops/{identifier}_{line_id:02d}_{variant}.png'
                        Image.fromarray(crop_line(pixels, annotation['points'])).save(out/path)
                        handles['rec', split].write(path+'\t'+annotation['text']+'\n')
                        counts[f'rec_{split}'] += 1
                    counts[f'det_{split}'] += 1
                counts[f'scenes_{split}'] += 1
                for annotation in lines:
                    characters.update(annotation['text'])
                    split_characters[split].update(annotation['text'])
                    incomplete_character_count += len(annotation['incomplete_characters'])
                manifest.write(json.dumps(record, ensure_ascii=False)+'\n')
                if len(examples) < 6:
                    examples.append((rgb, record))
                    overlay = Image.fromarray(rgb)
                    draw = ImageDraw.Draw(overlay)
                    for block in block_metadata:
                        contour = [tuple(p) for p in block['part_contour']]
                        draw.line(contour+[contour[0]], fill='cyan', width=2)
                    for annotation in lines:
                        q = [tuple(p) for p in annotation['points']]
                        draw.line(q+[q[0]], fill='red', width=2)
                    overlay.save(out/'overlays'/f'{identifier}.png')
                if (index+1) % 10 == 0 or index+1 == args.count:
                    print(f'{index+1}/{args.count} scenes', flush=True)
    finally:
        for handle in handles.values():
            handle.close()
    charset = sorted(set(characters) | (set(ALPHABET) if not custom else set()))
    (out/'dict.txt').write_text('\n'.join(c for c in charset if c != ' ')+'\n', encoding='utf-8')
    stats = dict(generator='procedural height-map v9', arguments={k:str(v) if isinstance(v, Path) else v for k,v in vars(args).items()},
                 versions=dict(python=platform.python_version(),numpy=np.__version__,opencv=cv2.__version__,pillow=PIL.__version__,fonttools=fontTools.__version__),
                 counts=dict(counts), character_counts=dict(characters),
                 incomplete_character_count=incomplete_character_count,
                 character_counts_by_split={s:dict(c) for s,c in split_characters.items()},
                 dictionary_characters_missing_in_train=[c for c in charset if c != ' ' and not split_characters['train'][c]],
                 font_policy='sans_serif_only',
                 texture_sources=textures.entries if textures else [],
                 fonts=[dict(path=str(p), sha256=hashlib.sha256(p.read_bytes()).hexdigest()) for p in fonts],
                 split_policy='80/10/10 hash of full block text; all blocks in a scene share split; paired variants never cross splits',
                 limitations=['Approximate height-map shading, not calibrated physical simulation',
                              'Generic fonts differ from factory punches; no measured real-image improvement',
                              'Hard examples may be unreadable; latent text is retained, not a readability annotation',
                              'Synthetic validation/test are diagnostics; factory quality needs an independent real test set',
                              'Template field meanings are unconfirmed; no database identifiers are inferred'])
    (out/'dataset.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    preview(out, examples)
    print(json.dumps(counts, ensure_ascii=False, indent=2))
    print(f'Saved {out}')
    for split in ['train', 'val', 'test']:
        if counts[f'scenes_{split}'] == 0:
            print(f'Note: {split} is empty. Add more distinct text blocks/count; no independent test examples can be made from one label.')
    if stats['dictionary_characters_missing_in_train']:
        print('Characters not yet represented in train: '+''.join(stats['dictionary_characters_missing_in_train']))


if __name__ == '__main__':
    main()
