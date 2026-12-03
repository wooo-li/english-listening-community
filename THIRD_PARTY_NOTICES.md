# Third-party components

The [Apache-2.0 license](LICENSE) covers project-owned source. The complete
application combined with Mutagen is distributed under [GNU GPL version 3](COPYING)
conditions, using Mutagen's upstream GPL-2.0-or-later permission to select GPLv3.
This does not relicense Mutagen or the other components as Apache-2.0. See
[LICENSING.md](LICENSING.md) for the distribution policy and scope of each grant.

This inventory does not replace component license texts, attribution or the
corresponding source required for a particular binary/image distribution.

## Python runtime dependencies

The following inventory was checked against the distribution metadata for the
versions pinned in `requirements.txt`. License expressions are upstream metadata;
read each component's own license and notices for the controlling terms.

| Component | Version | Declared license | Upstream source / license |
| --- | --- | --- | --- |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 | [Source](https://github.com/aio-libs/aiohappyeyeballs), `LICENSE` |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | [LICENSE.txt](https://github.com/aio-libs/aiohttp/blob/v3.14.5/LICENSE.txt), including bundled [llhttp MIT license](https://github.com/aio-libs/aiohttp/blob/v3.14.5/vendor/llhttp/LICENSE) |
| aiosignal | 1.4.0 | Apache-2.0 | [Source](https://github.com/aio-libs/aiosignal), `LICENSE` |
| attrs | 26.1.0 | MIT | [Source](https://github.com/python-attrs/attrs), `LICENSE` |
| frozenlist | 1.8.0 | Apache-2.0 | [Source](https://github.com/aio-libs/frozenlist), `LICENSE` |
| idna | 3.20 | BSD-3-Clause | [Source](https://github.com/kjd/idna), `LICENSE.md` |
| multidict | 7.2.1 | Apache-2.0 | [Source](https://github.com/aio-libs/multidict), `LICENSE` |
| Mutagen | 1.48.1 | GPL-2.0-or-later | [Source](https://github.com/quodlibet/mutagen), `COPYING`; [upstream licensing statement](https://mutagen.readthedocs.io/en/latest/) |
| paho-mqtt | 2.1.0 | EPL-2.0 OR BSD-3-Clause | [Source](https://github.com/eclipse-paho/paho.mqtt.python), `LICENSE.txt` |
| propcache | 0.5.4 | Apache-2.0 | [Source](https://github.com/aio-libs/propcache), `LICENSE` and `NOTICE` |
| yarl | 1.25.1 | Apache-2.0 | [Source](https://github.com/aio-libs/yarl), `LICENSE` and `NOTICE` |

Mutagen is intentionally retained as a direct runtime dependency for audio
inspection and tag supplementation. Its upstream license remains GPL-2.0-or-later;
the application combination uses GPL version 3, whose text is included as
[COPYING](COPYING). An installed combination is not Apache-only merely because
Mutagen was installed separately or this repository publishes source.

`aiohttp` also contains MIT-licensed llhttp material. The `OR` in Paho's declared
license is an alternative, while aiohttp's `AND` expression identifies multiple
applicable licenses. Preserve upstream attribution and license files when
redistributing those components.

## Bundled v2 browser receiver

The v2 receiver candidate includes the generated browser module
[`receiver-sdk.js`](listening/static/receiver-sdk.js), built from the pinned
inputs in [`tools/receiver-build`](tools/receiver-build/README.md). The inspected
bundle is **154,532 bytes**; its SHA-256, SDK version and codec inventory are
recorded in [`bundle.json`](tools/receiver-build/bundle.json). This describes the
repository artifact, not a published application image or a NAS deployment.

The following component versions and license declarations were read from the
installed package metadata used by that build:

| Bundled component | Version | Declared license | Upstream source |
| --- | --- | --- | --- |
| `@sendspin/sendspin-js` | 6.0.0 | Apache-2.0 | [Sendspin SDK](https://github.com/Sendspin/sendspin-js) |
| `@noble/ciphers` | 2.4.0 | MIT | [Noble ciphers](https://github.com/paulmillr/noble-ciphers) |
| `@noble/curves` | 2.4.0 | MIT | [Noble curves](https://github.com/paulmillr/noble-curves) |
| `@noble/hashes` | 2.4.0 | MIT | [Noble hashes](https://github.com/paulmillr/noble-hashes) |

Full copies of these four packages' license texts and their included copyright
notices accompany the module in
[`receiver-sdk.LICENSES.txt`](listening/static/receiver-sdk.LICENSES.txt).
Keep that file with the bundle when packaging or redistributing it; the bundle's
minified JavaScript does not carry those complete texts inline. These third-party
implementations retain their own licenses and are not project-owned Apache source.

The build uses Node.js 24 or later and esbuild 0.27.0 (MIT). The lockfile also
contains the SDK's declared `opus-encdec` 0.1.1 dependency (MIT), which can be
installed as a build input. The production build substitutes a project-owned
failure stub for `opus-encdec/` imports: **Opus codec implementations and their
WASM binaries are not included in this bundle**. The receiver advertises FLAC/PCM;
FLAC decoding uses the browser's audio decoder and PCM decoding is JavaScript.
Do not treat the lockfile's complete install tree as the runtime bundle inventory.

The generated assets are served locally by the application. They require no
Node.js process, npm installation, external CDN or codec download at runtime.
The SDK adapter's two upstream `@internal` accessors and the required upgrade
checks are documented in the [build guide](tools/receiver-build/README.md).
The application's existing Mutagen/GPL combination policy is unchanged.

## Development tools and external services

The development lockfile records `@playwright/test`, `playwright` and
`playwright-core` 1.65.0 under Apache-2.0, and `pngjs` 7.0.0 under MIT. Their upstream
projects are [Playwright](https://github.com/microsoft/playwright) and
[pngjs](https://github.com/pngjs/pngjs). Downloaded browser binaries carry additional
upstream licenses. These tools are installed for tests rather than vendored here.

The isolated [browser receiver experiment](tools/browser-receiver-poc/README.md)
has its own npm lockfile, also reused by the test-only 2.0 Web receiver
harness in `tools/v2-feasibility/web-receiver`. Its inspected package metadata declares
`@sendspin/sendspin-js` 6.0.0 as Apache-2.0; `@noble/ciphers`, `@noble/curves` and
`@noble/hashes` 2.4.0, `opus-encdec` 0.1.1 and esbuild 0.27.0 as MIT. It reuses
Playwright 1.65.0 for browser checks. This is the historical experiment's
dependency inventory. Its generated bundles and node_modules remain excluded.
The production v2 bundle is a separate, committed artifact with the narrower
inventory and adjacent license file above; the experiment's dependencies do not
imply that Opus/WASM is included there.

Home Assistant, Music Assistant and Mosquitto are external
components, not original source covered by this project's Apache license. Their
images and packages retain upstream terms and notices.

The locally built application image also contains Python, its base operating
system and FFmpeg packages/libraries. FFmpeg's licensing depends on build options;
inspect the actual image with `ffmpeg -L` and consult
[FFmpeg's legal documentation](https://ffmpeg.org/legal.html). A Python requirements
inventory does not describe all operating-system or codec dependencies in an image.

## Distribution policy

The initial release path provides source and local-build instructions. It does
not automatically publish a prebuilt application image. The browser SDK bundle
above is an explicitly vendored exception to the Python dependency install
model, with its pinned build recipe and third-party license texts. The GPLv3
conditions for the combined application still apply; this release format is not
a licensing exception.

Before distributing an image, binary bundle or modified dependency, inventory the
actual artifact and preserve the component copyrights, license texts and notices.
Prepare corresponding source for the exact GPL-covered combination, including
necessary modifications and build/install scripts, through a distribution method
permitted by GPLv3. Do not assume that a link to an upstream project homepage or
only this repository's source satisfies the requirements for every bundled
component. The artifact's base OS, Python runtime, codec build and selected service
images must be included in the review. See [LICENSING.md](LICENSING.md).

This table is a maintenance inventory, not a complete redistribution package or a
guarantee that an unreviewed artifact complies with every applicable license.

When dependencies change, update this inventory from the installed package
metadata and upstream license files. Do not remove third-party copyright or
attribution files merely because their names differ from this project's license.
Audio uploaded by an operator is not part of this source distribution.

The optional host-speaker setup downloads the separately distributed native
[Sendspin CLI 1.0.1](https://github.com/Sendspin/sendspin-cpp-cli/releases/tag/v1.0.1).
The Mac installer checks the release archive digest and installs its upstream
license beside the executable. The source checkout does not contain this binary.

## Spoken prompts

The six recordings in `listening/static/announcements/` combine the original
piano and harp prelude *Ripples* with project-authored prompts. The prelude
was rendered using the Apple Yamaha Grand Piano samples and the MS Basic
harp in MuseScore 4. The Mandarin voice is Microsoft Xiaoxiao
(`zh-CN-XiaoxiaoNeural`) and the English voice is Microsoft Ana
(`en-US-AnaNeural`), synthesized using Microsoft's Edge online read-aloud
service. The local 2.2 build plays the finished MP3s offline.

### Distribution review for the local 2.2 recordings

- **Spoken recordings.** Microsoft's Azure terms describe output rights for the paid Azure TTS service. These particular recordings were made through Edge Read Aloud. The Azure provision does not establish a redistribution grant for those Edge recordings. Keep them in the private preview pending written permission covering downloadable recordings, or regenerate the approved scripts through a service with documented rights for the intended release. Retain the applicable terms and generation records. [Microsoft Product Terms, Text-to-Speech Services](https://www.microsoft.com/licensing/terms/product/MicrosoftAzureServices/all)
- **Piano.** Apple permits distribution of original soundtracks made with the included instruments and restricts distributing the underlying sample content as standalone assets or repackaged samples. The MP3s contain the rendered composition with speech. The source sample bank is excluded. [Apple's guidance for Logic Pro sample content](https://support.apple.com/en-us/101908)
- **Harp.** The installed MuseScore 4 MS Basic bank includes the following attribution and license. The shipped cue contains a rendered performance. The bank is excluded from the package.

<details><summary>MS Basic upstream notice</summary>

# MuseScore_General.sf2
---

Current version: 0.2  13th May 2020

This is a scaled-down version of **MuseScore_General-HQ.sf2** that replaces some of the larger instruments to save memory and CPU on older PCs. This SoundFont is currently a work-in-progress. Detailed information on presets and sample sources used can be found in "MuseScore_General_Sample_Sources.csv". All instruments without attribution are still using samples from FluidR3Mono.

FluidR3 (original version) by Frank Wen Copyright (c) 2000-02

Mono conversion (FluidR3Mono) by Michael Cowgill Copyright (c) 2014-17

Adaptation for MuseScore_General.sf2 by S. Christian Collins Copyright (c) 2018-19

Temple Blocks instrument provided by Ethan Winer Copyright (c) 2002

Drumline Cymbals provided by Michael Schorsch Copyright (c) 2016

MuseScore_General.sf2 is shared under the MIT license as described in COPYING, as was FluidR3Mono and FluidR3 before it.

The COPYING and README files from the original FluidR3GM file are now displayed here for reference.

The acknowledgements and copyright notices above must be included in any derivative work.


README
---

Fluid (R3) SoundFont

Copyright (c) 2000-2002, 2008 Frank Wen <getfrank@gmail.com>

I hereby release Fluid under the MIT license, as described in COPYING.


Thanks to Toby Smithe for helping to get Fluid included in Ubuntu.

This package, of course, is the original Release 3 of Fluid.


Fluid was constructed in part from samples found in the public domain that I
edited/cleaned/remixed/programmed and largely from recordings of my own and
in conjunction with the people below who helped along the way:

Suren M. Seron
Scott Hanan
Steve Aupperle
Chris Gillman
Alex Taubr
Chris Prola
Andrew Klenk
Winfried Hubbe
Dylan
Tim
Gort
Uros Katic
Ethan Winer (http://www.ethanwiner.com)


It's obviously been a few years since the project, but its nice to see that
people are still enjoying my work and getting good use out of it.  As always,
I'd like to hear some work done with Fluid so email me, or just email me to
say hello and tell me what is going on in the computer musician world.
Who knows, maybe I'll kick start this project again? ;)


COPYING
---

Mono version:  Copyright (c) 2014-16 Michael Cowgill
Copyright (c) 2000-2002, 2008 Frank Wen <getfrank@gmail.com>

Permission is hereby granted, free of charge, to any person
obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use,
copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following
conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
OTHER DEALINGS IN THE SOFTWARE.

</details>
