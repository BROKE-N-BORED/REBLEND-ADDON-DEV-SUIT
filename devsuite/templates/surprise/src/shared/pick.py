"""Seeded picks for Surprise (PO8) — target-free logic.

``pick_material`` and ``pick_parameters`` are plain Python with no
Reblend or Blender dependency, so they can be tested on their own —
and so the same pick logic serves both twins. They live in
``src/shared/`` (DOSSIER.md §5.4). The Reblend entry point imports
them by flat name (``import pick``); the Blender entry point imports
them relatively (``from . import pick``), because Blender loads the
add-on as a package. Each emitter copies this file beside its own
entry point.
"""

import random


def pick_material(seed, catalog):
    """Pick a material from ``catalog``, deterministically.

    ``catalog`` is a dict of families, each with styles, each with
    layouts:

        {"families": [{"name": "Wood",
                       "styles": [{"name": "White Oak",
                                   "layouts": ["Herringbone", "Plank"]}]}]}

    Returns {"family": ..., "style": ..., "layout": ..., "seed": seed}.
    The same seed always returns the same pick; different seeds
    spread across the catalog. Raises ValueError when the catalog
    has no family, style, or layout to pick from.
    """
    families = catalog.get("families") if isinstance(catalog, dict) else None
    if not families:
        raise ValueError("The material catalog has no families to pick from.")
    rng = random.Random(seed)
    family = rng.choice(families)
    styles = family.get("styles") or []
    if not styles:
        raise ValueError(f"The family '{family['name']}' has no styles to pick from.")
    style = rng.choice(styles)
    layouts = style.get("layouts") or []
    if not layouts:
        raise ValueError(
            f"The style '{style['name']}' has no layouts to pick from."
        )
    layout = rng.choice(layouts)
    return {
        "family": family["name"],
        "style": style["name"],
        "layout": layout,
        "seed": seed,
    }


def pick_parameters(seed, knobs):
    """Pick parameter values within their sane ranges, deterministically.

    ``knobs`` maps a knob name to its (low, high) range, for example
    {"roughness": (0.0, 1.0), "scale": (0.5, 2.0)}. Returns a dict of
    name to value. The same seed always returns the same values.
    """
    rng = random.Random(seed)
    return {name: rng.uniform(low, high) for name, (low, high) in knobs.items()}


# Reblend v0.2 built-in materials, copied from the shipped PKL tree's
# public style and knob data because PKL v1 does not expose a catalog
# call. This keeps the pack standalone and inside the shipped API.
# Spacing knob ranges are the centimetres Reblend shows; the stored
# raw count is 100 divided by that spacing.
REBLEND_CATALOG = {'families': [{'name': 'wood',
               'display': 'Wood',
               'styles': [{'name': 'wood_cathedral',
                           'display': 'Cathedral oak',
                           'layouts': ['solid',
                                       'boards',
                                       'parquet',
                                       'chevron',
                                       'herringbone',
                                       'strip'],
                           'knobs': [{'param': 'rings',
                                      'low': 0.4,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 1.0,
                                      'kind': 'value'},
                                     {'param': 'wobble',
                                      'low': 0.0,
                                      'high': 10.0,
                                      'kind': 'value'}]},
                          {'name': 'wood_knotty_pine',
                           'display': 'Knotty pine',
                           'layouts': ['solid',
                                       'boards',
                                       'parquet',
                                       'chevron',
                                       'herringbone',
                                       'strip'],
                           'knobs': [{'param': 'rings',
                                      'low': 0.4,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 1.0,
                                      'kind': 'value'}]},
                          {'name': 'wood_burl',
                           'display': 'Burl',
                           'layouts': ['solid', 'boards', 'strip'],
                           'knobs': [{'param': 'rings',
                                      'low': 0.4,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 1.0,
                                      'kind': 'value'},
                                     {'param': 'wobble',
                                      'low': 0.0,
                                      'high': 16.0,
                                      'kind': 'value'}]},
                          {'name': 'wood_weathered',
                           'display': 'Weathered wood',
                           'layouts': ['solid',
                                       'boards',
                                       'parquet',
                                       'chevron',
                                       'herringbone',
                                       'strip'],
                           'knobs': [{'param': 'strength',
                                      'low': 0.0,
                                      'high': 1.0,
                                      'kind': 'value'}]}]},
              {'name': 'stone',
               'display': 'Stone and marble',
               'styles': [{'name': 'stone_granite',
                           'display': 'Granite',
                           'layouts': ['solid', 'slab'],
                           'knobs': [{'param': 'speckle',
                                      'low': 0.0,
                                      'high': 0.5,
                                      'kind': 'value'},
                                     {'param': 'blotch',
                                      'low': 0.0,
                                      'high': 0.3,
                                      'kind': 'value'}]},
                          {'name': 'stone_limestone',
                           'display': 'Limestone',
                           'layouts': ['solid', 'slab'],
                           'knobs': [{'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'}]},
                          {'name': 'stone_marble_carrara',
                           'display': 'Carrara marble',
                           'layouts': ['solid', 'slab'],
                           'knobs': [{'param': 'veins',
                                      'low': 0.0,
                                      'high': 0.8,
                                      'kind': 'value'},
                                     {'param': 'bands',
                                      'low': 5.0,
                                      'high': 100.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'warp',
                                      'low': 0.0,
                                      'high': 12.0,
                                      'kind': 'value'}]},
                          {'name': 'stone_slate',
                           'display': 'Slate',
                           'layouts': ['solid', 'slab', 'strip'],
                           'knobs': [{'param': 'layers',
                                      'low': 2.0,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 1.0,
                                      'kind': 'value'}]}]},
              {'name': 'brick',
               'display': 'Brick and concrete',
               'styles': [{'name': 'brick_stretcher',
                           'display': 'Stretcher brick',
                           'layouts': ['stretcher',
                                       'flemish',
                                       'english',
                                       'basket_weave',
                                       'herringbone'],
                           'knobs': [{'param': 'cols',
                                      'low': 10.0,
                                      'high': 50.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'rows',
                                      'low': 5.0,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'mortar',
                                      'low': 0.0,
                                      'high': 0.2,
                                      'kind': 'value'},
                                     {'param': 'variation',
                                      'low': 0.0,
                                      'high': 0.4,
                                      'kind': 'value'}]},
                          {'name': 'concrete_raw',
                           'display': 'Raw concrete',
                           'layouts': ['solid', 'slab'],
                           'knobs': [{'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'},
                                     {'param': 'pits',
                                      'low': 0.0,
                                      'high': 0.2,
                                      'kind': 'value'}]},
                          {'name': 'concrete_aged',
                           'display': 'Aged concrete',
                           'layouts': ['solid', 'slab'],
                           'knobs': [{'param': 'stains',
                                      'low': 0.0,
                                      'high': 0.6,
                                      'kind': 'value'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 0.2,
                                      'kind': 'value'}]}]},
              {'name': 'metal',
               'display': 'Metal',
               'styles': [{'name': 'metal_brushed',
                           'display': 'Brushed metal',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'streak',
                                      'low': 0.0,
                                      'high': 0.3,
                                      'kind': 'value'},
                                     {'param': 'fine',
                                      'low': 0.0,
                                      'high': 0.2,
                                      'kind': 'value'}]},
                          {'name': 'metal_rusted',
                           'display': 'Rusted metal',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'rust',
                                      'low': 0.0,
                                      'high': 0.8,
                                      'kind': 'value'},
                                     {'param': 'patches',
                                      'low': 1.0,
                                      'high': 10.0,
                                      'kind': 'value'}]},
                          {'name': 'metal_galvanised',
                           'display': 'Galvanised metal',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'spangle',
                                      'low': 5.0,
                                      'high': 50.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'}]}]},
              {'name': 'fabric',
               'display': 'Fabric and leather',
               'styles': [{'name': 'fabric_canvas',
                           'display': 'Canvas',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'threads',
                                      'low': 2.0,
                                      'high': 20.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'}]},
                          {'name': 'fabric_wool_loop',
                           'display': 'Wool loop',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'loops',
                                      'low': 2.0,
                                      'high': 25.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'}]},
                          {'name': 'fabric_leather',
                           'display': 'Worn leather',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'blotch',
                                      'low': 0.0,
                                      'high': 0.4,
                                      'kind': 'value'},
                                     {'param': 'crease',
                                      'low': 0.0,
                                      'high': 0.3,
                                      'kind': 'value'}]}]},
              {'name': 'ground',
               'display': 'Ground',
               'styles': [{'name': 'ground_lawn',
                           'display': 'Lawn',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'blades',
                                      'low': 0.0,
                                      'high': 0.4,
                                      'kind': 'value'},
                                     {'param': 'stripes',
                                      'low': 2.0,
                                      'high': 10.0,
                                      'kind': 'value'}]},
                          {'name': 'ground_soil',
                           'display': 'Soil',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'},
                                     {'param': 'clumps',
                                      'low': 5.0,
                                      'high': 50.0,
                                      'kind': 'spacing_cm'}]},
                          {'name': 'ground_sand',
                           'display': 'Sand',
                           'layouts': ['solid'],
                           'knobs': [{'param': 'ripples',
                                      'low': 2.0,
                                      'high': 20.0,
                                      'kind': 'spacing_cm'},
                                     {'param': 'strength',
                                      'low': 0.0,
                                      'high': 2.0,
                                      'kind': 'value'}]}]}]}


def pick_reblend_material(seed):
    """One deterministic Reblend Surprise, ready for the PKL API."""
    rng = random.Random(seed)
    family = rng.choice(REBLEND_CATALOG["families"])
    style = rng.choice(family["styles"])
    layout = rng.choice(style["layouts"])
    parameters = {}
    for knob in style["knobs"]:
        shown = rng.uniform(knob["low"], knob["high"])
        if knob["kind"] == "spacing_cm":
            shown = 100.0 / max(shown, 0.1)
        parameters[knob["param"]] = shown
    return {
        "family": family["name"],
        "style": style["name"],
        "layout": layout,
        "parameters": parameters,
        "seed": seed,
    }
