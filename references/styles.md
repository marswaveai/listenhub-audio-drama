# Art Style Presets

All machine-readable definitions live in `assets/styles.json` (style-lock prompts for Seedream 5.5, paper-puppet rim & drop-shadow specs for `prep_assets.py`, and stage/caption color palettes for `stage-engine.js`).

Pick **one** style per episode and keep its `prompt_lock_zh` (or `prompt_lock_en`) verbatim at the end of every image generation prompt so every shot feels painted by the same hand.

| Key | Name | Visual Feel | Best For | Motion Character |
|---|---|---|---|---|
| `copperplate` *(default)* | 铜版画纸偶剧场 | Victorian cross-hatched etching, aged parchment, coal black, iron grey, gaslamp ochre, subtle crimson, white paper-cut rims | Period drama, gothic suspense, mystery, fog cities | Crisp paper-puppet swaps with anticipation & settle; steady camera |
| `ink-shadow` | 水墨皮影 | Xuan paper ink wash, carved translucent leather silhouettes, indigo & vermilion accents | Wuxia, folklore, oriental myth, ghost stories | Rod-puppet joint swings, backlit lamp flicker |
| `papercut` | 彩色剪纸剧场 | Multi-layered colored cardstock diorama, torn fiber edges, soft drop shadows | Fairy tales, fables, light comedy | Pop-up folds, horizontal diorama slides, playful bounce |
| `storybook-cel` | 明亮绘本动画 | Clean warm-brown linework, luminous watercolor cel shading, dappled sunlight bokeh | Slice of life, romance, cozy stories, songs | Gentle squash-and-stretch, floating dust & petals |
| `noir-manga` | 黑白网点漫画 | High-contrast dip-pen ink, halftone screentone, deep shadows, single crimson/cyan accent | Thrillers, detective noir, action, sci-fi | Hard cuts, impact shakes, rain/speed lines |
| `woodcut` | 表现主义木刻 | Bold gouged woodblock texture, stark black-and-ivory contrast, single oxblood red | Tragedy, war, social drama, heavy history | Slow heavy pushes, slight Dutch tilt |
| `oil-storybook` | 古典厚涂油画 | Rembrandt chiaroscuro, visible impasto brushwork, warm amber candlelight | Literary classics, historical drama, epics | Slow dolly push-ins, candle flicker, dust in light beams |

## Adding a Custom Style

Append a new key to `assets/styles.json` following the exact same fields (`name`, `tagline`, `suits`, `prompt_lock_zh`, `prompt_lock_en`, `puppet`, `palette`, `motion_note`, `atmosphere`). Never name a copyrighted franchise or living artist in the style lock; describe medium, brushwork, lighting, and palette instead.
