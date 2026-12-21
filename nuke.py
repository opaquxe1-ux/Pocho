"""P nuke <country>: a cartoon mushroom-cloud GIF (drawn with Pillow, no Discord code).
Only real country names are accepted, so the joke can't be aimed at a person or a server."""
import io
import math
import random
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter

_NAMES = """Afghanistan|Albania|Algeria|Andorra|Angola|Antigua and Barbuda|Argentina|Armenia|Australia|Austria|Azerbaijan|Bahamas|Bahrain
|Bangladesh|Barbados|Belarus|Belgium|Belize|Benin|Bhutan|Bolivia|Bosnia and Herzegovina|Botswana|Brazil|Brunei|Bulgaria|Burkina Faso|Burundi
|Cabo Verde|Cambodia|Cameroon|Canada|Central African Republic|Chad|Chile|China|Colombia|Comoros|Congo|Costa Rica|Croatia|Cuba|Cyprus
|Czechia|Denmark|Djibouti|Dominica|Dominican Republic|DR Congo|Ecuador|Egypt|El Salvador|Equatorial Guinea|Eritrea|Estonia|Eswatini|Ethiopia
|Fiji|Finland|France|Gabon|Gambia|Georgia|Germany|Ghana|Greece|Grenada|Guatemala|Guinea|Guinea-Bissau|Guyana|Haiti|Honduras|Hungary
|Iceland|India|Indonesia|Iran|Iraq|Ireland|Israel|Italy|Ivory Coast|Jamaica|Japan|Jordan|Kazakhstan|Kenya|Kiribati|Kosovo|Kuwait|Kyrgyzstan
|Laos|Latvia|Lebanon|Lesotho|Liberia|Libya|Liechtenstein|Lithuania|Luxembourg|Madagascar|Malawi|Malaysia|Maldives|Mali|Malta|Marshall Islands
|Mauritania|Mauritius|Mexico|Micronesia|Moldova|Monaco|Mongolia|Montenegro|Morocco|Mozambique|Myanmar|Namibia|Nauru|Nepal|Netherlands|New Zealand
|Nicaragua|Niger|Nigeria|North Korea|North Macedonia|Norway|Oman|Pakistan|Palau|Palestine|Panama|Papua New Guinea|Paraguay|Peru|Philippines|Poland
|Portugal|Qatar|Romania|Russia|Rwanda|Saint Kitts and Nevis|Saint Lucia|Saint Vincent and the Grenadines|Samoa|San Marino|Sao Tome and Principe
|Saudi Arabia|Senegal|Serbia|Seychelles|Sierra Leone|Singapore|Slovakia|Slovenia|Solomon Islands|Somalia|South Africa|South Korea|South Sudan|Spain
|Sri Lanka|Sudan|Suriname|Sweden|Switzerland|Syria|Taiwan|Tajikistan|Tanzania|Thailand|Timor-Leste|Togo|Tonga|Trinidad and Tobago|Tunisia|Turkey
|Turkmenistan|Tuvalu|Uganda|Ukraine|United Arab Emirates|United Kingdom|United States|Uruguay|Uzbekistan|Vanuatu|Vatican City|Venezuela|Vietnam
|Yemen|Zambia|Zimbabwe|Greenland|Antarctica""".replace("\n", "")
COUNTRIES = {n.lower(): n for n in _NAMES.split("|")}
ALIASES = {
    "usa": "United States", "us": "United States", "america": "United States", "united states of america": "United States",
    "uk": "United Kingdom", "britain": "United Kingdom", "great britain": "United Kingdom", "england": "United Kingdom",
    "scotland": "United Kingdom", "wales": "United Kingdom", "uae": "United Arab Emirates", "emirates": "United Arab Emirates",
    "holland": "Netherlands", "czech republic": "Czechia", "burma": "Myanmar", "cote d'ivoire": "Ivory Coast", "swaziland": "Eswatini",
    "republic of the congo": "Congo", "democratic republic of the congo": "DR Congo", "drc": "DR Congo", "korea": "South Korea",
    "east timor": "Timor-Leste", "cape verde": "Cabo Verde", "turkiye": "Turkey", "türkiye": "Turkey", "macedonia": "North Macedonia",
    "vatican": "Vatican City", "the gambia": "Gambia", "the bahamas": "Bahamas", "pak": "Pakistan",
}


def find_country(text: str) -> Optional[str]:
    """The proper name of a country (or a well-known short name like 'usa'), or None."""
    key = " ".join((text or "").lower().replace("_", " ").split())
    if key.startswith("the ") and key[4:] in COUNTRIES:
        key = key[4:]
    if key in COUNTRIES:
        return COUNTRIES[key]
    return ALIASES.get(key)


W, H = 360, 240
GROUND = 190
FRAMES = 44
SS = 2   # drawn at double size, then shrunk, so the shapes have smooth edges


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _skyline() -> list:
    """The buildings as (x, width, height, seed), the same in every frame."""
    rng = random.Random(4)
    out, x = [], 0
    while x < W:
        bw, bh = rng.randrange(14, 34), rng.randrange(14, 56)
        out.append((x, bw, bh, rng.randrange(10 ** 6)))
        x += bw + rng.randrange(0, 6)
    return out


SKYLINE = _skyline()
CX = W // 2


def _sky(flash: float, glow: float, wave: float = 0.0) -> Image.Image:
    """The scene. `wave` is how far the blast wave has travelled; buildings it has reached are vaporised."""
    img = Image.new("RGB", (W * SS, H * SS))
    d = ImageDraw.Draw(img)
    top, bottom = (10, 12, 38), (52, 36, 70)
    bottom = _lerp(bottom, (230, 120, 40), glow * 0.6)
    for y in range(GROUND * SS):
        d.line([(0, y), (W * SS, y)], fill=_lerp(top, bottom, y / (GROUND * SS)))
    d.rectangle((0, GROUND * SS, W * SS, H * SS), fill=_lerp((22, 20, 28), (90, 50, 30), glow * 0.7))
    rng = random.Random(5)
    for _ in range(40):
        px, py = rng.randrange(W * SS), rng.randrange(int(GROUND * SS * 0.6))
        d.point((px, py), fill=_lerp((200, 200, 230), bottom, glow))
    for x, bw, bh, seed in SKYLINE:
        centre = x + bw / 2
        reach = abs(centre - CX) - wave          # < 0 once the wave has passed the building
        wr = random.Random(seed)
        if reach < -22:                          # long gone: a glowing patch of rubble
            rub = 3 + wr.randrange(3)
            d.rectangle((x * SS, (GROUND - rub) * SS, (x + bw) * SS, GROUND * SS), fill=_lerp((40, 22, 18), (200, 80, 30), 0.5 + 0.4 * wr.random()))
            continue
        crumble = 0.0 if reach >= 0 else (-reach) / 22.0       # 0..1 while the wave is on it
        h = int(bh * (1 - crumble))
        col = _lerp((14, 14, 22), (40, 22, 18), glow)
        if crumble > 0:
            col = _lerp(col, (255, 170, 70), min(1.0, crumble * 1.3))   # glows white-hot as it melts away
        d.rectangle((x * SS, (GROUND - h) * SS, (x + bw) * SS, GROUND * SS), fill=col)
        if crumble == 0 and flash < 0.5:
            for wy in range(GROUND - bh + 6, GROUND - 4, 9):
                for wx in range(x + 4, x + bw - 4, 8):
                    if wr.random() < 0.35:
                        d.rectangle((wx * SS, wy * SS, (wx + 3) * SS, (wy + 4) * SS), fill=(230, 200, 110))
        elif crumble > 0:                        # flying debris and sparks
            for _ in range(7):
                px = x + wr.random() * bw + (wr.random() - 0.5) * 18 * crumble
                py = GROUND - wr.random() * bh - 30 * crumble * wr.random()
                d.rectangle((px * SS, py * SS, (px + 2) * SS, (py + 2) * SS), fill=(255, 210, 120))
    return img


def _blob(d, cx, cy, r, color):
    d.ellipse(((cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS), fill=color)


def _frame(i: int) -> Image.Image:
    t = i / (FRAMES - 1)
    flash = max(0.0, 1 - abs(i - 6) / 3.5) if 3 <= i <= 9 else 0.0
    glow = min(1.0, max(0.0, (i - 4) / 8)) * (1 - max(0.0, (t - 0.8) / 0.2) * 0.8)
    g = max(0.0, (i - 5) / (FRAMES - 6))
    wave = g * 300     # a bit faster than the drawn ring so the buildings go as it reaches them
    img = _sky(flash, glow, wave if i >= 5 else 0.0)
    d = ImageDraw.Draw(img, "RGBA")
    cx = W // 2
    g = max(0.0, (i - 5) / (FRAMES - 6))                       # growth 0..1 after the flash
    if i >= 5:
        k = min(1.0, g * 1.6)
        # shockwave ring along the ground
        ring = wave
        a = int(200 * max(0.0, 1 - g * 1.1))
        d.ellipse(((cx - ring) * SS, (GROUND - ring * 0.12) * SS, (cx + ring) * SS, (GROUND + ring * 0.12) * SS),
                  outline=(255, 235, 200, a), width=3 * SS)
        # fireball at the base, cooling into smoke
        base_r = 14 + 26 * min(1.0, g * 3)
        hot = _lerp((255, 240, 160), (230, 90, 30), min(1.0, g * 2.2))
        fire_a = int(235 * max(0.0, 1 - max(0.0, g - 0.25) * 1.7))
        _blob(d, cx, GROUND - base_r * 0.5, base_r * (1.2 - 0.5 * min(1.0, g * 1.5)), hot + (fire_a,))
        # stem
        stem_h = 118 * k
        sw = 9 + 9 * k
        smoke = _lerp((240, 150, 60), (120, 100, 95), min(1.0, g * 1.8))
        d.rectangle(((cx - sw) * SS, min(GROUND - stem_h, GROUND - 8) * SS, (cx + sw) * SS, (GROUND - 6) * SS), fill=smoke + (235,))
        # cap: a ring of puffs around the top, growing
        top_y = GROUND - stem_h - 8
        cap = 18 + 40 * k
        puffs = [(-1.0, 0.25), (-0.6, -0.15), (-0.2, -0.35), (0.2, -0.35), (0.6, -0.15), (1.0, 0.25), (0, 0)]
        for ox, oy in puffs:
            c = _lerp((255, 190, 90), (150, 120, 110), min(1.0, g * 1.5 + abs(ox) * 0.2))
            _blob(d, cx + ox * cap, top_y + oy * cap * 0.9, cap * 0.55, c + (240,))
        # a lighter core on top of the cap
        _blob(d, cx, top_y - cap * 0.22, cap * 0.38, _lerp((255, 240, 190), (190, 160, 140), min(1.0, g * 1.5)) + (200,))
        # a skirt of dust at the ground
        dust = 30 + 120 * min(1.0, g * 1.3)
        d.ellipse(((cx - dust) * SS, (GROUND - 14) * SS, (cx + dust) * SS, (GROUND + 8) * SS), fill=(110, 80, 60, 150))
    if flash > 0:
        d.rectangle((0, 0, W * SS, H * SS), fill=(255, 255, 240, int(255 * flash)))
    if i > FRAMES - 6:   # fade out so the loop restarts calmly
        d.rectangle((0, 0, W * SS, H * SS), fill=(8, 8, 14, int(255 * (i - (FRAMES - 6)) / 5)))
    shake = int(3 * max(0.0, 1 - abs(i - 9) / 5)) if 7 <= i <= 14 else 0
    out = img.resize((W, H), Image.LANCZOS)
    if shake:
        out = out.transform(out.size, Image.AFFINE, (1, 0, random.Random(i).randint(-shake, shake), 0, 1, random.Random(i + 99).randint(-shake, shake)))
    return out


_cache: Optional[bytes] = None


def render_gif() -> bytes:
    """The animation, drawn once and then remembered (it's the same for every country)."""
    global _cache
    if _cache is None:
        frames = [_frame(i) for i in range(FRAMES)]
        durations = [140] * 3 + [60] * 8 + [90] * (FRAMES - 11 - 1) + [1200]
        picks = [frames[k] for k in (0, 6, 7, 9, 12, 18, 26, 34, 41)]   # one palette that suits the whole animation (white flash included)
        mosaic = Image.new('RGB', (W * len(picks), H))
        for n, f in enumerate(picks):
            mosaic.paste(f, (n * W, 0))
        pal = mosaic.quantize(colors=200, method=Image.MEDIANCUT)
        shots = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
        buf = io.BytesIO()
        shots[0].save(buf, "GIF", save_all=True, append_images=shots[1:], duration=durations, loop=0, disposal=1)
        _cache = buf.getvalue()
    return _cache
