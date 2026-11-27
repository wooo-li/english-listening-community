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
