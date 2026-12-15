"""Surprise: randomize a material for inspiration (PO8).

The manifest declares one bottom-row wheel button labelled
``Surprise``.  ``register(api)`` adds that real PKL button.  A press
uses only the shipped PKL v1 API: read the selection, apply a built-in
style and layout, set its knobs, and store the seed in the material's
numeric params.  PKL dispatches the button inside one live-edit
gesture, so one press is at most one undo step.

PKL v1 has no catalog call, so the shared pick module carries the
Reblend v0.2 built-in style, layout, and knob-range catalog.  The
pack never reaches into Reblend internals.
"""

import copy
import random

import pick

_api = None


def register(api):
    """Enable the pack and add its declared wheel button."""
    global _api
    _api = api
    api.wheel.add_bottom_button("Surprise", lambda: randomize(api))


def unregister(api):
    """Disable the pack. PKL removes the button itself."""
    global _api
    _api = None


def randomize(api, seed=None):
    """Apply one seeded Surprise to the selected object.

    ``seed`` is normally fresh for every press.  Tests and a person
    reproducing a result can pass the stored seed.  Empty scenes and
    no selection are plain status lines, never crashes.
    """
    if not api.scene.objects():
        api.ui.show_status("Surprise needs an object in the scene first.")
        return None
    object_id = api.scene.selected_id()
    if not object_id:
        api.ui.show_status("Select an object, then press Surprise.")
        return None
    if seed is None:
        seed = random.SystemRandom().randrange(1, 2**31)
    seed = int(seed)
    result = pick.pick_reblend_material(seed)
    try:
        api.materials.apply_style(object_id, result["style"], result["layout"])
    except Exception as exc:
        api.ui.show_error(
            "Surprise could not apply that material in this Reblend. "
            f"{exc}"
        )
        return None
    for name, value in result["parameters"].items():
        try:
            api.materials.set_knob(object_id, name, value)
        except Exception:
            continue
    material = copy.deepcopy(api.scene.material_of(object_id))
    params = dict(material.get("params") or {})
    params["surprise_seed"] = float(seed)
    material["params"] = params
    api.scene.set_material(object_id, material)
    api.ui.show_status(
        f"Surprise seed {seed}: {result['style']} in {result['layout']}."
    )
    return result
