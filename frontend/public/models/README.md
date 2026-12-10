# 3D character models

What to build (art direction, glTF spec, modular outfits): see `docs/CHARACTER_MODELS.md`.

Put GLB files here and list them in `models.json` by outfit look id
(lavender, pinkbomber, creamsuit, lilachoodie, midnight, sheerlilac, tealvarsity,
blackbomber, mintcardigan, butterpuffer, rosedenim, skytrack, coraloverhirt, plumcoat, sagehoodie):

```json
{
  "_anims": ["idle.glb", "walk.glb", "sit.glb", "talk.glb"],
  "lavender": "lavender.glb",
  "blackbomber": "black-bomber.glb",
  "*": "fallback.glb"
}
```

- `"*m"` / `"*f"` (optional): the model for every men's / women's look without its own file; `"*"` covers anything left.
- Looks without a model keep the built-in character, so you can add models one at a time. A model that fails to load keeps it too.
- `_anims` (optional): Mixamo movements shared by every model (same skeleton). Export Walking "In Place".
- Keep each model around 2–5 MB (compress with `gltf-transform optimize in.glb out.glb --compress meshopt --texture-compress webp`).

## Current models

| File | Look | Made with | Triangles | Clips |
|---|---|---|---|---|
| `midnight.glb` | Midnight Shirt (men, and every men's look via `*m`) | Meshy image-to-3D (meshy-t2.5 + meshy-n1), Meshy auto-rig + animations | 15.7k | Idle, Walking, Sitting_Idle, Sitting_Talking, Talking |
| `creamsuit.glb` | Cream Suit (women, and every women's look via `*f`) | same | 12.9k | same |

Each person still looks like themselves: `personalize()` in `src/world/models.ts` recolours every copy of a
shared model in the shader, skin toward the person's skin tone, hair (long hair and beards included) toward
their hair colour, and the top and trousers toward their outfit look's colours. It finds skin and hair by
growing regions over the texture from the face, the hands and the crown, so a new whole-figure model works
without extra masks. A look whose id matches the model file (`midnight`, `creamsuit`) keeps its own clothes.

Editable sources (`.gltf` + `.bin` + PNG, 2048² texture) are in `art-src/characters/meshy-*`. These are whole
figures with the clothes fused to the body, not the modular base body + garments of `docs/CHARACTER_MODELS.md`.

## Hairstyles and the island

- `"hair<n><f|m>"` (optional): the model for a hairstyle (n is the index in `HAIR` in `src/faces.ts`), for women (`f`) or men (`m`). It wins over the look. `"@name"` points at another entry.
- `"_clips": { "m": "midnight", "f": "creamsuit" }`: models without movements of their own borrow these, retargeted to their skeleton.
- `"world/<name>"`: painted models for the world: `island-base`, `soul-tree`, `tree-blossom`, `tree-green` and each venue's building (`cafe`, `games`, `bookshop`, `garden`, `cooking`, `streetfood`, `walk`, `gallery`, `sunset`, `stars`). A missing one keeps the built-in shapes.
