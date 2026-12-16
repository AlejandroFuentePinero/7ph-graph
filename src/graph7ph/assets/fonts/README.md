# Self-hosted font (v1 visual direction §3, #132, #456)

One latin-subset woff2 face, base64-embedded into the injected stylesheet by
`theme.build_css()` so the Space serves no external font request:

| File | Family | Weights | Source |
|---|---|---|---|
| `inter.woff2` | Inter | 100–900 variable | Fontsource, npm `@fontsource-variable/inter@5.3.2` |

It is licensed under the SIL Open Font License 1.1, which permits self-hosting
and redistribution; the license text and copyright notice are in `OFL.txt`
beside the font (the OFL requires each redistributed copy to carry them). It
replaced Fraunces and Hanken Grotesk on #456, the pick on #425.

Regenerate from the package's latin subset (48,368 bytes at 5.3.2):

    curl -L -o inter.woff2 \
      "https://cdn.jsdelivr.net/npm/@fontsource-variable/inter@5.3.2/files/inter-latin-wght-normal.woff2"
