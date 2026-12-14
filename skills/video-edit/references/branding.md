# Flow D: branding (setting the channel style)

This flow sets the "how it looks" that is common to every video of the channel. The result is a confirmed spec with colour tokens, typefaces, size steps, caption position and layout, plus style frames.

Branding alone does not raise editing quality. With colours and typefaces settled, motion, rhythm and transitions stay as they were. Those belong to flow B, which measures references. Conversely, when editing with flow B's parts, this identity is lost entirely unless it is written separately in the requirements.

## Principles

- Do not plan each video separately. Make one identity that works for every video.
- Do not fix the direction in advance. Throwing out an adjective such as "make it cinematic" first brings back only what fits that word. Search with the themes, metaphors, colours and forms that come out of analysing the source, and choose after seeing the results.
- The bar is not looking like a common short-form template.
- A person stops to choose in three places only (★): the direction, the style frames, confirmation and the name.
- Every decision carries its basis (an analysis result or an image number on the board).
- Do not fix the sites to search in advance. When a site needs a login, stop and tell the person. If there is an agent browser environment the person has logged in to, such sites can be viewed too, and several workspaces can be opened without taking over the person's screen.
- Broad research is heavy (hundreds of images, more than an hour). If that is a burden, reduce the source kinds and the image counts, and write that you reduced them.
- The collected images are references for finding the direction. Only what you have the right to use (made by you, or allowed by its licence) goes into a result.

## 6 steps

**1. Source analysis.** Extract from a few representative videos (or source clips, scripts).

- Theme and emotion, recurring metaphors and objects, speech patterns (paradox, listing, rhetorical question, numbers, emotional peak).
- Do not stop at "it is dark" for the picture; measure the colours: `kit colors video.mp4 --n 12 --swatch swatch.png` (with `kit() { timeout 300 python3 -I <video-measure folder>/scripts/shorts_kit.py "$@"; }`; the command is described in `video-measure/references/commands.md`). Write down the colour codes and area shares of the background, the lighting and the main objects, down to the share of near-black pixels.
- From this analysis set the research criteria. Search terms on four axes (theme and emotion, metaphor and object, colour/light/texture, form), 8 or more per axis. The image score sheet (1 to 3 points) has five items: does it fit the message, does it go with the real video's picture, does it read on a vertical phone screen, is it high-end, does it work for every video.

**2. Broad research.** Look evenly at six kinds of source: moodboards and curation, design and brand cases, photography and fine art, film stills, motion and short-form, typography and editorial. Look at 60 or more images per kind and pick 25 to 40 with the score sheet. Do not let it drift into one style, and when a good result comes up, follow that artist or curator to widen the sources. If there are several browser tools, split the kinds among them and run them at the same time, within what the machine can bear.

**3. ★ Choosing the direction.** Group the collected images by similarity and pull out 3 directions. For each direction attach the concept, keywords, why it fits this channel, a board of 9 to 12 images and a preview applied to the real video's picture, and show the three directions compared on one sheet.

**4. Research per element and the design guide.** With the chosen direction, search and measure again for mood, light and colour, material, objects, typography and motion, and organise the results. The guide document holds:

- Concept and what not to do
- Colour tokens (colour code, use, area share)
- Material
- Rules for deciding when to use images, and generation rules
- Typefaces per role and size steps
- Direction of motion, camera and sound
- Treatment rules per scene type
- List of common assets, list of sources

**5. ★ Choosing the style frames.** A style frame is the finished screen pulled out as a still image before the video is made. Make 2 or 3 options in different tones, and for each option four 1080×1920 frames (vertical short-form example): a talking scene (or a representative body scene), an object/drawing scene, a section title, and the last scene. Make them with the real video's picture and real Korean captions. Before sending, check contrast (`kit contrast`) and the safe area (`kit still --safe`).

**6. ★ Confirmation and the name.** Write the chosen option at the very top of the guide document as the confirmed spec: colour tokens, typefaces, sizes, caption position, layout, texture (grain and so on). If a series name is needed, draw 5 candidates as wordmarks and choose.

## Shape of the confirmed spec

```
Colour tokens  --bg #0E1418 (background, 70%) · --ink #F4F1EA (body text) · --accent #FFC83D (emphasis keywords only)
Typefaces      body: (typeface name) bold · emphasis: (typeface name)
Size steps     small words 84px · large words 168px (on 1080×1920, vertical short-form example)
Caption        baseline y=1290, centred, at most 2 lines
Layout         no fixed element at the top · series mark 48px at top left
Texture        grain 4%
Do not         coloured text over photos, pitched sound effects, white-outlined captions
```

The values are examples (vertical short-form example). Fill in the real values from the analysis and the research.

## Handing over to editing

- Keep the confirmed spec in the channel folder, and copy it into the editing requirements document as an "identity" section ("accent colour on emphasis keywords only, overall tone per the colour tokens").
- Also write the caption style in the shape of `assets/caption_style.example.json`.
- When the colours and typefaces of the reference parts clash with the identity, the identity wins (motion and rhythm follow the parts). Legibility and contrast come before both.
