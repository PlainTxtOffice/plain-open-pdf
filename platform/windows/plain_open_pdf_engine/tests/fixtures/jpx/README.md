# JPEG 2000 Test Files

Small pictures for `src/filter/jpx_tests.rs` and `tests/jpx.rs`. They were
made on 2026-12-09 with ImageMagick 7.1.2 (OpenJPEG 2.5.4) and with the
JPEG 2000 encoder of FFmpeg, which is a separate implementation.

`python make_sources.py` writes the source pictures. Every sample comes from
one formula, which the tests repeat, so a file that loses nothing is checked
against the formula itself. A `.rgb` or `.gray` file is ImageMagick's own
decoding of the test file with the same name, as plain bytes; the lossy files
are checked against those.

| File | Made with | What it covers |
| --- | --- | --- |
| `gray.jp2` | `magick gray-37x29.pgm -quality 100` | One component, the 5-3 wavelet |
| `rgb.jp2`, `rgb.j2k` | `magick rgb-40x30.ppm -quality 100` | The reversible color transform; a file and a bare codestream |
| `cut.jp2` | `magick rgb-40x30.ppm -quality 45` | The 5-3 wavelet with bit-planes left out |
| `deep.jp2` | `magick deep-40x30.pgm -quality 100` | Sixteen bits a sample |
| `one.jp2` | `magick gray-1x1.pgm -quality 100` | A single pixel |
| `layers-*.jp2` | `magick rgb-40x30.ppm -define jp2:quality=30,40,60 -define jp2:progression-order=<order> -define jp2:number-resolutions=3` | Three layers in each of the five packet orders; all decode to `layers.rgb` |
| `wavelet97.jp2` | `ffmpeg -pix_fmt rgb24 -pred 0 -q:v 2` | The 9-7 wavelet with quantization |
| `tiles97.jp2` | `ffmpeg -pix_fmt rgb24 -pred 0 -tile_width 16 -tile_height 16 -sop 1 -eph 1 -layer_rates 20,4,1 -prog rpcl` | Tiles, packet markers, layers |
| `tiles53.jp2` | `ffmpeg -pix_fmt rgb24 -pred 1 -tile_width 24 -tile_height 16 -prog cprl` | Tiles that lose nothing |
| `position.jp2` | `ffmpeg -pix_fmt rgb24 -pred 0 -prog pcrl -tile_width 32 -tile_height 32 -layer_rates 10,1` | An order that goes by position |
| `subsampled.jp2` | `ffmpeg -pix_fmt yuv420p -pred 0 -q:v 2` | Color components at half size, sYCC |
| `palette.jp2` | `ffmpeg -pix_fmt pal8 -pred 1` | A palette |
| `opacity.jp2` | `ffmpeg -pix_fmt rgba -pred 1` | A fourth channel that is not a color |
| `twelve.jp2` | `ffmpeg -pix_fmt gray12le -pred 1` | Twelve bits a sample |

The FFmpeg commands all start with
`ffmpeg -i rgb-40x30.ppm -frames:v 1 -c:v jpeg2000`.

These were made with the encoder of OpenJPEG 2.5.4 itself, `opj_compress`,
from the same source pictures; the commands start with
`opj_compress -i rgb-40x30.ppm`.

| File | Made with | What it covers |
| --- | --- | --- |
| `styles.jp2` | `-M 63 -n 4` | Every code-block style at once |
| `styles-lossy.jp2` | `-M 63 -I -r 8 -n 4` | The styles with the 9-7 wavelet and the irreversible color transform; checked against `styles-lossy.rgb`, from `opj_decompress` |
| `interest.jp2` | `-ROI c=0,U=12 -n 4` | A region of interest |
| `changes.j2k` | `-POC T0=0,0,1,2,3,CPRL/T0=2,0,1,4,3,RLCP -n 4` | `POC` marker segments |
| `precincts.jp2` | `-c "[16,16],[8,8]" -p PCRL -r 20,5,1 -n 4` | Small precincts, layers |
| `parts.jp2` | `-t 24,16 -TP R -r 20,5,1 -n 3` | Tiles in several tile-parts |
| `offset.jp2` | `-d 13,7 -T 5,3 -t 20,20 -n 3` | A picture and tiles away from the origin |
| `bypass-interest.jp2` | `-i gray-37x29.pgm -ROI c=0,U=8 -M 1 -n 4` | Bypass with a region of interest |

`opj_decompress` 2.5.4 does not give the source picture back for
`bypass-interest.jp2`, though the file loses nothing; FFmpeg's decoder does,
and so does this crate.

Not covered by any file here: packet headers in `PPM` and `PPT` marker
segments and the high-throughput block coder, which the decoder refuses.
