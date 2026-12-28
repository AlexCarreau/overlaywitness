# Audit transparent ProRes 4444 captions

Check an exported transparent caption-only MOV before compositing it into an editing timeline. This example exercises real decoded ProRes alpha with OverlayWitness v0.2.1, not a native editor integration.

## Reproduce

In a new empty working directory, use the [v0.2.1 CLI](https://github.com/AlexCarreau/overlaywitness/releases/tag/v0.2.1) and existing FFmpeg/ffprobe with libass, `prores_ks`, and DejaVu Sans installed. No GPU or external service is required.

Create a one-second caption-only ProRes 4444 MOV with one synthetic caption:

```sh
cat > caption.ass <<'ASS'
[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: None
PlayResX: 300
PlayResY: 150

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Caption,DejaVu Sans,28,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,5,8,8,8,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
Dialogue: 0,0:00:00.25,0:00:00.75,Caption,demo,0,0,0,,Hello world
ASS

ffmpeg -v error -f lavfi -i "color=c=black@0.0:s=300x150:r=12:d=1,format=bgra" \
  -vf "ass=caption.ass:alpha=1,format=bgra" -an \
  -c:v prores_ks -profile:v 4 -pix_fmt yuva444p10le -alpha_bits 16 -n overlay.mov
```

Audit the original MOV. The expected active interval comes from the authored cue, not from looking at the generated frames:

```sh
python -m overlaywitness audit-overlay overlay.mov --stream --fps 12/1 \
  --frames 12 --active-runs 3:9 --safe 20,20,280,130 --output clean
```

Run an intentional conflict against the same movie:

```sh
python -m overlaywitness audit-overlay overlay.mov --stream --fps 12/1 \
  --frames 12 --active-runs 3:9 --safe 20,20,280,130 \
  --protect-rect 125,60,175,90 --output overlap
```

| Check | Expected |
| --- | --- |
| Clean, 12/12 observed | PASS, exit 0 |
| Conflicting region, 12/12 observed | FAIL, exit 1; protected overlap on frame indices 3–8 |

Measured on Linux with FFmpeg 7.1.6: each active frame had 2,751 visible alpha pixels; the conflicting region overlapped 722 of those pixels. The other six frames were transparent. Pixel counts can vary by font/build. Inspect `clean/receipt.json` and `overlap/receipt.json`.

## Optional independent generator

The unmodified [transparent-caption-overlays v0.1.1 source (MIT)](https://github.com/RYX2/transparent-caption-overlays/tree/c423138506ea447db8a1afb4647ade4420665ea1) was also tested with one original synthetic local word-timestamp JSON file. Its QC reported two words and 11 characters, within the configured caps; the separate ProRes pixel audit detected the intentional protected-region conflict.

After obtaining that pinned source, run from its checkout with no API keys:

```sh
printf '%s\n' '{"metadata":{"duration":1.0},"results":{"utterances":[{"words":[{"word":"Hello","start":0.25,"end":0.5},{"word":"world","start":0.5,"end":0.75}]}]}}' > ow-synthetic.json
python transparent_captions.py --speaker demo=ow-synthetic.json --output-dir ow-overlay \
  --font 'DejaVu Sans' --tail 0 --codec prores4444
```

Repeat the two audit commands above in that checkout, replacing `overlay.mov` with `ow-overlay/demo_subtitles_transparent_300x150_prores4444.mov` and using new output directory names.

The protected rectangle is in source-overlay pixel coordinates, not the destination editor's transformed timeline coordinates. If audit scope is the positioned full-frame overlay, export that separate transparent full-frame track instead. The example does not establish semantic timing, readability, composition correctness, or the authenticity of capture. DaVinci Resolve playback was not tested; this is not an official integration or endorsement.
