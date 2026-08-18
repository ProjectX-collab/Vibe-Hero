# Demo assets

`demo.gif` is the animation at the top of the README. This is how it was
made, so the next one is reproducible.

## Getting ffmpeg

`brew install ffmpeg` is the normal route, but it fails if the Xcode
licence hasn't been accepted (`sudo xcodebuild -license accept`). A
dependency-free alternative that needs neither brew nor Xcode:

```bash
pip install imageio-ffmpeg
```

```bash
python -c "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())"
```

That prints the path to a self-contained ffmpeg binary you can call
directly.

## Target

GitHub won't animate a GIF over **10 MB**; aim for **under 5 MB**. Keep it
short — 4 to 20 seconds. Nobody watches longer.

## The two things that bite

**iPhone video is HDR.** Recordings are HLG / bt2020, and converting them
naively gives a washed-out, grey GIF. Tone-map to bt709 first:

```
zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p
```

**Handheld footage compresses badly.** Camera noise means every frame
differs from the last, so the usual 256-colour palette produces a huge
file. Cutting the palette to 64 colours roughly halves the size and is
barely visible on this kind of footage — far less damaging than dropping
resolution.

## Recipe

Generate a palette from the actual footage, then apply it. Two passes,
because a one-pass GIF is both bigger and muddier.

```bash
ffmpeg -i input.mov -vf "<TONEMAP>,fps=12,scale=640:-1:flags=lanczos,palettegen=max_colors=64:stats_mode=diff" -y palette.png
```

```bash
ffmpeg -i input.mov -i palette.png -lavfi "<TONEMAP>,fps=12,scale=640:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=5" -y demo.gif
```

Replace `<TONEMAP>` with the filter chain above, or drop it entirely if
your source is already SDR.

Need to trim? `-ss` is the start and `-t` the duration; putting `-ss`
before `-i` makes the seek fast:

```bash
ffmpeg -ss 00:00:08 -t 15 -i input.mov -c copy clipped.mov
```

Still too big, in order of least to most visible damage: `max_colors=48`,
then `fps=10`, then `scale=480:-1`.

## What the current GIF is, and what it's missing

4.4s, 640px, 12 fps, 64 colours, 2.8 MB. It shows the controller being
played — the physical object is the joke, so that part lands.

It does **not** show the terminal, so a viewer can't see what's being
approved. A stronger v2 would put the guitar and the Claude Code prompt in
one frame: screen capture with a phone recording the guitar composited into
a corner, and a reject as well as an approve. A demo where everything gets
approved looks like a toy; red-fretting an `rm -rf` shows the point.
