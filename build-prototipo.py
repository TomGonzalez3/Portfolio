#!/usr/bin/env python3
"""Assemble the five v3 artboards into one clickable prototype page.

Each .dc.html artboard is self-contained and reuses class names (.pop, .wig,
.book) and keyframe names across files, so everything gets scoped to its own
scene id before being merged.
"""
import io
import json
import re
import sys

SCENES = [
    # id, source file, human label
    ("aula",       "AulaV3.dc.html",       "El aula"),
    ("pizarron",   "PizarronV3.dc.html",   "Pizarrón"),
    ("escritorio", "EscritorioV3.dc.html", "Escritorio"),
    ("estante",    "EstanteV3.dc.html",    "Estante"),
    ("casilleros", "CasillerosV3.dc.html", "Casilleros"),
    ("caballete",  "CaballeteV3.dc.html",  "Caballete"),
    ("patio",      "PatioV3.dc.html",      "El patio"),
    ("mochila",    "MochilaV3.dc.html",    "La mochila"),
]

# object bounds in the 1280x800 aula, used for the camera push-in and hit areas
# x values carry the +160 the aula content was shifted by when the canvas went
# from 1280 to 1600 wide; y is untouched because only the width changed.
TARGETS = {
    "pizarron":   dict(x=486,  y=240, w=466, h=262, ink="#ffcf2d"),
    "escritorio": dict(x=542,  y=520, w=404, h=150, ink="#1b4fd8"),
    "estante":    dict(x=1022, y=234, w=352, h=292, ink="#0aa85f"),
    "casilleros": dict(x=216,  y=246, w=225, h=416, ink="#ff3d8b"),
    "caballete":  dict(x=1076, y=584, w=220, h=140, ink="#ff6b2c"),
    "patio":      dict(x=17,   y=250, w=198, h=180, ink="#8fc7f0"),
    "mochila":    dict(x=1388, y=175, w=194, h=247, ink="#ff3d8b"),
}

# the drawn "volver al aula" chip in each panel, turned into a real hit area
BACK_ZONES = {
    "pizarron":   dict(x=48,  y=46,  w=232, h=60),
    "escritorio": dict(x=48,  y=696, w=232, h=62),
    "estante":    dict(x=48,  y=36,  w=232, h=60),
    "casilleros": dict(x=46,  y=712, w=232, h=64),
    "caballete":  dict(x=48,  y=716, w=232, h=62),
    "patio":      dict(x=990, y=716, w=250, h=62),
    "mochila":    dict(x=48,  y=712, w=250, h=62),
}

# What each scene's ground looks like, so the viewport-wide backdrop can carry
# the wall and floor past the edges of the fixed 1280x800 artboard.
# floor_y is in artboard coordinates; None means the scene has no floor band.
GROUNDS = {
    "aula": dict(
        bg="#f7f1df", floor="#e6dcc2", floor_y=662,
        line="#17130f", line_opacity=0.18, line_w=2,
        vp=[800, 440], rake=240, bunting=True, plane=True),
    "pizarron":   dict(bg="#f7f1df"),
    "escritorio": dict(bg="#c98f4e",
                       grain=dict(color="#a8763f", opacity=0.55, w=3,
                                  ys=[70, 190, 320, 452, 580, 708], drop=9)),
    "estante":    dict(bg="#f7f1df"),
    "casilleros": dict(bg="#f7f1df", floor="#e6dcc2", floor_y=712,
                       line="#17130f", line_opacity=0.5, line_w=3,
                       vp=[800, -300], rake=320),
    "caballete":  dict(bg="#f7f1df", floor="#e6dcc2", floor_y=726,
                       line="#17130f", line_opacity=0.45, line_w=3,
                       vp=[780, 101], rake=380),
    "patio":      dict(bg="#f7f1df"),
    "mochila":    dict(bg="#f7f1df", floor="#e6dcc2", floor_y=700,
                       line="#17130f", line_opacity=0.4, line_w=3,
                       vp=[800, 120], rake=340),
}

# extra hit areas over the taped signpost labels floating in the aula
LABEL_ZONES = [
    ("pizarron",   dict(x=716,  y=182, w=234, h=52)),
    ("casilleros", dict(x=216,  y=182, w=210, h=52)),
    ("estante",    dict(x=1160, y=172, w=226, h=52)),
    ("escritorio", dict(x=540,  y=684, w=250, h=48)),
    ("caballete",  dict(x=1072, y=530, w=214, h=50)),
]


# ---------------------------------------------------------------------------
# Content.
#
# Every user-facing string on the site lives in contenido.json as an {en, es}
# pair. Nothing readable is typed into this file or left sitting in an artboard
# any more: an artboard is a drawing that happens to contain Spanish text, and
# localise() swaps that text for a tagged span the page can re-translate at
# runtime. English is primary, so the built HTML ships English and only turns
# Spanish when the reader asks for it.
#
# The substitution helpers fail the build loudly when a literal stops matching.
# That is the point: if someone edits an artboard and a string drifts, the
# alternative is quietly shipping a page that is half in the wrong language.
# ---------------------------------------------------------------------------

CONTENT = json.load(io.open("contenido.json", encoding="utf-8"))
I18N = {}


def reg(key, pair):
    """Record an {en, es} pair under `key`; hand back the English side."""
    if not isinstance(pair, dict):
        pair = {"en": pair, "es": pair}
    if "en" not in pair or "es" not in pair:
        raise SystemExit("contenido.json: %s is not an {en, es} pair" % key)
    I18N[key] = pair
    return pair["en"]


def tspan(key, pair, html=False):
    """English text, wrapped in the tag that lets the page re-translate it."""
    return '<span data-%s="%s">%s</span>' % ("th" if html else "t", key,
                                             reg(key, pair))


def _count(body, lit, want):
    n = body.count(lit)
    if n != want:
        raise SystemExit("localise: %r appears %d times, expected %d"
                         % (lit[:70], n, want))


def node(body, text, key, pair):
    """A whole text node: >text< keeps its delimiters, so attributes are safe."""
    lit = ">" + text + "<"
    _count(body, lit, 1)
    return body.replace(lit, ">" + tspan(key, pair) + "<", 1)


def node_all(body, text, key, pair):
    """Same string in several places, all saying the same thing."""
    lit = ">" + text + "<"
    if lit not in body:
        raise SystemExit("localise: %r never appears" % lit[:70])
    return body.replace(lit, ">" + tspan(key, pair) + "<")


def node_seq(body, text, items):
    """Same string in several places, each needing its own translation."""
    lit = ">" + text + "<"
    _count(body, lit, len(items))
    for key, pair in items:
        body = body.replace(lit, ">" + tspan(key, pair) + "<", 1)
    return body


def run(body, literal, key, pair):
    """A run of markup — text with inline tags in it — replaced wholesale."""
    _count(body, literal, 1)
    return body.replace(literal, tspan(key, pair, html=True), 1)


# --- the shelf ------------------------------------------------------------
# Which technology sits in which slot. The artboard fixes the spine sizes, so
# the long names get the tall spines and the short ones get the stubs.
OLD_WALL_NAME = (
    "<span class=\"ltr\" style=\"--lr: 3.0deg; animation-delay: 0.30s;\">T</span><span class=\"ltr\" style=\"--lr: -3.5deg; animation-delay: 0.24s;\">u</span><span style=\"display: inline-block; width: 0.26em;\"></span><span class=\"ltr\" style=\"--lr: -3.5deg; animation-delay: 0.14s;\">n</span><span class=\"ltr\" style=\"--lr: 3.0deg; animation-delay: 0.08s;\">o</span><span class=\"ltr\" style=\"--lr: -3.5deg; animation-delay: 0.14s;\">m</span><span class=\"ltr\" style=\"--lr: 3.0deg; animation-delay: 0.19s;\">b</span><span class=\"ltr\" style=\"--lr: -3.5deg; animation-delay: 0.24s;\">r</span><span class=\"ltr\" style=\"--lr: 3.0deg; animation-delay: 0.30s;\">e</span>")

SHELF_ORDER = ["python", "java", "web", "go", "cpp",
               "azure", "zerotrust", "vmware", "appgate", "aws",
               "sqlserver", "mysql", "playwright", "n8n"]

SPINE_RE = re.compile(r'<span class="bk" style="([^"]*)"\s*>([^<]*)</span>')


def fit_spine(css, name, height):
    """Shrink the label until the name fits the height it is rotated into."""
    m = re.search(r"font-size:\s*([0-9.]+)px", css)
    if not m:
        return css
    have = float(m.group(1))
    room = max(1.0, (height - 18) / (0.58 * max(1, len(name))))
    return css[:m.start()] + "font-size: %gpx" % min(have, room) + css[m.end():]


def relabel_books(body):
    """Point each spine at its technology and repaint it from contenido.json."""
    libros = CONTENT["estante"]["libros"]
    out, i, n = [], 0, 0
    while True:
        j = body.find('data-book="', i)
        if j == -1:
            break
        k0 = j + len('data-book="')
        k1 = body.index('"', k0)
        end = body.index("</button>", k1) + len("</button>")
        chunk = body[j:end]
        if n >= len(SHELF_ORDER):
            raise SystemExit("localise: more spines than SHELF_ORDER entries")
        key = SHELF_ORDER[n]
        b = libros[key]
        chunk = chunk[:k0 - j] + key + chunk[k1 - j:]

        hm = re.search(r"--h:\s*([0-9.]+)px", chunk)
        height = float(hm.group(1)) if hm else 110.0

        def face(m, b=b, height=height):
            css = m.group(1)
            css = re.sub(r"--bg:\s*[^;]+", "--bg: " + b["color"], css, count=1)
            if "--fg:" in css:
                css = re.sub(r"--fg:\s*[^;]+", "--fg: " + b["texto"], css, count=1)
            else:
                css = css.replace("--bg: " + b["color"] + ";",
                                  "--bg: %s; --fg: %s;" % (b["color"], b["texto"]), 1)
            css = fit_spine(css, b["nombre"], height)
            return '<span class="bk" style="%s">%s</span>' % (css, b["nombre"])

        new = SPINE_RE.sub(face, chunk, count=1)
        if new == chunk:
            raise SystemExit("localise: no spine face found for %s" % key)
        out.append(body[i:j])
        out.append(new)
        i, n = end, n + 1
    if n != len(SHELF_ORDER):
        raise SystemExit("localise: %d spines, %d technologies" % (n, len(SHELF_ORDER)))
    out.append(body[i:])
    return "".join(out)


def label_project_tags(body):
    """Fill each folder's chips with that project's real stack."""
    projs = CONTENT["escritorio"]["proyectos"]
    libros = CONTENT["estante"]["libros"]
    out, i = [], 0
    while True:
        j = body.find('data-project="', i)
        if j == -1:
            break
        k0 = j + len('data-project="')
        pkey = body[k0:body.index('"', k0)]
        end = body.index("</button>", k0) + len("</button>")
        chunk = body[j:end]
        stack = [libros[k]["nombre"] for k in projs[pkey]["libros"]]
        slot = [0]

        def chip(m, stack=stack, slot=slot):
            name = stack[slot[0]] if slot[0] < len(stack) else ""
            slot[0] += 1
            return m.group(1) + name + m.group(3)

        chunk = re.sub(r'(<span class="tag"[^>]*>)(tech)(</span>)', chip, chunk)
        out.append(body[i:j])
        out.append(chunk)
        i = end
    out.append(body[i:])
    return "".join(out)


GANCHO_RE = re.compile(
    r'(?:qu\u00e9 problema resuelve|qu\u00e9 decidiste y por qu\u00e9|uno chico pero tuyo)'
    r' <span style="border-bottom[^"]*"></span>')


def name_letters(name):
    """Set the name one letter at a time, tilts alternating and the entrance
    rippling outward from the middle of the word."""
    letters = list(name)
    mid = (len(letters) - 1) / 2.0
    out = []
    for i, ch in enumerate(letters):
        if ch == " ":
            out.append('<span style="display: inline-block; width: 0.26em;"></span>')
            continue
        tilt = "3.0deg" if i % 2 == 0 else "-3.5deg"
        delay = 0.08 + 0.055 * abs(i - mid)
        out.append('<span class="ltr" style="--lr: %s; animation-delay: %.2fs;">%s</span>'
                   % (tilt, delay, ch))
    return "".join(out)


def name_size(name):
    """82px fits about nine letters across the wall. Longer names step down,
    aimed a little under the 700px the block is given so nothing wraps."""
    solid = len(name.replace(" ", ""))
    return max(44, min(82, int(82 * 8.3 / max(8.3, solid))))


# --- the desk -------------------------------------------------------------
# Three slots, hand-placed so the folders read as dropped on a desk rather than
# laid out on a grid. Projects fill them in order and spill onto another page.
DESK_SLOTS = [
    dict(left=396,  top=148, w=274, h=372, rot="-5deg",  pad="22px 20px",
         tape='left: -18px; top: 24px; transform: rotate(-38deg);',
         name_px=27, extra="", shadow=""),
    dict(left=690,  top=118, w=288, h=392, rot="3deg",   pad="22px 20px",
         tape='right: -20px; top: 30px; transform: rotate(34deg);',
         name_px=29, extra=" idle",
         shadow=" box-shadow: 10px 14px 0 rgba(23,19,15,0.3);"),
    dict(left=1000, top=168, w=240, h=356, rot="-3deg",  pad="20px 18px",
         tape='left: 50%; top: -12px; margin-left: -31px; transform: rotate(-6deg);',
         name_px=25, extra="", shadow=""),
]

# One sketch per slot. They are deliberately generic - a layout, a flow, a graph
# - so they keep reading as "a project" whichever project lands on them.
DESK_THUMBS = [
    '''<svg viewBox="0 0 230 108" width="100%" height="104" fill="none" stroke="#1b4fd8" stroke-width="3" stroke-linecap="round">
          <rect x="6" y="8" width="218" height="92" rx="5"/>
          <path d="M6 32 L224 32 M66 32 L66 100"/>
          <path d="M20 50 L52 50 M20 64 L44 64"/>
          <rect x="84" y="48" width="58" height="38" rx="4" stroke="#ff6b2c"/>
          <rect x="156" y="48" width="52" height="38" rx="4" stroke="#0aa85f"/>
        </svg>''',
    '''<svg viewBox="0 0 244 112" width="100%" height="106" fill="none" stroke="#0aa85f" stroke-width="3" stroke-linecap="round">
          <rect x="8" y="34" width="62" height="44" rx="6"/>
          <rect x="92" y="12" width="62" height="40" rx="6" stroke="#ff6b2c"/>
          <rect x="92" y="62" width="62" height="40" rx="6" stroke="#1b4fd8"/>
          <rect x="176" y="34" width="60" height="44" rx="6" stroke="#ff3d8b"/>
          <path d="M70 56 L92 34 M70 56 L92 82 M154 32 L176 50 M154 82 L176 62" stroke="#17130f"/>
        </svg>''',
    '''<svg viewBox="0 0 200 104" width="100%" height="100" fill="none" stroke="#ff6b2c" stroke-width="3" stroke-linecap="round">
          <circle cx="48" cy="52" r="26"/>
          <circle cx="126" cy="28" r="16"/>
          <circle cx="138" cy="80" r="19"/>
          <path d="M74 52 L110 52 M132 44 L128 62 M146 66 L178 46" stroke="#17130f"/>
          <circle cx="184" cy="42" r="9" fill="#ffcf2d" stroke="#17130f"/>
        </svg>''',
]

TAG_INKS = [("#ffcf2d", "#17130f"), ("#8fc7f0", "#17130f"), ("#ff6b2c", "#f7f1df"),
            ("#0aa85f", "#f7f1df"), ("#1b4fd8", "#f7f1df"), ("#f7f1df", "#17130f")]


def desk_folder(pk, p, slot, delay, libros, e):
    """One folder, filled from one project."""
    tags = ""
    for i, bk in enumerate(p["libros"][:4]):
        bg, fg = TAG_INKS[i % len(TAG_INKS)]
        tags += ('\n          <span class="tag" style="background: %s; color: %s;">%s</span>'
                 % (bg, fg, libros[bk]["nombre"]))

    badge = ""
    sigla = ('<span style="font-family: \'Shantell Sans\', cursive; font-weight: 700; '
             'font-size: 15px; color: #ff3d8b;">%s</span>'
             % tspan("escritorio.%s.sigla" % pk, p["sigla"]))
    if p.get("destacado"):
        badge = ('<span style="display: inline-block; transform: rotate(6deg); '
                 'background: #ff3d8b; color: #f7f1df; border: 2px solid #17130f; '
                 'padding: 1px 8px; font-family: \'Shantell Sans\', cursive; '
                 'font-size: 12px; font-weight: 700;">%s</span>'
                 % tspan("escritorio.mejor", e["mejor"]))
        sigla = ('<span style="display: flex; align-items: center; '
                 'justify-content: space-between;">%s%s</span>' % (sigla, badge))

    return (
        '  <button class="paper" data-project="%(pk)s" style="left: %(left)spx; top: %(top)spx; '
        'width: %(w)spx; height: %(h)spx; animation-delay: %(delay).2fs;">\n'
        '    <span class="fl%(extra)s">\n'
        '      <span class="pg" style="--r: %(rot)s; padding: %(pad)s;%(shadow)s">\n'
        '        <span class="tape" style="%(tape)s"></span>\n'
        '        %(sigla)s\n'
        '        <span style="font-family: Caprasimo, cursive; font-size: %(name_px)spx; '
        'line-height: 1;">%(name)s</span>\n'
        '        <span style="font-family: \'Shantell Sans\', cursive; font-size: 14px; '
        'line-height: 1.5;">%(hook)s</span>\n'
        '        %(thumb)s\n'
        '        <span style="display: flex; flex-wrap: wrap; gap: 5px; margin-top: auto; '
        'align-items: center;">%(tags)s\n'
        '          <span class="goto" style="margin-left: auto;">%(open)s</span>\n'
        '        </span>\n'
        '      </span>\n'
        '    </span>\n'
        '  </button>' % dict(
            pk=pk, delay=delay, sigla=sigla, tags=tags,
            name=tspan("escritorio.%s.nombre" % pk, p["nombre"]),
            hook=tspan("escritorio.%s.gancho" % pk, p["gancho"]),
            open=tspan("escritorio.abrir", e["abrir"]),
            thumb=DESK_THUMBS[slot["idx"] % len(DESK_THUMBS)],
            **{k: v for k, v in slot.items() if k != "idx"}))


def desk_html():
    """Every project, three to a page, with a pager when there is more than one."""
    e = CONTENT["escritorio"]
    libros = CONTENT["estante"]["libros"]
    keys = list(e["proyectos"].keys())
    per = len(DESK_SLOTS)
    pages = [keys[i:i + per] for i in range(0, len(keys), per)] or [[]]

    out = []
    for pi, page in enumerate(pages):
        folders = []
        for si, pk in enumerate(page):
            slot = dict(DESK_SLOTS[si])
            slot["idx"] = si
            folders.append(desk_folder(pk, e["proyectos"][pk], slot,
                                       0.15 + 0.13 * si, libros, e))
        out.append('  <div class="deck" data-deck="%d"%s>\n%s\n  </div>'
                   % (pi, "" if pi == 0 else ' hidden', "\n\n".join(folders)))

    if len(pages) > 1:
        out.append(
            '  <div class="pager pop" style="animation-delay: 0.6s;">\n'
            '    <button class="pgbtn" type="button" data-deck-step="-1" '
            'aria-label="Previous projects">\u2190</button>\n'
            '    <span class="pgnum" data-deck-count="%d">1 / %d</span>\n'
            '    <button class="pgbtn" type="button" data-deck-step="1" '
            'aria-label="More projects">\u2192</button>\n'
            '  </div>' % (len(pages), len(pages)))
    return "\n\n".join(out)


def localise(sid, body):
    """Swap an artboard's Spanish literals for re-translatable tagged spans."""
    C, ui = CONTENT, CONTENT["ui"]

    if ">\u2190 volver al aula<" in body:
        body = node_all(body, "\u2190 volver al aula", "ui.volver", ui["volver"])

    if sid == "pizarron":
        p = C["pizarron"]
        body = node(body, "clase 01 \u00b7 el pizarr\u00f3n", "pizarron.clase", p["clase"])
        body = node(body, "Qui\u00e9n soy", "pizarron.titulo", p["titulo"])
        body = node(body, "Doy clases y escribo c\u00f3digo. Las dos cosas son lo mismo: "
                          "ordenar algo confuso hasta que otro lo entienda.",
                    "pizarron.lead", p["lead"])
        body = run(body,
                   'Ac\u00e1 van dos o tres frases tuyas <span style="display: inline-block; '
                   'width: 128px; border-bottom: 3px dashed #ff3d8b; vertical-align: -3px;">'
                   '</span> escritas como habl\u00e1s, no como CV.',
                   "pizarron.parrafo_1", p["parrafo_1"])
        body = run(body,
                   'Y un p\u00e1rrafo sobre por qu\u00e9 te metiste en sistemas <span style='
                   '"display: inline-block; width: 120px; border-bottom: 3px dashed #8fc7f0; '
                   'vertical-align: -3px;"></span>',
                   "pizarron.parrafo_2", p["parrafo_2"])
        body = node_seq(body, "00", [
            ("pizarron.stat_1_num", p["stat_1_num"]),
            ("pizarron.stat_2_num", p["stat_2_num"]),
            ("pizarron.stat_3_num", p["stat_3_num"])])
        body = node(body, "a\u00f1os ense\u00f1ando", "pizarron.stat_1_label", p["stat_1_label"])
        body = node(body, "proyectos", "pizarron.stat_2_label", p["stat_2_label"])
        body = node(body, "alumnos", "pizarron.stat_3_label", p["stat_3_label"])
        body = run(body, "lo mismo,<br>distinta aula", "pizarron.nota", p["nota"])
        body = node(body, "docente", "pizarron.tag_izq", p["tag_izq"])
        body = node(body, "ingeniero", "pizarron.tag_der", p["tag_der"])

    elif sid == "escritorio":
        e = C["escritorio"]
        pr = e["proyectos"]
        body = node(body, "clase 02 \u00b7 el escritorio", "escritorio.clase", e["clase"])
        body = run(body, "Mis<br>proyectos", "escritorio.titulo", e["titulo"])
        body = node(body, "todo lo que qued\u00f3 sobre la mesa \u2014 hac\u00e9 clic en una carpeta",
                    "escritorio.sub", e["sub"])
        # The folders are data now: drop the three drawn into the artboard and
        # rebuild the whole run from contenido.json.
        first = body.index('<button class="paper"')
        # no folder nests another, so the first close after the last open ends the run
        last = body.index("</button>", body.rindex('<button class="paper"'))
        body = body[:first] + desk_html().lstrip() + body[last + len("</button>"):]

    elif sid == "estante":
        t = C["estante"]
        body = relabel_books(body)
        body = run(body, "Mi<br>estante", "estante.titulo", t["titulo"])
        body = node(body, "Cada libro es una tecnolog\u00eda. El grosor del lomo son los a\u00f1os. "
                          "Pas\u00e1 el mouse para espiarlo, hac\u00e9 clic para abrirlo.",
                    "estante.sub", t["sub"])
        body = node(body, "lenguajes", "estante.balde_1", t["balde_1"])
        body = node(body, "cloud &amp; infra", "estante.balde_2", t["balde_2"])
        body = node(body, "datos y herramientas", "estante.balde_3", t["balde_3"])
        body = node(body, "nivel real", "estante.nivel", t["nivel"])
        body = node(body, "clic en el lomo para abrirlo \u2192", "estante.clic", t["clic"])
        body = node(body, "sac\u00e1 un libro y te cuenta", "estante.saca", t["saca"])

    elif sid == "casilleros":
        c = C["casilleros"]
        hs = c["hobbies"]
        body = node(body, "clase 04 \u00b7 los casilleros", "casilleros.clase", c["clase"])
        body = node(body, "Mis casilleros", "casilleros.titulo", c["titulo"])
        body = node(body, "cinco puertas, un hobby atr\u00e1s de cada una \u2014 abrilas",
                    "casilleros.sub", c["sub"])
        body = node_all(body, "foto / dibujo", "casilleros.foto", c["foto"])
        body = node_all(body, "pie de foto", "casilleros.pie", c["pie"])
        body = node_all(body, "hobby", "casilleros.tape", c["tape"])
        for n, h in enumerate(hs):
            body = node(body, "Hobby %02d" % (n + 1), "casilleros.h%d.nombre" % n, h["nombre"])
        body = node_seq(body, "una l\u00ednea de por qu\u00e9 te engancha",
                        [("casilleros.h%d.por_que" % n, h["por_que"]) for n, h in enumerate(hs)])
        body = node_seq(body, "desde 0000",
                        [("casilleros.h%d.desde" % n, h["desde"]) for n, h in enumerate(hs)])

    elif sid == "mochila":
        m = C["mochila"]
        cs = m["cosas"]
        body = node(body, "clase 07 \u00b7 la mochila", "mochila.clase", m["clase"])
        body = node(body, "Mi mochila", "mochila.titulo", m["titulo"])
        body = node(body, "lo que llevo siempre \u2014 y por qu\u00e9", "mochila.sub", m["sub"])
        body = node(body, "Toc\u00e1 la mochila", "mochila.tocar", m["tocar"])
        body = node(body, "se abre y te muestro lo que llevo adentro", "mochila.tocar_sub",
                    m["tocar_sub"])
        body = run(body,
                   'Cambi\u00e1 estas seis por lo que llev\u00e1s de verdad <span style="display: '
                   'inline-block; width: 110px; border-bottom: 3px dashed #ff3d8b; '
                   'vertical-align: -3px;"></span> hasta lo que no tiene nada que ver con programar.',
                   "mochila.pie", m["pie"])
        for n, name in enumerate(["Cosa uno", "Cosa dos", "Cosa tres",
                                  "Cosa cuatro", "Cosa cinco", "Cosa seis"]):
            body = node(body, name, "mochila.t%d.nombre" % n, cs[n]["nombre"])
        body = node_seq(body, "una l\u00ednea de por qu\u00e9 la llev\u00e1s",
                        [("mochila.t%d.por_que" % n, cs[n]["por_que"]) for n in range(len(cs))])

    elif sid == "caballete":
        cb = C["caballete"]
        body = node(body, "clase 05", "caballete.clase", cb["clase"])
        body = node(body, "Bueno, hoy dibujamos.", "caballete.titulo", cb["titulo"])
        body = run(body,
                   "Eleg\u00ed un cray\u00f3n, eleg\u00ed el grosor y arranc\u00e1. Si te mand\u00e1s un moco "
                   "est\u00e1 la goma. Ojo: <strong>esto no se guarda en ning\u00fan lado</strong> "
                   "\u2014 al recargar, la hoja vuelve en blanco.",
                   "caballete.sub", cb["sub"])
        body = node(body, "crayones", "caballete.crayones", cb["crayones"])
        body = node(body, "grosor", "caballete.grosor", cb["grosor"])
        body = node(body, "goma de borrar", "caballete.goma", cb["goma"])
        body = node(body, "borrar todo", "caballete.borrar", cb["borrar"])

    elif sid == "patio":
        pt = C["patio"]
        body = node(body, "clase 06 \u00b7 el patio", "patio.clase", pt["clase"])
        body = node(body, "Por la ventana", "patio.titulo", pt["titulo"])
        body = run(body,
                   'Escrib\u00ed ac\u00e1 por qu\u00e9 das clases <span style="display: inline-block; '
                   'width: 120px; border-bottom: 3px dashed #ff3d8b; vertical-align: -3px;">'
                   '</span> y qu\u00e9 te llev\u00e1s del recreo.',
                   "patio.nota", pt["nota"])

    elif sid == "aula":
        a = C["aula"]
        nombre = CONTENT["perfil"]["nombre_pared"]
        _count(body, OLD_WALL_NAME, 1)
        body = body.replace(OLD_WALL_NAME, name_letters(nombre), 1)
        body = body.replace("font-size: 82px; line-height: 0.9; letter-spacing: -0.018em;",
                            "font-size: %dpx; line-height: 0.9; letter-spacing: -0.018em;"
                            % name_size(nombre), 1)
        body = node(body, "doy clases y escribo c\u00f3digo \u2014 pas\u00e1, la puerta est\u00e1 abierta",
                    "aula.tagline", a["tagline"])
        for lit, key in (("el pizarr\u00f3n \u00b7 sobre m\u00ed", "sign_pizarron"),
                         ("casilleros \u00b7 hobbies", "sign_casilleros"),
                         ("el estante \u00b7 mi stack", "sign_estante"),
                         ("el escritorio \u00b7 proyectos", "sign_escritorio"),
                         ("el caballete \u00b7 dibuj\u00e1", "sign_caballete")):
            body = node(body, lit, "aula." + key, a[key])

    return body


def check_refs():
    """The shelf and the desk point at each other by key. A typo in either
    direction would otherwise show up as a book with no projects, or a project
    with a hole in its stack, and neither looks like a mistake on screen."""
    libros = CONTENT["estante"]["libros"]
    projs = CONTENT["escritorio"]["proyectos"]
    bad = []
    for pk, p in projs.items():
        for bk in p["libros"]:
            if bk not in libros:
                bad.append("project %s lists unknown book %r" % (pk, bk))
    for bk, b in libros.items():
        for pk in b["proyectos"]:
            if pk not in projs:
                bad.append("book %s lists unknown project %r" % (bk, pk))
    for bk in SHELF_ORDER:
        if bk not in libros:
            bad.append("SHELF_ORDER names unknown book %r" % bk)
    for bk in libros:
        if bk not in SHELF_ORDER:
            bad.append("book %s has no spine on the shelf" % bk)
    if bad:
        raise SystemExit("contenido.json:" + "".join("\n  " + b for b in bad))


def register_chrome():
    """ui and sheet strings belong to no artboard, so nothing else registers
    them — but the page still has to be able to translate them."""
    for group in ("ui", "sheet"):
        for key, pair in CONTENT[group].items():
            if key.startswith("_"):
                continue
            reg("%s.%s" % (group, key), pair)


def books_js():
    """The shelf, shaped the way the detail sheet wants it."""
    pages = [dict(t=p["titulo"], b=p["texto"]) for p in CONTENT["estante"]["paginas_libro"]]
    out = {}
    for key, b in CONTENT["estante"]["libros"].items():
        out[key] = dict(name=b["nombre"], acc=b["color"], fg=b["texto"],
                        years=b["anos"], level=b["nivel"], line=b["linea"],
                        projects=b["proyectos"], pages=pages)
    return out


def projects_js():
    out = {}
    for key, p in CONTENT["escritorio"]["proyectos"].items():
        out[key] = dict(name=p["nombre"], tp=p["sigla"], year=p["ano"], acc=p["color"],
                        books=p["libros"],
                        parts=[dict(t=x["titulo"], b=x["texto"]) for x in p["partes"]])
    return out


def extract(path):
    """Pull the <style> body and the root markup out of one artboard."""
    src = io.open(path, encoding="utf-8").read()

    m = re.search(r"<helmet>(.*?)</helmet>", src, re.S)
    if not m:
        raise SystemExit("no <helmet> in " + path)
    helmet = m.group(1)

    sm = re.search(r"<style>(.*?)</style>", helmet, re.S)
    style = sm.group(1) if sm else ""

    body = src.split("</helmet>", 1)[1].split("</x-dc>", 1)[0].strip()
    return style, body


OVERLAY_PATTERNS = (
    # the halftone dot screen each artboard paints over itself
    r'<div style="position: absolute; inset: 0; pointer-events: none; '
    r'background-image: repeating-radial-gradient[^>]*></div>',
    # the desaturated film-grain svg that follows it
    r'<svg style="position: absolute; inset: 0; width: 100%; height: 100%; '
    r'opacity: [0-9.]+; mix-blend-mode: multiply;[^>]*>.*?</svg>',
)


def strip_decor(body):
    """Remove elements tagged data-decor from a scene.

    Backdrop scenery (floor, bunting, the paper plane, the desk's wood grain)
    is authored into each artboard so it stands alone on the design canvas.
    In the prototype it is redrawn at the real width of the viewport instead,
    otherwise it stops dead at the 1280px edge — the plane vanishing mid-flight
    and the bunting cut off partway are exactly that.
    """
    while True:
        m = re.search(r'<(\w+)([^>]*data-decor="[^"]*"[^>]*)>', body)
        if not m:
            return body
        tag = m.group(1)
        if m.group(0).rstrip().endswith("/>"):        # self-closing
            body = body[:m.start()] + body[m.end():]
            continue
        i, depth = m.end(), 1
        opener = re.compile(r'<%s[^>]*>|</%s>' % (tag, tag))
        while depth:
            nxt = opener.search(body, i)
            if not nxt:
                raise SystemExit("unbalanced <%s> around data-decor" % tag)
            depth += 1 if nxt.group(0).startswith("</") is False else -1
            i = nxt.end()
        body = body[:m.start()] + body[i:]


def clear_scene_background(body):
    """Let the viewport-wide backdrop show through.

    Each scene paints an opaque 1280x800 background. Stacked above the backdrop
    that would mask the floor everywhere except the margins, so the prototype
    drops it and lets the backdrop own the wall colour for the whole viewport.
    """
    return re.sub(r'(width: 1[0-9]{3}px; height: 800px;[^"]*?)background: #[0-9a-fA-F]{6}',
                  r'\1background: transparent', body, count=1)


def strip_overlays(body):
    """Remove a scene's self-contained paper texture.

    Standalone artboards each paint their own halftone + grain so they look
    right alone on the design canvas. Stacked here they would stop dead at the
    artboard edge, leaving a visible seam against the wider backdrop — so the
    prototype drops them and paints one texture across the whole viewport.
    """
    for pat in OVERLAY_PATTERNS:
        body = re.sub(pat, "", body, flags=re.S)
    return body


CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def split_rules(css):
    """Yield (kind, header, block, lead) for each top-level CSS rule.

    `lead` is any comment sitting in front of the rule. Splitting it off matters
    more than it looks: everything between the previous rule and the next "{" was
    being treated as the header, so a documenting comment got glued onto the
    selector. For an ordinary rule that is harmless — CSS drops comments while
    parsing, so "#scene /* note */ .cls" still matches .cls. For an at-rule it is
    fatal: the header no longer starts with "@", so it was scoped like a selector
    and the browser threw the whole block away. A commented @keyframes simply
    vanished, and the animation referencing it silently never ran.
    """
    out, i, n = [], 0, len(css)
    while i < n:
        brace = css.find("{", i)
        if brace == -1:
            break
        raw = css[i:brace]
        lead = "\n".join(m.group(0) for m in CSS_COMMENT.finditer(raw))
        header = CSS_COMMENT.sub("", raw).strip()
        depth, j = 1, brace + 1
        while j < n and depth:
            if css[j] == "{":
                depth += 1
            elif css[j] == "}":
                depth -= 1
            j += 1
        block = css[brace + 1:j - 1]
        kind = "at" if header.startswith("@") else "rule"
        out.append((kind, header, block, lead))
        i = j
    return out


# at-rules that wrap ordinary style rules, whose contents still need scoping
NESTING_AT_RULES = ("@media", "@supports", "@container", "@layer")


def scope_block(css, scene_id):
    """Prefix every selector in one block with the scene id."""
    pieces = []
    for kind, header, block, lead in split_rules(css):
        if lead:
            pieces.append(lead)               # keep the author's notes, outside the rule
        if kind == "at":
            name = header.split(None, 1)[0].lower()
            # recurse into conditional groups: their inner selectors need the
            # same prefix, or one scene's rules leak onto all the others
            inner = scope_block(block, scene_id) if name in NESTING_AT_RULES else block
            pieces.append("%s{%s}" % (header, inner))
            continue
        selectors = []
        for sel in header.split(","):
            sel = sel.strip()
            if not sel:
                continue
            if sel in ("body", "html"):
                continue                      # page-level resets live in the shell
            selectors.append("#%s %s" % (scene_id, sel))
        if selectors:
            pieces.append("%s{%s}" % (", ".join(selectors), block))
    return "\n".join(pieces)


def scope(css, scene_id):
    """Namespace keyframes and selectors so the scenes can share one page.

    The rename is deliberately narrow: only the @keyframes declaration and the
    animation / animation-name values. A blanket word-boundary replace across
    the whole sheet also rewrites anything else spelled the same — a class that
    shares its name with a keyframe (`.swing` alongside `@keyframes swing`)
    became `.swing_patio` in the SELECTOR while the markup still said
    class="swing". The rule then matched nothing and the animation silently
    never ran, which is not a failure you can see in the CSS.
    """
    names = set(re.findall(r"@keyframes\s+([A-Za-z0-9_-]+)", css))
    if not names:
        return scope_block(css, scene_id)

    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    tag = lambda m: "%s_%s" % (m.group(0), scene_id)

    css = re.sub(r"(?<=@keyframes\s)(?:%s)\b" % alt, tag, css)
    # animation shorthand values run to the next ";" or the end of the block
    css = re.sub(
        r"animation(?:-name)?\s*:[^;}]*",
        lambda d: re.sub(r"\b(?:%s)\b" % alt, tag, d.group(0)),
        css)
    return scope_block(css, scene_id)


def zone(target, box, cls, label, duplicate=False):
    """One clickable hit area over an aula object (or over its taped signpost).

    Signpost zones point at the same destination as the object zones, so they
    are hidden from assistive tech and skipped by Tab — otherwise every room
    object would show up twice in the tab order under the same name.
    """
    extra = (' aria-hidden="true" tabindex="-1"' if duplicate
             else ' aria-label="%s"' % label)
    return (
        '<button class="%s" data-go="%s"%s '
        'style="left:%spx;top:%spx;width:%spx;height:%spx;--ink:%s"></button>'
        % (cls, target, extra, box["x"], box["y"], box["w"], box["h"],
           TARGETS.get(target, {}).get("ink", "#ff3d8b"))
    )


def obj_hover_css():
    """Every hotspot lifts the object it points at."""
    sel = []
    for t in TARGETS:
        sel.append('  #world:has(.hot[data-go="%s"]:hover) #obj-%s' % (t, t))
        sel.append('  #world:has(.hot[data-go="%s"]:focus-visible) #obj-%s' % (t, t))
    return ",\n".join(sel)


def obj_ring_css(hover_too=False, indent="  ", gate=""):
    """A ring in the object's own ink, traced round the drawing rather than
    round the hit box. Four zero-blur shadows, one per side."""
    out = []
    for t, box in TARGETS.items():
        ink = box.get("ink", "#ff3d8b")
        ring = " ".join("drop-shadow(%s 0 0 %s)" % (o, ink) for o in ("2px", "-2px")) + " " + \
               " ".join("drop-shadow(0 %s 0 %s)" % (o, ink) for o in ("2px", "-2px"))
        sel = ['%s%s#world:has(.hot[data-go="%s"]:focus-visible) #obj-%s'
               % (indent, gate, t, t)]
        if hover_too:
            sel.append('%s#world:has(.hot[data-go="%s"]:hover) #obj-%s' % (indent, t, t))
        out.append(",\n".join(sel) + " { filter: %s; }" % ring)
    return "\n".join(out)


def main():
    styles, bodies = [], {}
    for sid, path, _label in SCENES:
        style, body = extract(path)
        styles.append("/* ---- %s ---- */\n%s" % (sid, scope(style, sid)))
        bodies[sid] = localise(
            sid, clear_scene_background(strip_decor(strip_overlays(body))))

    hot = "\n      ".join(
        zone(t, TARGETS[t], "hot", "Entrar a " + t) for t in TARGETS
    ) + "\n      " + "\n      ".join(
        zone(t, box, "hot hot--label", "Entrar a " + t, duplicate=True)
        for t, box in LABEL_ZONES
    )

    panels = []
    for sid, _path, label in SCENES[1:]:
        b = BACK_ZONES[sid]
        # The back button rides INSIDE .panel-fit, not beside it, so its hit
        # area keeps using the scene's own 1280-wide coordinates instead of the
        # 1600-wide stage's.
        panels.append(
            '    <section class="panel" id="%s" data-scene="%s" aria-label="%s">\n'
            '      <div class="panel-fit">\n'
            '      %s\n'
            '      <button class="back" data-back aria-label="Volver al aula" '
            'style="left:%spx;top:%spx;width:%spx;height:%spx"></button>\n'
            '      </div>\n'
            '    </section>' % (sid, sid, label, bodies[sid],
                                b["x"], b["y"], b["w"], b["h"])
        )

    grounds = json.dumps(GROUNDS)
    check_refs()
    register_chrome()
    books = json.dumps(books_js(), ensure_ascii=False)
    projects = json.dumps(projects_js(), ensure_ascii=False)
    targets = repr({k: {kk: vv for kk, vv in v.items() if kk != "ink"}
                    for k, v in TARGETS.items()}).replace("'", '"')
    html = SHELL
    for token, value in (("__STYLES__", "\n\n".join(styles)),
                         ("__AULA__", bodies["aula"]),
                         ("__HOT__", hot),
                         ("__PANELS__", "\n".join(panels)),
                         ("__TARGETS__", targets),
                         ("__GROUNDS__", grounds),
                         ("__BOOKS__", books),
                         ("__PROJECTS__", projects),
                         ("__I18N__", json.dumps(I18N, ensure_ascii=False)),
                         ("__OBJ_HOVER__", obj_hover_css()),
                         ("__OBJ_RING_RM__", obj_ring_css(hover_too=True, indent="    ")),
                         ("__OBJ_RING__", obj_ring_css(gate="html.kb "))):
        html = html.replace(token, value)
    io.open("aula-prototipo.html", "w", encoding="utf-8").write(html)

    # Two outputs, one page. The artifact host supplies its own document
    # skeleton, so the canonical build stays a fragment; anything that serves
    # this as a plain file needs a real document, because a page with no
    # doctype is parsed in quirks mode and the box model shifts under the whole
    # layout. The wrapper is safe: everything at the top of the fragment is
    # head content, so the parser builds the same tree either way.
    doc = '<!doctype html>\n<html lang="en">\n' + html + '\n</html>\n'
    io.open("index.html", "w", encoding="utf-8").write(doc)

    print("wrote aula-prototipo.html + index.html — %d scenes, %d chars"
          % (len(SCENES), len(html)))


SHELL = r"""<meta charset="utf-8">
<!-- Without this the page is decoded as windows-1252 and every accent in
     the Spanish copy turns to mojibake. It has to stay inside the first
     1024 bytes to take effect, so it goes before anything else. -->
<title>El Aula</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Caprasimo&family=Shantell+Sans:ital,wght@0,400;0,600;0,700;1,500&family=Familjen+Grotesk:ital,wght@0,400;0,500;0,700&display=swap">
<style>
  :root { --paper: #f7f1df; --ink: #17130f; }
  html, body { margin: 0; height: 100%; background: var(--paper); color: var(--ink); }
  body { overflow: hidden; font-family: 'Familjen Grotesk', system-ui, sans-serif; }
  a { color: #1b4fd8; }

  #shell { position: fixed; inset: 0; overflow: hidden; }

  /* The scenes are a fixed 1280x800. On a wider screen, fitting that whole
     box leaves bands at the sides — and the artwork stopping mid-wall is what
     makes them read as a frame. This backdrop paints the same wall and floor
     across the entire viewport, so the room simply continues to the edges
     while the objects stay inside the safe 1280x800 area. */
  #backdrop { position: absolute; inset: 0; z-index: 0; background: #f7f1df;
              transition: background-color 420ms ease; }
  #decor-svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
  /* the plane flies in front of the room, so it rides above the stage */
  #plane-svg { position: absolute; inset: 0; width: 100%; height: 100%; z-index: 2;
               pointer-events: none; overflow: visible; }
  #plane-svg #plane { pointer-events: auto; }
  /* the plane now lives outside the aula scene, so it needs its own rules
     rather than the ones scoped to #aula. Its offset-path is written by JS
     because it has to span the real viewport, not the 1280px artboard. */
  @keyframes shellFlyPlane { 0%   { offset-distance: 0%;   opacity: 0; }
                             8%   { opacity: 1; }
                             92%  { opacity: 1; }
                             100% { offset-distance: 100%; opacity: 0; } }
  @keyframes shellPlaneFlutter { 0%, 100% { transform: rotate(-3deg); }
                                 50%      { transform: rotate(3deg); } }
  #plane { offset-rotate: auto; offset-anchor: 0px 0px;
           animation: shellFlyPlane 16s ease-in-out infinite; }
  #plane-svg .flutter { transform-box: fill-box; transform-origin: 50% 50%;
                        animation: shellPlaneFlutter 2.4s ease-in-out infinite; }
  #stage { position: absolute; left: 0; top: 0; width: 1600px; height: 800px; transform-origin: 0 0;
           z-index: 1; background: transparent; }

  /* One paper texture over the whole composition. It has to sit ABOVE the
     stage, not behind it, because each scene paints an opaque background —
     texture underneath would be covered exactly where the scene is. */
  #texture { position: fixed; inset: 0; z-index: 35; pointer-events: none; }
  #tx-dots { position: absolute; inset: 0; mix-blend-mode: multiply;
             background-image: repeating-radial-gradient(circle at 0 0,
               rgba(23,19,15,0.055) 0 1.1px, transparent 1.1px 4px); }
  #tx-grain { position: absolute; inset: 0; width: 100%; height: 100%;
              opacity: 0.15; mix-blend-mode: multiply; }
  #world { position: absolute; inset: 0; transform-origin: 0 0; will-change: transform, opacity;
           transition: transform 900ms cubic-bezier(0.19, 1, 0.22, 1), opacity 520ms ease; }
  #world.pushed { opacity: 0; pointer-events: none; }
  /* the buttons are transparent, so hiding them costs nothing visually but
     does take them out of the tab order while a panel is open */
  #world.pushed .hot { visibility: hidden; }

  /* the aula is 1600 wide, the five detail scenes are still drawn at 1280, so
     each is centred in its own fixed box instead of hugging the stage's left */
  .panel-fit { position: absolute; left: 50%; top: 0; width: 1280px; height: 800px;
               margin-left: -640px; }
  .panel { position: absolute; inset: 0; display: none; opacity: 0; transform: scale(0.88);
           transform-origin: var(--ox, 50%) var(--oy, 50%); will-change: transform, opacity; }
  .panel.active { display: block; }
  .panel.shown  { opacity: 1; transform: scale(1);
                  transition: transform 820ms cubic-bezier(0.19, 1, 0.22, 1), opacity 420ms ease; }

  /* the aula objects themselves lift on hover — the hotspot button stays invisible */
  #aula .obj { transition: transform 380ms cubic-bezier(0.34, 1.56, 0.64, 1); }
  .hot { position: absolute; appearance: none; border: 0; background: transparent; padding: 0;
         cursor: pointer; outline: none; }
  /* The hit box is a rectangle and the drawing is not, so the focus ring goes
     on the object. Both selector lists below are generated from TARGETS, so
     they can never drift apart. (Naming the tokens in this comment would get
     them substituted right here, which is exactly what happened first time.) */
  .hot:focus-visible { outline: none; }

__OBJ_HOVER__ { transform: scale(1.045) translateY(-4px); }

__OBJ_RING__

  /* The desk pages when there are more projects than slots. Only one deck is
     in the DOM flow at a time, so nothing behind a hidden page is tabbable. */
  #escritorio .deck[hidden] { display: none; }
  #escritorio .pager { position: absolute; right: 62px; bottom: 208px; display: flex;
                       align-items: center; gap: 10px; z-index: 4; }
  #escritorio .pgbtn { appearance: none; width: 42px; height: 42px; cursor: pointer;
                       background: #ffcf2d; border: 3px solid #17130f; box-shadow: 4px 4px 0 #17130f;
                       font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 19px;
                       color: #17130f; line-height: 1;
                       transition: transform 180ms cubic-bezier(0.34, 1.56, 0.64, 1),
                                   box-shadow 180ms ease, opacity 180ms ease; }
  #escritorio .pgbtn:hover:not(:disabled), #escritorio .pgbtn:focus-visible:not(:disabled) {
                       transform: translate(-2px, -2px); box-shadow: 7px 7px 0 #17130f; outline: none; }
  #escritorio .pgbtn:active:not(:disabled) { transform: translate(2px, 2px); box-shadow: 2px 2px 0 #17130f; }
  #escritorio .pgbtn:disabled { opacity: 0.32; cursor: default; box-shadow: 3px 3px 0 #17130f; }
  #escritorio .pgnum { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 15px;
                       background: #f7f1df; border: 3px solid #17130f; box-shadow: 4px 4px 0 #17130f;
                       padding: 6px 12px; }

  .back { position: absolute; appearance: none; border: 0; background: transparent; padding: 0;
          cursor: pointer; border-radius: 8px; }
  /* The dashed rectangle used to be the whole hover cue, which meant pointing at
     the sign did nothing to the sign. Now the drawn chip itself lifts, the same
     way the classroom objects do; the dashed box is kept only for keyboard
     focus, where there is no pointer to explain what is selected. */
  .back::after { content: ""; position: absolute; inset: -8px; border: 4px dashed #17130f;
                 border-radius: 12px; opacity: 0; transition: opacity 200ms ease; }
  .back:focus-visible::after { opacity: 1; }
  /* base rotation lives HERE, not in each artboard's inline style="" — an
     inline transform declaration outranks every stylesheet rule regardless of
     selector, :has() included, so the hover/active rules below would never
     win against it if the tilt stayed inline. */
  [data-backchip] { transform: rotate(var(--rot, 0deg));
                     transition: transform 340ms cubic-bezier(0.34, 1.56, 0.64, 1),
                                box-shadow 240ms ease; }
  .panel:has(.back:hover) [data-backchip],
  .panel:has(.back:focus-visible) [data-backchip] {
    transform: rotate(calc(var(--rot, 0deg) * 0.35)) translate(-4px, -7px) scale(1.07);
    box-shadow: 10px 12px 0 #17130f; }
  .panel:has(.back:active) [data-backchip] {
    transform: rotate(var(--rot, 0deg)) translate(2px, 2px); box-shadow: 2px 2px 0 #17130f; }

  #trail { position: fixed; inset: 0; pointer-events: none; z-index: 40; }
  /* margin puts the crayon's drawn tip (local 4,36) exactly on the pointer,
     so what you click is the point you see, not the far end of the barrel */
  #nib { position: fixed; left: 0; top: 0; z-index: 41; pointer-events: none; margin: -36px 0 0 -4px;
         opacity: 0; transition: opacity 200ms ease; }
  html, body, *, *::before, *::after { cursor: none !important; }

  #hud { position: fixed; left: 0; right: 0; bottom: 14px; z-index: 30; display: flex;
         justify-content: center; gap: 10px; pointer-events: none; }
  #hud span, #hud button { background: rgba(247,241,223,0.92); border: 3px solid #17130f;
              box-shadow: 4px 4px 0 #17130f; padding: 5px 13px; font-size: 13px; font-weight: 700;
              font-family: 'Shantell Sans', cursive; color: #17130f; }
  #hud span { pointer-events: none; }
  /* the one thing down here you can actually press */
  #hud button { pointer-events: auto; cursor: pointer; letter-spacing: 0.06em;
                transition: transform 180ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 180ms ease; }
  #hud button:hover, #hud button:focus-visible { transform: translate(-2px, -2px);
                box-shadow: 6px 6px 0 #17130f; outline: none; }
  #hud button:active { transform: translate(2px, 2px); box-shadow: 2px 2px 0 #17130f; }

  #egg { position: fixed; left: 50%; top: 38%; z-index: 50; transform: translate(-50%, -50%) scale(0.7) rotate(-4deg);
         opacity: 0; pointer-events: none; transition: opacity 260ms ease, transform 420ms cubic-bezier(0.34, 1.56, 0.64, 1); }
  #egg.show { opacity: 1; transform: translate(-50%, -50%) scale(1) rotate(-4deg); }
  #egg span { display: inline-block; background: #ffcf2d; border: 4px solid #17130f; box-shadow: 8px 8px 0 #17130f;
              padding: 14px 30px; font-family: Caprasimo, cursive; font-size: 40px; color: #17130f; }

  @media (prefers-reduced-motion: reduce) {
    #world, .panel.shown, #aula .obj { transition: opacity 260ms ease !important; transform: none !important; }
    #trail, #nib { display: none; }
    html, body, *, *::before, *::after { cursor: auto !important; }
    /* The lift is the hover cue and the lift is motion. The ring already drawn
       on focus stands in for it here — it hugs the artwork and never moves. */
__OBJ_RING_RM__

    /* Looping decoration stops dead. These all settle on a sensible resting
       frame with no animation: dash-drawn strokes default to fully drawn,
       and the transform loops just sit at their untransformed position. */
    .bunting, .rays, .wig, .flutter, .chalk, .globe, .lock, .inside,
    .ring, .dust, .twk, .mote, .scribble, .card { animation: none !important; }
    /* the plane's resting frame is off the left edge, so drop it outright */
    .plane { display: none !important; }
    /* the locker door's resting frame is shut, which would hide the hobbies
       behind it — hold it open statically instead */
    .door { animation: none !important; transform: rotateY(-112deg) !important; }
    /* Entrance animations start from opacity:0 and rely on fill-forwards to
       become visible, so they need care. Shortening the duration is NOT enough:
       retiming a finished animation leaves it parked at currentTime 0, never
       applying the fill, and the content stays invisible. Cancel them outright
       and state the resting appearance directly instead. */
    .pop, .sheet, .chip, .book, .unit, .ltr, .lift, .pulled, .paper, .flat {
      animation: none !important; opacity: 1 !important; transform: none !important; }
    /* the hover lifts and the door swing are all motion; keep the state changes
       (a door is open or shut, a book is selected) but drop the travel */
    .bk, .pg, .fl, [data-backchip], .lk-door, .lk-in, #dt-card, #dt-veil, .btn {
      transition: none !important; }
    .fl.idle, .book.hint .bk { animation: none !important; }
    .dt-pb { animation: none !important; }
    #dt-card { transform: translate(-50%, -50%) !important; opacity: 1 !important; }
  }

  /* a crayon that chases a finger is just lag — on touch, give the device back
     its normal behaviour and drop the pointer-follow decoration entirely */
  @media (pointer: coarse) {
    #trail, #nib { display: none; }
    html, body, *, *::before, *::after { cursor: auto !important; }
  }

  /* ---- the sheet that opens on top of a scene (a book, a project) ----
     It lives outside #stage on purpose: #stage is scaled to fit the 1280x800
     artboard, and a reading surface should be sized to the screen you are
     reading it on, not to the drawing it came out of. */
  #detail { position: fixed; inset: 0; z-index: 32; display: none; }
  #detail.on { display: block; }
  #dt-veil { position: absolute; inset: 0; background: rgba(23,19,15,0.6); opacity: 0;
             transition: opacity 320ms ease; }
  #detail.shown #dt-veil { opacity: 1; }
  #dt-card { position: absolute; left: 50%; top: 50%; width: min(940px, 92vw);
             max-height: 88vh; overflow: hidden; box-sizing: border-box;
             transform: translate(-50%, -44%) scale(0.9); opacity: 0;
             background: #f7f1df; border: 4px solid #17130f; box-shadow: 14px 18px 0 rgba(23,19,15,0.45);
             display: flex; flex-direction: column;
             transition: transform 640ms cubic-bezier(0.19, 1, 0.22, 1), opacity 300ms ease; }
  #detail.shown #dt-card { transform: translate(-50%, -50%) scale(1); opacity: 1; }
  #dt-close { position: absolute; right: 14px; top: 14px; z-index: 3; appearance: none;
              background: #ffcf2d; border: 3px solid #17130f; box-shadow: 4px 4px 0 #17130f;
              padding: 5px 13px; font-family: 'Shantell Sans', cursive; font-weight: 700;
              font-size: 15px; color: #17130f; cursor: pointer;
              transition: transform 260ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 200ms ease; }
  #dt-close:hover, #dt-close:focus-visible { transform: translate(-2px, -3px);
              box-shadow: 7px 8px 0 #17130f; outline: none; }
  #dt-close:active { transform: translate(2px, 2px); box-shadow: 1px 1px 0 #17130f; }
  #dt-body { overflow-y: auto; overscroll-behavior: contain; }

  /* A real page turn, not a slide: the incoming page hinges in from whichever
     edge it entered from — the right for "siguiente", the left for "anterior"
     — rather than always drifting in from the same side regardless of
     direction. --pgdir is 1/-1/0 (0 = the book's first page, which only needs
     a plain reveal, not a turn). Faster and snappier than the original 420ms
     ease-out, which read as sluggish for something meant to feel like flipping
     a page rather than a panel fading in. */
  @keyframes pageTurn {
    0%   { opacity: 0;
           transform: perspective(1000px) rotateY(calc(var(--pgdir, 0) * -24deg))
                       translateX(calc(var(--pgdir, 0) * 34px)); }
    100% { opacity: 1; transform: perspective(1000px) rotateY(0deg) translateX(0); }
  }

  .dt-book { display: grid; grid-template-columns: 292px minmax(0, 1fr); min-height: 420px; }
  .dt-cover { padding: 34px 28px; display: flex; flex-direction: column; gap: 14px;
              border-right: 4px solid #17130f; }
  .dt-cover-kind { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 14px;
                   opacity: 0.85; }
  .dt-cover-name { font-family: Caprasimo, cursive; font-size: 52px; line-height: 0.94;
                   word-break: break-word; }
  .dt-cover-years { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 22px; }
  .dt-cover-line { font-family: 'Shantell Sans', cursive; font-size: 15px; line-height: 1.5; }
  .dt-lvl { display: flex; gap: 4px; margin-top: auto; }
  .dt-lvl span { height: 14px; flex: 1; border: 2px solid #17130f; background: transparent; }
  .dt-lvl span.on { background: #17130f; }
  .dt-lvl-l { font-family: 'Shantell Sans', cursive; font-weight: 600; font-size: 13px; }

  .dt-pages { padding: 30px 30px 22px; display: flex; flex-direction: column; gap: 14px;
              background-image: linear-gradient(#cfd8e8 1px, transparent 1px);
              background-size: 100% 28px; background-position: 0 44px; }
  .dt-ph { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }
  .dt-pt { font-family: Caprasimo, cursive; font-size: 30px; line-height: 1; }
  .dt-pn { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 14px; opacity: 0.7;
           white-space: nowrap; }
  .dt-pb { font-family: 'Shantell Sans', cursive; font-size: 17px; line-height: 1.65;
           animation: pageTurn 300ms cubic-bezier(0.22, 1, 0.36, 1);
           transform-origin: calc(50% + var(--pgdir, 0) * 50%) center;
           backface-visibility: hidden; }
  .dt-nav { display: flex; align-items: center; gap: 12px; margin-top: auto; padding-top: 12px; }
  .dt-dots { display: flex; gap: 7px; flex: 1; justify-content: center; }
  .dt-dots i { width: 11px; height: 11px; border: 3px solid #17130f; display: block; }
  .dt-dots i.on { background: #17130f; }

  .btn { appearance: none; cursor: pointer; border: 3px solid #17130f; background: #f7f1df;
         box-shadow: 4px 4px 0 #17130f; padding: 6px 14px; color: #17130f;
         font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 15px;
         transition: transform 260ms cubic-bezier(0.34, 1.56, 0.64, 1), box-shadow 200ms ease; }
  .btn:hover:not(:disabled), .btn:focus-visible:not(:disabled) {
         transform: translate(-2px, -3px); box-shadow: 7px 8px 0 #17130f; outline: none; }
  .btn:active:not(:disabled) { transform: translate(2px, 2px); box-shadow: 1px 1px 0 #17130f; }
  .btn:disabled { opacity: 0.35; cursor: default; box-shadow: 2px 2px 0 #17130f; }

  .dt-link { display: flex; flex-wrap: wrap; gap: 9px; }
  .dt-link .btn { font-size: 14px; }
  .dt-none { font-family: 'Shantell Sans', cursive; font-size: 14px; font-style: italic;
             border: 3px dashed rgba(23,19,15,0.35); padding: 6px 12px; color: rgba(23,19,15,0.6); }

  .dt-proj { padding: 32px 34px 26px; display: flex; flex-direction: column; gap: 18px; }
  .dt-proj-head { display: flex; align-items: flex-end; justify-content: space-between;
                  gap: 18px; flex-wrap: wrap; border-bottom: 4px solid #17130f; padding-bottom: 12px; }
  .dt-tp { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 15px; }
  .dt-pname { font-family: Caprasimo, cursive; font-size: 46px; line-height: 0.95; }
  .dt-parts { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 18px; }
  .dt-part h4 { margin: 0 0 6px; font-family: Caprasimo, cursive; font-size: 21px; font-weight: 400; }
  .dt-part p  { margin: 0; font-family: 'Shantell Sans', cursive; font-size: 15.5px; line-height: 1.6; }
  .dt-lbl { font-family: 'Shantell Sans', cursive; font-weight: 700; font-size: 14px;
            display: block; padding-bottom: 7px; }

  @media (max-width: 780px) {
    .dt-book { grid-template-columns: minmax(0, 1fr); }
    .dt-cover { border-right: 0; border-bottom: 4px solid #17130f; padding: 24px 22px; }
    .dt-cover-name { font-size: 40px; }
    .dt-pages { padding: 22px; }
  }

__STYLES__
</style>

<div id="shell">
  <div id="backdrop" aria-hidden="true">
    <svg id="decor-svg"></svg>
  </div>
  <div id="stage">
    <div id="world">
      <div id="aula" data-scene="aula">
        __AULA__
      </div>
      __HOT__
    </div>

__PANELS__

  </div>

  <svg id="plane-svg" aria-hidden="true">
    <defs>
      <filter id="planeWobble" x="-20%" y="-20%" width="140%" height="140%">
        <feTurbulence type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="19" result="n"/>
        <feDisplacementMap in="SourceGraphic" in2="n" scale="2.6" xChannelSelector="R" yChannelSelector="G"/>
      </filter>
    </defs>
    <g class="plane" id="plane">
      <g id="plane-scale">
        <g class="flutter" filter="url(#planeWobble)">
          <path d="M36 0 L-16 -18 L-4 0 L-16 18 Z" fill="#f7f1df" stroke="#17130f" stroke-width="3" stroke-linejoin="round"/>
          <path d="M36 0 L-4 0" stroke="#17130f" stroke-width="2.5"/>
        </g>
      </g>
    </g>
  </svg>
</div>

<div id="detail" role="dialog" aria-modal="true" aria-labelledby="dt-title">
  <div id="dt-veil" data-dt-close></div>
  <div id="dt-card">
    <button id="dt-close" data-dt-close type="button">cerrar ✕</button>
    <h2 id="dt-title" style="position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0);"></h2>
    <div id="dt-body"></div>
  </div>
</div>

<div id="texture" aria-hidden="true">
  <div id="tx-dots"></div>
  <svg id="tx-grain">
    <filter id="txGrainFilter">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="4" stitchTiles="stitch"/>
      <feColorMatrix type="saturate" values="0"/>
    </filter>
    <rect width="100%" height="100%" filter="url(#txGrainFilter)"/>
  </svg>
</div>

<canvas id="trail"></canvas>
<!-- crayon held at an angle: the drawn tip sits at local (4,36), and #nib's
     negative margin puts exactly that point under the real pointer -->
<svg id="nib" width="40" height="40" viewBox="0 0 40 40" fill="none">
  <path d="M15.3 33.2 L32.3 16.2 L23.8 7.7 L6.8 24.7 Z" style="fill: var(--nib-ink, #ff6b2c);" stroke="#17130f" stroke-width="2" stroke-linejoin="round"/>
  <path d="M4 36 L15.3 33.2 L6.8 24.7 Z" fill="#fffdf5" stroke="#17130f" stroke-width="2" stroke-linejoin="round"/>
  <path d="M26.6 21.9 L18.1 13.4" stroke="#17130f" stroke-width="1.6"/>
</svg>

<div id="hud"><button id="lang" type="button" aria-label="Language"></button><span id="hint"></span></div>

<div id="egg"><span>¡RECREO!<svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#17130f" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align: -5px; margin-left: 12px;"><path d="M6 9a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6z"/><path d="M10 20a2.2 2.2 0 0 0 4 0"/></svg></span></div>

<script>
(function () {
  var TARGETS = __TARGETS__;
  var GROUNDS = __GROUNDS__;
  var BOOKS = __BOOKS__;
  var PROJECTS = __PROJECTS__;
  var I18N = __I18N__;

  /* English is primary: it is what the markup already says, so the page is
     readable before a single line of this runs. */
  var lang = 'en';

  /* Content arrives as {en, es} pairs. pick() is the only thing that knows
     which side to take, so everything downstream stays language-agnostic. */
  function pick(v) {
    if (v && typeof v === 'object' && typeof v.en === 'string') return v[lang] || v.en;
    return v;
  }
  function tr(key, vars) {
    var out = pick(I18N[key]);
    if (typeof out !== 'string') return '';
    if (vars) for (var k in vars) out = out.split('{' + k + '}').join(vars[k]);
    return out;
  }
  var STAGE_W = 1600, STAGE_H = 800, ZOOM = 2.75;
  var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

  var shell = document.getElementById('shell');
  var stage = document.getElementById('stage');
  var world = document.getElementById('world');
  var backdrop = document.getElementById('backdrop');
  var decorSvg = document.getElementById('decor-svg');
  var planeSvg = document.getElementById('plane-svg');
  var planeEl = document.getElementById('plane');
  var planeScale = document.getElementById('plane-scale');
  var INK_CYCLE = ['#ff3d8b', '#ffcf2d', '#1b4fd8', '#0aa85f', '#ff6b2c'];
  var hint  = document.getElementById('hint');
  var panels = {};
  Array.prototype.forEach.call(document.querySelectorAll('.panel'), function (p) {
    panels[p.id] = p;
  });
  var current = null, busy = false, lastTrigger = null;

  /* ---- fit the fixed 1280x800 stage into whatever window we get ---- */
  /* how the fixed 1280x800 scene is currently mapped onto the viewport, so the
     backdrop can draw the same floor and bunting at the real screen width */
  var fitScale = 1, fitOffsetX = 0, fitOffsetY = 0;
  var ground = GROUNDS.aula;

  var sx = function (x) { return fitOffsetX + x * fitScale; };
  var sy = function (y) { return fitOffsetY + y * fitScale; };
  var r2 = function (n) { return Math.round(n * 100) / 100; };

  /* Redraw the scenery that has to reach the screen edges. Everything here is
     emitted in viewport pixels, derived from the same scale the scene uses, so
     it lines up seamlessly with the objects while continuing past them. */
  function drawDecor() {
    var vw = window.innerWidth, vh = window.innerHeight;
    /* Same guard as fit(): a frame still being laid out reports a zero-sized
       viewport. Drawing then emits a zero-width floor and a two-flag bunting,
       which is worse than drawing nothing — the ResizeObserver calls back with
       real numbers a moment later. */
    if (!(fitScale > 0) || vw <= 0 || vh <= 0) return;
    var g = ground, out = [];

    if (g.floor_y != null) {
      var fy = sy(g.floor_y);
      out.push('<rect x="0" y="' + r2(fy) + '" width="' + vw + '" height="' +
               r2(Math.max(0, vh - fy)) + '" fill="' + g.floor + '"/>');

      /* floorboards: rays converging on the scene's own vanishing point, laid
         out from the centre so the spacing matches the original artwork */
      if (g.vp) {
        var vpx = sx(g.vp[0]), vpy = sy(g.vp[1]);
        var step = g.rake * fitScale, d = '';
        if (step > 4 && vh !== vpy) {
          var t = (fy - vpy) / (vh - vpy);
          var first = vpx - Math.ceil((vpx + step) / step) * step;
          for (var bx = first; bx <= vw + step; bx += step) {
            d += 'M' + r2(vpx + (bx - vpx) * t) + ' ' + r2(fy) +
                 ' L' + r2(bx) + ' ' + vh + ' ';
          }
          out.push('<path d="' + d + '" fill="none" stroke="' + g.line +
                   '" stroke-opacity="' + g.line_opacity +
                   '" stroke-width="' + r2(g.line_w * fitScale) + '"/>');
        }
      }
      out.push('<path d="M0 ' + r2(fy) + ' L' + vw + ' ' + r2(fy) +
               '" fill="none" stroke="' + g.line + '" stroke-opacity="' +
               g.line_opacity + '" stroke-width="' + r2(g.line_w * fitScale) + '"/>');
    }

    if (g.grain) {
      var gd = '';
      for (var i = 0; i < g.grain.ys.length; i++) {
        var yA = sy(g.grain.ys[i]), yB = sy(g.grain.ys[i] - g.grain.drop);
        gd += 'M0 ' + r2(yA) + ' L' + vw + ' ' + r2(yB) + ' ';
      }
      out.push('<path d="' + gd + '" fill="none" stroke="' + g.grain.color +
               '" stroke-opacity="' + g.grain.opacity +
               '" stroke-width="' + r2(g.grain.w * fitScale) + '"/>');
    }

    if (g.bunting) {
      var yEnd = sy(20), yCtl = sy(78);
      out.push('<path d="M0 ' + r2(yEnd) + ' Q ' + r2(vw / 2) + ' ' + r2(yCtl) +
               ' ' + vw + ' ' + r2(yEnd) + '" fill="none" stroke="#17130f" stroke-width="' +
               r2(3 * fitScale) + '"/>');
      var gap = 90 * fitScale, half = 16 * fitScale, tall = 38 * fitScale;
      var n = Math.max(2, Math.round(vw / gap)), flags = '';
      for (var k = 0; k <= n; k++) {
        var u = k / n, x = vw * u;
        var y = (1 - u) * (1 - u) * yEnd + 2 * (1 - u) * u * yCtl + u * u * yEnd;
        flags += '<path d="M' + r2(x - half) + ' ' + r2(y) + ' L' + r2(x + half) + ' ' +
                 r2(y) + ' L' + r2(x) + ' ' + r2(y + tall) + ' Z" fill="' +
                 INK_CYCLE[k % INK_CYCLE.length] + '"/>';
      }
      out.push(flags);
    }

    decorSvg.innerHTML = out.join('');

    /* the plane's flight path, spanning the whole viewport rather than
       stopping wherever the artboard happened to end */
    if (planeEl) {
      planeEl.style.offsetPath = 'path("M -110 ' + r2(sy(120)) +
        ' C ' + r2(vw * 0.18) + ' ' + r2(sy(70)) + ', ' + r2(vw * 0.30) + ' ' + r2(sy(140)) +
        ', ' + r2(vw * 0.46) + ' ' + r2(sy(95)) +
        ' C ' + r2(vw * 0.62) + ' ' + r2(sy(55)) + ', ' + r2(vw * 0.76) + ' ' + r2(sy(130)) +
        ', ' + r2(vw * 0.88) + ' ' + r2(sy(80)) +
        ' C ' + r2(vw * 0.95) + ' ' + r2(sy(50)) + ', ' + r2(vw + 40) + ' ' + r2(sy(10)) +
        ', ' + r2(vw + 150) + ' ' + r2(sy(-60)) + '")';
      if (planeScale) planeScale.setAttribute('transform', 'scale(' + r2(fitScale) + ')');
    }
  }

  function applyGround(id) {
    ground = GROUNDS[id] || GROUNDS.aula;
    backdrop.style.backgroundColor = ground.bg;
    if (planeSvg) planeSvg.style.display = ground.plane ? '' : 'none';
    drawDecor();
  }

  function fit() {
    /* contain — shows the whole 1280x800 scene, nothing cropped. Centered by
       explicit translate math (not CSS grid place-items:center, which "safe"-
       aligns to start on any axis where the item overflows the container —
       that silently turned true centering into a top-pinned crop at the
       bottom). Whatever margin is left over is filled by #backdrop, which
       continues the same wall and floor out to the viewport edges. */
    var vw = window.innerWidth, vh = window.innerHeight;
    /* An iframe still being laid out, or a tab restoring from the background,
       can report a zero-sized viewport for a frame. Scaling by 0 collapses the
       whole page to nothing and it never recovers on its own, so sit this one
       out — the ResizeObserver below fires again with real numbers. */
    if (vw <= 0 || vh <= 0) return;
    var s = Math.min(vw / STAGE_W, vh / STAGE_H);
    var x = (vw - STAGE_W * s) / 2;
    var y = (vh - STAGE_H * s) / 2;
    stage.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + s + ')';
    fitScale = s;
    fitOffsetX = x;
    fitOffsetY = y;
    drawDecor();
  }
  applyGround('aula');
  fit();
  window.addEventListener('resize', fit);
  if (window.visualViewport) window.visualViewport.addEventListener('resize', fit);
  /* resize events alone are not enough when the page is embedded: the parent
     can resize the frame without the inner window firing one */
  if (window.ResizeObserver) new ResizeObserver(fit).observe(document.documentElement);

  /* Last line of defence, and the one that actually holds. Every event source
     above can miss: an embedded frame resized by its parent, a devtools/CDP
     metrics override, a window restored from bfcache. Any miss leaves the scene
     frozen at the previous scale — the whole room drawn at laptop size inside a
     desktop window, which is exactly the "fine in the preview, wrong in a real
     browser" failure. Comparing two integers per frame costs nothing and is
     immune to whichever notification did not arrive. */
  (function () {
    var lastW = 0, lastH = 0;
    function check() {
      var vw = window.innerWidth, vh = window.innerHeight;
      if (vw > 0 && vh > 0 && (vw !== lastW || vh !== lastH)) {
        lastW = vw; lastH = vh;
        fit();
      }
    }
    /* Two clocks on purpose. rAF is the responsive one, but it is suspended
       while the tab is in the background — resize the window on another tab and
       come back and nothing would have corrected. setInterval keeps ticking
       (throttled to about a second when hidden, which is fine for this), so
       between them the scene is never left drawn at the wrong scale. */
    (function raf() { check(); requestAnimationFrame(raf); })();
    setInterval(check, 500);
    document.addEventListener('visibilitychange', check);
  })();

  /* ---- CSS animations do not run inside display:none, so replay on entry ---- */
  var enterHooks = [];

  function replay(el) {
    if (!el.getAnimations) return;
    el.getAnimations({ subtree: true }).forEach(function (a) {
      try { a.cancel(); a.play(); } catch (e) {}
    });
  }

  function pushCamera(id) {
    var t = TARGETS[id];
    if (!t || reduce) { world.classList.add('pushed'); return; }
    var cx = t.x + t.w / 2, cy = t.y + t.h / 2;
    var dx = STAGE_W / 2 - ZOOM * cx, dy = STAGE_H / 2 - ZOOM * cy;
    world.style.transform = 'translate(' + dx + 'px,' + dy + 'px) scale(' + ZOOM + ')';
    world.classList.add('pushed');
  }

  function resetCamera() {
    world.style.transform = '';
    world.classList.remove('pushed');
  }

  function enter(id) {
    var panel = panels[id];
    if (!panel || busy || current === id) return;
    busy = true;
    var t = TARGETS[id];
    if (t) {
      panel.style.setProperty('--ox', ((t.x + t.w / 2) / STAGE_W * 100) + '%');
      panel.style.setProperty('--oy', ((t.y + t.h / 2) / STAGE_H * 100) + '%');
    }
    pushCamera(id);
    applyGround(id);
    panel.classList.add('active');
    replay(panel);
    /* scenes that hold their own state (the bag being open, say) get a chance
       to reset it, so walking back in starts the same way it did the first time */
    for (var h = 0; h < enterHooks.length; h++) { try { enterHooks[h](id); } catch (e) {} }
    void panel.offsetWidth; /* sync reflow: commits display:block before .shown starts the transition —
                                a second requestAnimationFrame here would deadlock on a throttled/background tab */
    panel.classList.add('shown');
    current = id;
    var back = panel.querySelector('[data-back]');
    if (back && !dtOpen) back.focus({ preventScroll: true });
    setNibInk(id);
    started = true;
    hint.textContent = tr('ui.hint_salir');
    if (location.hash !== '#' + id) history.pushState({ scene: id }, '', '#' + id);
    setTimeout(function () { busy = false; }, 420);
  }

  function leave(push) {
    if (!current || busy) return;
    var panel = panels[current];
    busy = true;
    panel.classList.remove('shown');
    applyGround('aula');
    setNibInk('aula');
    resetCamera();
    hint.textContent = tr('ui.hint_room');
    var done = current;
    current = null;
    if (lastTrigger && lastTrigger.isConnected) lastTrigger.focus({ preventScroll: true });
    setTimeout(function () {
      panel.classList.remove('active');
      busy = false;
    }, 640);
    if (push !== false && location.hash) history.pushState({ scene: null }, '', location.pathname);
    return done;
  }

  document.addEventListener('click', function (e) {
    var go = e.target.closest('[data-go]');
    if (go) { lastTrigger = go; enter(go.getAttribute('data-go')); return; }
    if (e.target.closest('[data-back]')) leave();
  });

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    /* one Escape, one step out: the sheet on top first, the room after */
    if (dtOpen) closeDetail(); else leave();
  });

  /* ---- easter egg: type "recreo" anywhere on the page ---- */
  (function () {
    var buf = '', word = 'recreo', egg = document.getElementById('egg'), timer = null;
    document.addEventListener('keydown', function (e) {
      if (e.key.length !== 1) return;
      buf = (buf + e.key.toLowerCase()).slice(-word.length);
      if (buf !== word) return;
      buf = '';
      clearTimeout(timer);
      egg.classList.add('show');
      if (window.__confettiBurst) window.__confettiBurst(innerWidth / 2, innerHeight * 0.35, 60);
      timer = setTimeout(function () { egg.classList.remove('show'); }, 1800);
    });
  })();

  /* ---- easter egg: click the paper airplane mid-flight ---- */
  document.addEventListener('click', function (e) {
    var plane = e.target.closest('#plane');
    if (!plane) return;
    var r = plane.getBoundingClientRect();
    if (window.__confettiBurst) window.__confettiBurst(r.left + r.width / 2, r.top + r.height / 2, 34);
  });

  /* entering by deep link or the browser Back button has no click to learn
     from, so point lastTrigger at the matching hotspot — otherwise leaving
     drops keyboard focus back to the top of the document */
  function rememberTrigger(id) {
    lastTrigger = document.querySelector('.hot[data-go="' + id + '"]:not([aria-hidden])');
  }

  window.addEventListener('popstate', function () {
    var id = location.hash.slice(1);
    /* history can jump straight from one panel's hash to another's, and enter()
       on its own would mount the second without unmounting the first */
    if (id && panels[id]) { rememberTrigger(id); switchScene(id); }
    else if (current) { leave(false); }
  });

  if (location.hash && panels[location.hash.slice(1)]) {
    setTimeout(function () {
      var id = location.hash.slice(1);
      rememberTrigger(id);
      enter(id);
    }, 260);
  }

  /* the whole flight depends on offset-path; where it is unsupported the plane
     would sit frozen mid-air and read as a rendering glitch, so remove it */
  if (!CSS.supports || !CSS.supports('offset-path', "path('M0 0 L1 1')")) {
    var frozenPlane = document.getElementById('plane');
    if (frozenPlane) frozenPlane.remove();
  }


  /* ---- detail sheets: a book you can leaf through, a project you can read ----
     Both open in the same dialog and can hand off to each other: a book lists
     the projects that used it, a project lists the technologies it leans on.
     Following either link also moves the room behind the sheet, so closing it
     leaves you standing where that thing lives. */
  var detail = document.getElementById('detail');
  var dtCard = document.getElementById('dt-card');
  var dtBody = document.getElementById('dt-body');
  var dtTitle = document.getElementById('dt-title');
  var dtClose = document.getElementById('dt-close');
  var dtOpen = false, dtReturn = null, dtBook = null, dtPage = 0;
  var dtProject = null;
  var started = false;

  /* the crayon cursor carries whatever colour is in your hand, but only in the
     room where picking a colour means something */
  function setNibInk(id) {
    var root = document.documentElement;
    if (id === 'caballete' && window.__inkNow) root.style.setProperty('--nib-ink', window.__inkNow);
    else root.style.removeProperty('--nib-ink');
  }

  /* Following a link inside an open sheet changes the room behind it. enter()
     alone would leave the old panel mounted underneath, so close it outright
     first — there is no transition worth protecting while a sheet covers it. */
  function switchScene(id) {
    if (current === id) return;
    if (current) {
      var p = panels[current];
      p.classList.remove('shown');
      p.classList.remove('active');
      current = null;
      busy = false;
    }
    enter(id);
  }

  function esc(t) {
    return String(t == null ? '' : t)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function bars(level, cls) {
    var out = '';
    for (var i = 0; i < 5; i++) out += '<span class="' + (i < level ? cls : '') + '"></span>';
    return out;
  }

  function openDetail(title, html) {
    if (!detail) return;
    if (!dtOpen) dtReturn = document.activeElement;
    dtTitle.textContent = title;
    dtBody.innerHTML = html;
    dtBody.scrollTop = 0;
    detail.classList.add('on');
    void detail.offsetWidth;  /* commit display:block before the transition starts */
    detail.classList.add('shown');
    dtOpen = true;
    /* the room behind the sheet is inert while it is up: the Tab trap below
       stops focus escaping, but inert also keeps the classroom out of the
       accessibility tree instead of leaving it there, silently unreachable */
    if (shell) shell.inert = true;
    dtClose.focus({ preventScroll: true });
  }

  function closeDetail() {
    if (!dtOpen) return;
    dtOpen = false;
    dtBook = null;
    if (shell) shell.inert = false;
    detail.classList.remove('shown');
    setTimeout(function () {
      if (!dtOpen) { detail.classList.remove('on'); dtBody.innerHTML = ''; }
    }, 340);
    if (dtReturn && dtReturn.isConnected) dtReturn.focus({ preventScroll: true });
    dtReturn = null;
  }

  /* ---- one book ---- */
  function bookPageCount(b) { return b.pages.length + 1; }

  function bookPageHtml(key, i, dir) {
    var b = BOOKS[key], n = bookPageCount(b), body, title;
    if (i < b.pages.length) {
      title = pick(b.pages[i].t);
      body = '<p style="margin:0">' + esc(pick(b.pages[i].b)) + '</p>';
    } else {
      title = tr('sheet.donde');
      var ps = b.projects || [];
      if (!ps.length) {
        body = '<p style="margin:0 0 12px">' +
               esc(tr('sheet.sin_proy', { name: b.name })) + '</p>';
      } else {
        body = '<p style="margin:0 0 14px">' + esc(tr('sheet.con_proy')) +
               '</p><div class="dt-link">';
        for (var k = 0; k < ps.length; k++) {
          var p = PROJECTS[ps[k]];
          if (!p) continue;
          body += '<button class="btn" type="button" data-open-project="' + esc(ps[k]) +
                  '">' + esc(pick(p.name)) + ' →</button>';
        }
        body += '</div>';
      }
    }
    var dots = '';
    for (var d = 0; d < n; d++) dots += '<i class="' + (d === i ? 'on' : '') + '"></i>';
    return '<div class="dt-ph"><span class="dt-pt">' + esc(title) +
           '</span><span class="dt-pn">' + esc(tr('sheet.pagina', { n: i + 1, m: n })) +
           '</span></div>' +
           '<div class="dt-pb" style="--pgdir:' + (dir || 0) + '">' + body + '</div>' +
           '<div class="dt-nav">' +
           '<button class="btn" type="button" data-page="-1"' + (i === 0 ? ' disabled' : '') +
           '>' + esc(tr('sheet.prev')) + '</button>' +
           '<span class="dt-dots">' + dots + '</span>' +
           '<button class="btn" type="button" data-page="1"' + (i === n - 1 ? ' disabled' : '') +
           '>' + esc(tr('sheet.next')) + '</button></div>';
  }

  function bookHtml(key, i) {
    var b = BOOKS[key];
    return '<div class="dt-book">' +
      '<div class="dt-cover" style="background:' + esc(b.acc) + ';color:' + esc(b.fg) + '">' +
        '<span class="dt-cover-kind">' + esc(tr('sheet.kind')) + '</span>' +
        '<span class="dt-cover-name">' + esc(b.name) + '</span>' +
        '<span class="dt-cover-years">' + esc(pick(b.years)) + '</span>' +
        '<span class="dt-cover-line">' + esc(pick(b.line)) + '</span>' +
        '<span class="dt-lvl-l" style="margin-top:auto">' + esc(tr('sheet.nivel')) + '</span>' +
        '<div class="dt-lvl" style="margin-top:0">' + bars(b.level, 'on') + '</div>' +
      '</div>' +
      '<div class="dt-pages" id="dt-pages">' + bookPageHtml(key, i) + '</div>' +
    '</div>';
  }

  function openBook(key) {
    dtProject = null;
    if (!BOOKS[key]) return;
    dtBook = key; dtPage = 0;
    openDetail(BOOKS[key].name, bookHtml(key, 0));
  }

  function turnPage(step) {
    if (!dtBook) return;
    var n = bookPageCount(BOOKS[dtBook]);
    var i = Math.min(n - 1, Math.max(0, dtPage + step));
    if (i === dtPage) return;
    var dir = i > dtPage ? 1 : -1;
    dtPage = i;
    var host = document.getElementById('dt-pages');
    if (host) host.innerHTML = bookPageHtml(dtBook, i, dir);
  }

  /* ---- one project ---- */
  function projectHtml(key) {
    var p = PROJECTS[key], parts = '', i;
    for (i = 0; i < p.parts.length; i++) {
      parts += '<section class="dt-part"><h4>' + esc(pick(p.parts[i].t)) + '</h4><p>' +
               esc(pick(p.parts[i].b)) + '</p></section>';
    }
    var stack = '';
    for (i = 0; i < (p.books || []).length; i++) {
      var b = BOOKS[p.books[i]];
      if (!b) continue;
      stack += '<button class="btn" type="button" data-open-book="' + esc(p.books[i]) +
               '" style="background:' + esc(b.acc) + ';color:' + esc(b.fg) + '">' +
               esc(b.name) + '</button>';
    }
    return '<div class="dt-proj">' +
      '<div class="dt-proj-head" style="border-color:' + esc(p.acc) + '">' +
        '<span class="dt-pname">' + esc(pick(p.name)) + '</span>' +
        '<span class="dt-tp">' + esc(p.tp) + ' · ' + esc(p.year) + '</span>' +
      '</div>' +
      '<div class="dt-parts">' + parts + '</div>' +
      '<div><span class="dt-lbl">' + esc(tr('sheet.stack_lbl')) + '</span>' +
        '<div class="dt-link">' + (stack ||
          '<span class="dt-none">' + esc(tr('sheet.stack_none')) + '</span>') +
        '</div></div>' +
      '<div><span class="dt-lbl">' + esc(tr('sheet.ver')) + '</span><div class="dt-link">' +
        '<span class="dt-none">' + esc(tr('sheet.repo')) + '</span>' +
        '<span class="dt-none">' + esc(tr('sheet.demo')) + '</span>' +
      '</div></div>' +
    '</div>';
  }

  function openProject(key) {
    if (!PROJECTS[key]) return;
    dtBook = null;
    dtProject = key;
    if (window.__deskReveal) window.__deskReveal(key);
    openDetail(pick(PROJECTS[key].name), projectHtml(key));
  }

  /* ---- the desk, paged ----
     Folders are generated three to a page. Hiding a page with [hidden] takes it
     out of the tab order too, which a plain opacity swap would not. */
  (function () {
    var deskPanel = document.getElementById('escritorio');
    if (!deskPanel) return;
    var decks = deskPanel.querySelectorAll('[data-deck]');
    var num = deskPanel.querySelector('.pgnum');
    if (decks.length < 2) return;
    var at = 0;

    function show(i) {
      at = Math.max(0, Math.min(decks.length - 1, i));
      for (var k = 0; k < decks.length; k++) decks[k].hidden = (k !== at);
      if (num) num.textContent = (at + 1) + ' / ' + decks.length;
      var steps = deskPanel.querySelectorAll('[data-deck-step]');
      for (var j = 0; j < steps.length; j++) {
        var d = parseInt(steps[j].getAttribute('data-deck-step'), 10);
        steps[j].disabled = (at + d < 0) || (at + d > decks.length - 1);
      }
      /* the pages animate in, so replay whichever one just arrived */
      replay(decks[at]);
    }

    deskPanel.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-deck-step]');
      if (!b || b.disabled) return;
      show(at + parseInt(b.getAttribute('data-deck-step'), 10));
    });

    /* a link from a book can open a project sitting on another page */
    window.__deskReveal = function (key) {
      for (var k = 0; k < decks.length; k++) {
        if (decks[k].querySelector('[data-project="' + key + '"]')) { show(k); return; }
      }
    };
    enterHooks.push(function (id) { if (id === 'escritorio') show(0); });
    show(0);
  })();

  /* Focus rings are for people who cannot see where the pointer is. Mark the
     document while the reader is on the keyboard and drop the mark the moment a
     pointer is used, so clicking the yellow sign never leaves a ring behind on
     whatever the scene was entered from. */
  (function () {
    var root = document.documentElement;
    var kbKeys = { Tab: 1, Escape: 1, Enter: 1, ' ': 1, ArrowLeft: 1, ArrowRight: 1,
                   ArrowUp: 1, ArrowDown: 1 };
    addEventListener('keydown', function (e) {
      if (kbKeys[e.key]) root.classList.add('kb');
    }, true);
    addEventListener('pointerdown', function () { root.classList.remove('kb'); }, true);
  })();

  /* ---- the language switch ----
     Two kinds of tagged element: data-t carries plain text, data-th carries a
     run that has inline markup in it. Both come from I18N, which the build
     wrote from contenido.json, so neither is reader-supplied - nothing here is
     putting a stranger's HTML into the page.

     Everything the sheet renders is rebuilt rather than translated in place,
     because those strings live inside generated markup, not in the DOM. */
  var langBtn = document.getElementById('lang');

  function applyLang() {
    document.documentElement.lang = lang;
    var i, els = document.querySelectorAll('[data-t]');
    for (i = 0; i < els.length; i++) {
      var v = pick(I18N[els[i].getAttribute('data-t')]);
      if (typeof v === 'string') els[i].textContent = v;
    }
    els = document.querySelectorAll('[data-th]');
    for (i = 0; i < els.length; i++) {
      var h = pick(I18N[els[i].getAttribute('data-th')]);
      if (typeof h === 'string') els[i].innerHTML = h;
    }
    if (langBtn) {
      langBtn.textContent = tr('ui.lang_label');
      langBtn.setAttribute('aria-label',
        lang === 'en' ? 'Ver en espanol' : 'View in English');
    }
    hint.textContent = current ? tr('ui.hint_salir')
                               : (started ? tr('ui.hint_room') : tr('ui.hint_entrar'));
    /* a sheet that is open is showing generated markup, so re-render it */
    if (dtOpen) {
      if (dtBook) openDetail(BOOKS[dtBook].name, bookHtml(dtBook, dtPage));
      else if (dtProject) openDetail(pick(PROJECTS[dtProject].name), projectHtml(dtProject));
    }
    /* the peek card on the shelf is filled on hover from BOOKS; clear it so the
       next hover refills it in the language we just switched to */
    var bcLine = document.getElementById('bc-line');
    if (bcLine && bcLine.dataset && bcLine.dataset.key) bcLine.dataset.key = '';
  }

  if (langBtn) {
    langBtn.addEventListener('click', function () {
      lang = (lang === 'en') ? 'es' : 'en';
      applyLang();
    });
  }

  /* ---- lockers: one hobby behind each door ---- */
  Array.prototype.forEach.call(document.querySelectorAll('[data-locker]'), function (lk) {
    lk.setAttribute('role', 'button');
    lk.setAttribute('tabindex', '0');
    var name = (lk.querySelector('.lk-name') || {}).textContent || 'casillero';
    lk.setAttribute('aria-label', 'Abrir el casillero de ' + name.trim());
    lk.setAttribute('aria-expanded', lk.classList.contains('open') ? 'true' : 'false');
    lk.style.cursor = 'pointer';
  });

  function toggleLocker(lk) {
    var open = !lk.classList.contains('open');
    lk.classList.toggle('open', open);
    lk.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  /* ---- the shelf card follows whichever spine you are pointing at ---- */
  (function () {
    var card = document.getElementById('book-card');
    if (!card) return;
    var nameEl = document.getElementById('bc-name');
    var yearsEl = document.getElementById('bc-years');
    var lineEl = document.getElementById('bc-line');
    var lvlEl = document.getElementById('bc-lvl');
    function show(key) {
      var b = BOOKS[key];
      if (!b) return;
      card.style.setProperty('--acc', b.acc);
      nameEl.textContent = b.name;
      yearsEl.textContent = b.years;
      lineEl.textContent = b.line;
      lvlEl.innerHTML = bars(b.level, 'on');
    }
    var spines = document.querySelectorAll('#estante [data-book]');
    Array.prototype.forEach.call(spines, function (el) {
      var key = el.getAttribute('data-book');
      el.setAttribute('aria-label', 'Abrir el libro de ' + (BOOKS[key] ? BOOKS[key].name : key));
      el.addEventListener('pointerenter', function () { show(key); });
      el.addEventListener('focus', function () { show(key); });
    });
    if (spines.length) show(spines[0].getAttribute('data-book'));
  })();

  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-dt-close]')) { closeDetail(); return; }
    var pg = e.target.closest('[data-page]');
    if (pg) { turnPage(parseInt(pg.getAttribute('data-page'), 10)); return; }
    var ob = e.target.closest('[data-open-book]');
    if (ob) { switchScene('estante'); openBook(ob.getAttribute('data-open-book')); return; }
    var op = e.target.closest('[data-open-project]');
    if (op) { switchScene('escritorio'); openProject(op.getAttribute('data-open-project')); return; }
    var bk = e.target.closest('[data-book]');
    if (bk) { openBook(bk.getAttribute('data-book')); return; }
    var pj = e.target.closest('[data-project]');
    if (pj) { openProject(pj.getAttribute('data-project')); return; }
    var lk = e.target.closest('[data-locker]');
    if (lk) { toggleLocker(lk); }
  });

  document.addEventListener('keydown', function (e) {
    var lk = e.target.closest && e.target.closest('[data-locker]');
    if (lk && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      toggleLocker(lk);
      return;
    }
    if (!dtOpen) return;
    if (e.key === 'ArrowRight' && dtBook) { turnPage(1); return; }
    if (e.key === 'ArrowLeft' && dtBook) { turnPage(-1); return; }
    /* keep Tab inside the sheet: everything behind it is inert while it is up,
       so letting focus walk out there would strand the keyboard */
    if (e.key !== 'Tab') return;
    var f = dtCard.querySelectorAll('button:not(:disabled), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
    if (!f.length) return;
    var first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  });

  /* ---- la mochila: shut until you touch it ----
     The lid is hinged along its own top edge and throws itself over the back,
     which is how a real flap moves; only then does what is inside come up out
     of the mouth and the six things lay themselves out. Toggling the class is
     all the JS does — every frame of it is CSS, so a second click reverses the
     whole thing for free. */
  (function () {
    var panel = document.getElementById('mochila');
    if (!panel) return;
    var stage = panel.querySelector('[data-bagstage]');
    var btn = panel.querySelector('[data-bag]');
    if (!stage || !btn) return;

    function set(open) {
      stage.classList.toggle('open', open);
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      btn.setAttribute('aria-label', open ? 'cerrar la mochila' : 'abrir la mochila');
    }
    btn.addEventListener('click', function () {
      set(!stage.classList.contains('open'));
    });
    enterHooks.push(function (id) { if (id === 'mochila') set(false); });
  })();

  /* ---- the drawing sheet: session-only, nothing is persisted anywhere ---- */
  window.__drawing = false;
  (function () {
    var panel = document.getElementById('caballete');
    if (!panel) return;
    var cv = panel.querySelector('#draw-canvas');
    if (!cv || !cv.getContext) return;
    var ctx = cv.getContext('2d');

    var ink = '#17130f', size = 18, erasing = false, drawing = false, last = null;

    /* What is in your hand, said in words as well as in colour. A swatch on its
       own is ambiguous once your eyes have been on the sheet for a while, and
       the black crayon was the worst of them — its selected marker was drawn in
       the same black, so nothing on screen told you it was the one. */
    var handDot = panel.querySelector('#hand-dot');
    var handTxt = panel.querySelector('#hand-txt');
    function updateHand() {
      window.__inkNow = erasing ? null : ink;
      setNibInk(current);
      if (!handDot || !handTxt) return;
      var btn = null, i;
      for (i = 0; i < inkBtns.length; i++) {
        if (inkBtns[i].getAttribute('data-ink') === ink) { btn = inkBtns[i]; break; }
      }
      handDot.style.background = erasing ? '#f7f1df' : ink;
      handTxt.textContent = erasing
        ? 'en la mano: la goma'
        : 'en la mano: ' + (btn ? btn.getAttribute('data-name') : 'crayón');
    }

    function setSelected(list, el) {
      list.forEach(function (b) { b.classList.remove('sel'); });
      if (el) el.classList.add('sel');
    }
    var inkBtns = [].slice.call(panel.querySelectorAll('[data-ink]'));
    var sizeBtns = [].slice.call(panel.querySelectorAll('[data-size]'));
    var eraserBtn = panel.querySelector('[data-tool="eraser"]');

    var lastInkBtn = inkBtns[0];
    inkBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        ink = b.getAttribute('data-ink');
        erasing = false;
        lastInkBtn = b;
        if (eraserBtn) eraserBtn.classList.remove('sel');
        setSelected(inkBtns, b);
        updateHand();
      });
    });
    sizeBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        size = parseFloat(b.getAttribute('data-size'));
        setSelected(sizeBtns, b);
      });
    });
    if (eraserBtn) eraserBtn.addEventListener('click', function () {
      erasing = !erasing;
      eraserBtn.classList.toggle('sel', erasing);
      /* turning the eraser off has to put the previous crayon back in hand,
         otherwise the palette shows nothing selected while you draw in ink */
      setSelected(inkBtns, erasing ? null : lastInkBtn);
      updateHand();
    });
    var clearBtn = panel.querySelector('[data-action="clear"]');
    if (clearBtn) clearBtn.addEventListener('click', function () {
      ctx.clearRect(0, 0, cv.width, cv.height);
    });

    /* map viewport coords to canvas pixels through whatever scale the stage is at */
    function pt(e) {
      var r = cv.getBoundingClientRect();
      return { x: (e.clientX - r.left) / r.width * cv.width,
               y: (e.clientY - r.top) / r.height * cv.height };
    }

    /* crayon look: several jittered low-alpha dabs per step, so edges stay waxy
       and uneven instead of reading as a smooth vector stroke */
    function dab(x, y, w) {
      for (var i = 0; i < 3; i++) {
        ctx.globalAlpha = erasing ? 1 : 0.22 + Math.random() * 0.12;
        ctx.beginPath();
        ctx.arc(x + (Math.random() - 0.5) * w * 0.35,
                y + (Math.random() - 0.5) * w * 0.35,
                w * (0.42 + Math.random() * 0.16), 0, 6.2832);
        ctx.fill();
      }
    }

    function stroke(a, b) {
      var w = size * 2; /* canvas is 2x the CSS box */
      ctx.globalCompositeOperation = erasing ? 'destination-out' : 'source-over';
      ctx.fillStyle = erasing ? '#000' : ink;
      var dx = b.x - a.x, dy = b.y - a.y;
      var steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / (w * 0.25)));
      for (var i = 1; i <= steps; i++) {
        dab(a.x + dx * (i / steps), a.y + dy * (i / steps), w);
      }
      ctx.globalAlpha = 1;
      ctx.globalCompositeOperation = 'source-over';
    }

    cv.addEventListener('pointerdown', function (e) {
      drawing = true;
      window.__drawing = true;
      last = pt(e);
      stroke(last, last);
      if (cv.setPointerCapture) { try { cv.setPointerCapture(e.pointerId); } catch (err) {} }
      e.preventDefault();
    });
    cv.addEventListener('pointermove', function (e) {
      if (!drawing) return;
      var p = pt(e);
      stroke(last, p);
      last = p;
    });
    function stop() { drawing = false; window.__drawing = false; last = null; }
    cv.addEventListener('pointerup', stop);
    cv.addEventListener('pointercancel', stop);
    window.addEventListener('pointerup', stop);
    window.addEventListener('blur', stop);

    updateHand();
  })();

  /* ---- crayon that follows the pointer and scribbles on the paper ---- */
  if (!reduce) {
    var INKS = ['#ff3d8b', '#ffcf2d', '#1b4fd8', '#0aa85f', '#ff6b2c'];
    var canvas = document.getElementById('trail');
    var ctx = canvas.getContext('2d');
    var nib = document.getElementById('nib');
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var pts = [], ink = 0, sinceSwap = 0;

    function size() {
      canvas.width = window.innerWidth * dpr;
      canvas.height = window.innerHeight * dpr;
      canvas.style.width = window.innerWidth + 'px';
      canvas.style.height = window.innerHeight + 'px';
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    size();
    window.addEventListener('resize', size);

    document.addEventListener('pointermove', function (e) {
      nib.style.opacity = '1';
      nib.style.transform = 'translate(' + e.clientX + 'px,' + e.clientY + 'px)';
      /* while drawing on the sheet the real stroke is the feedback — a decorative
         trail on top of it would read as a second, ghostly line */
      if (window.__drawing) return;
      /* In the drawing room the trail stops cycling through the palette and
         takes the colour actually in your hand. A rainbow tail while you hold
         the yellow crayon reads as if the page were painting itself. */
      pts.push({ x: e.clientX, y: e.clientY, life: 1,
                 ink: (current === 'caballete' && window.__inkNow)
                        ? window.__inkNow : INKS[ink] });
      if (pts.length > 140) pts.shift();
      if (++sinceSwap > 26) { sinceSwap = 0; ink = (ink + 1) % INKS.length; }
    });

    document.addEventListener('pointerleave', function () { nib.style.opacity = '0'; });

    /* confetti burst for the easter eggs — little squares tumbling under gravity */
    var bits = [];
    window.__confettiBurst = function (x, y, count) {
      for (var i = 0; i < count; i++) {
        var a = Math.random() * Math.PI * 2, s = 2.5 + Math.random() * 5;
        bits.push({
          x: x, y: y, vx: Math.cos(a) * s, vy: Math.sin(a) * s - 3,
          rot: Math.random() * Math.PI, vr: (Math.random() - 0.5) * 0.4,
          size: 4 + Math.random() * 5, life: 1, ink: INKS[(Math.random() * INKS.length) | 0]
        });
      }
    };

    (function frame() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (var i = 1; i < pts.length; i++) {
        var a = pts[i - 1], b = pts[i];
        if (b.life <= 0) continue;
        ctx.globalAlpha = Math.max(0, b.life) * 0.5;
        ctx.strokeStyle = b.ink;
        ctx.lineWidth = 3 + 7 * b.life;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
        b.life -= 0.012;
      }
      ctx.globalAlpha = 1;
      while (pts.length && pts[0].life <= 0) pts.shift();

      for (var j = bits.length - 1; j >= 0; j--) {
        var p = bits[j];
        p.vy += 0.16; p.x += p.vx; p.y += p.vy; p.rot += p.vr; p.life -= 0.014;
        if (p.life <= 0) { bits.splice(j, 1); continue; }
        ctx.save();
        ctx.globalAlpha = Math.max(0, p.life);
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.ink;
        ctx.fillRect(-p.size / 2, -p.size / 2, p.size, p.size);
        ctx.restore();
      }
      ctx.globalAlpha = 1;

      requestAnimationFrame(frame);
    })();
  }

  /* Paint the labels once at start. The markup already says the right
     thing in English, so this is really just to fill the hint and the
     toggle - but running the same path means there is only one. */
  applyLang();
})();
</script>
"""


if __name__ == "__main__":
    sys.exit(main())
