# Icons

`lucide.svg` holds every icon the app uses, from [Lucide](https://lucide.dev) 0.545 (ISC licence, see `LICENSE`).

Use one with `{% load ui %}{% icon "bell" %}`. To add one, open the icon on lucide.dev, copy what is
inside its `<svg>` tag and paste it here as `<symbol id="name" viewBox="0 0 24 24">...</symbol>`.

`app/` holds the icons of the installed app, drawn from `static/img/icon.svg` (the flag of the brand mark):
`icon-192` and `icon-512` with round corners, `maskable-512` and `apple-touch-icon` up to the edge because
the phone cuts the shape itself, and `badge-96`, the white shape that Android shows in the status bar.
