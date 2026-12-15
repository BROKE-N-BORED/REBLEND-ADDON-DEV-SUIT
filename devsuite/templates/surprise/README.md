# Surprise

Randomize a material for inspiration. One button, one undo step.

Press Surprise (wheel, Style page, bottom row) and the selected object gets a fresh material: a random family, style, and layout, plus parameters within sane ranges. The pick is seeded, and the seed is stored, so the same seed always reproduces the same material.

Done when (from the PO8 spec):

- 10 Surprises produce at least 8 distinct materials.
- The same seed reproduces the same material.
- One undo step restores the previous material.

This is the suite's first template and its proving ground: the smallest add-on that runs the whole loop — chat, wheel button, render, test, pack. The Reblend pack is real against shipped PKL v1: it declares and adds the bottom-row Surprise button, applies a built-in v0.2 style and layout, sets the style knobs, and stores the seed in the material params. PKL has no catalog call, so the pack carries the v0.2 catalog and never reaches into Reblend internals. The Blender twin remains an honest stub; its operator does not apply a Blender material yet.
