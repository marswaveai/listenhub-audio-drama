# Staging: Making Figures Belong in the Plate

A stage can render perfectly — deterministic, no blank frames, no broken images — and still look
broken to anyone watching. What breaks is **scale and ground contact**: the character stands at the
wrong size for the room, floats a hand's width above the floor, duplicates furniture the plate
already draws, or changes size between two shots that share the same background.

Those are invisible to every automated guard in this skill, because they are not rendering bugs.
They are composition bugs, and they come from placing actors by eye in pixels. This document is the
discipline that prevents them.

## The one rule that prevents most of it

**A plate is a place with a scale. Find a landmark whose real height you know, turn it into pixels
per metre, and then express every actor in metres.**

Never pick `maxHeight` because it looked about right in a thumbnail. Do this instead:

```bash
# A door in the plate spans y=300..1010 and a door is ~2.1 m tall
python3 scripts/stage_audit.py measure \
  --plate my-drama/assets/img/bg_room.png \
  --landmark 640,300,880,1010 \
  --object-height 2.1 --human-height 1.72
# -> {"px_per_meter": 338.1, "maxHeight": 582, "bottom": 70, "centerX": 760}
```

`maxHeight` is the actor's height in pixels; `bottom` is `1080 - y_of_ground_at_that_spot`, so the
figure's feet land exactly on the ground line instead of hovering. Paste both numbers into
`drama.json`. If the character is kneeling, sitting, or on a bed, measure their *seated* height
instead of 1.72 m — a seated adult is roughly 0.85–0.95 m from seat to crown.

Useful landmark heights: door 2.0–2.1 m, standing adult 1.70–1.75 m, seated adult 0.90 m,
bed surface 0.5 m, tent ridge 2.5–3.0 m, wine jar 0.5 m, horse withers 1.5 m.

## Four traps that produce "the characters don't fit"

### 1. Same plate, two character sizes

Reusing one background across scenes is efficient, and it is where the worst jump comes from: scene
A at 520 px and scene B at 655 px on the *same* picture makes the character visibly grow between
two shots of the same place. The camera exists for this. Keep one px/m per plate and vary
`camera.fromScale` / `toScale` / `panStartX` / `panEndX` instead.

`stage_audit.py audit` fails the build on this (`scale_jump_same_plate`).

### 2. The actor carries furniture the plate already draws

A "reclining on a sickbed, quilt over the legs" cutout placed on a plate that already has a bed
with sheets gives two beds, a quilt on top of a made bed, and a body sliced where the pasted quilt
ends. Pick one:

- Plate has the furniture, actor is the person only (torso, or a figure whose lower body is
  genuinely hidden behind the drawn furniture), or
- Actor carries the furniture (quilt, chair, bedding) and the plate must NOT draw it.

Decide before generating art. It cannot be fixed at composition time.

### 3. Feet in the air

`bottom` is distance from the bottom of the frame, and the ground line under a character is almost
never the bottom of the picture. A figure kneeling 145 px up needs `bottom: 145` *at the ground
line*, not at a number that happens to look right next to the bed. Turn `groundShadow` on and let it
sit at the same y — a shadow that touches the ground while the robe does not is the clearest tell.

### 4. An insert card bigger than the actor

A "card" insert is a picture-in-picture that supports a line. At 980×600 with a 0.42 scrim it
blanks the actor behind it. Defaults are now 720×460 with a 0.22 scrim; if the actor is under the
card, move the actor or pass a smaller `cardWidth` / `cardHeight`. Cards that cover more than a
quarter of the figure fail the audit (`insert_covers_actor`).

## White costumes: the cutout trap behind "transparent robe" and "severed body"

A white-robed character generated on a **white plate** cannot be keyed reliably: the flood fill runs
from the border straight into the cloth, so the garment goes semi-transparent (you see the room
through it) and the silhouette breaks into pieces. It looks like a compositing or z-index bug. It is
an art-generation decision made an hour earlier.

Ask for a **flat neutral grey plate** instead, in the same prompt:

```
背景为纯中性中灰色（#8F8F8F）完全平涂，不画任何场景、家具、阴影、渐变、文字、印章或边框
```

Then cut with `unwhite` (threshold 12–20) and `despeckle`, and leave `remove_holes` off — hole
removal is for a deliberate see-through gap (between an arm and a staff), never for garments.

Regenerating the pose on grey takes a minute and is far cheaper than trying to rescue a white plate.

## The audit before any render

```bash
python3 scripts/stage_audit.py audit --project my-drama
```

It checks what is mechanically checkable — oversized actors, off-frame placement, missing ground
contact, cards covering figures, figures standing inside each other, scale jumps on a shared plate —
then renders one beat per scene with a 100 px grid into `review/audit/sheet_*.png`.

**Then look at the sheets.** The checks cannot see proportion; only you can. The questions that
matter, in order:

1. If a person walked into this place, would they be that tall next to that door or bed?
2. Are the feet on the floor the plate implies, and does the shadow agree?
3. Is there one bed, one chair, one lantern — or two?
4. Does anything cover the face or hands of the person speaking?
5. Do both figures in the shot share one perspective (not one near the wall, one on the ceiling)?

Only after that does a preview or a render make sense. Fixing staging after an hour-long render has
finished is the expensive way to learn this.
