# Licensing and distribution

English Listening retains Mutagen as a direct runtime dependency. The project
uses the following component and combined-application licensing policy.

| Material | Applicable terms |
| --- | --- |
| Project-owned source, documentation, setup tools and HA cards | Apache-2.0, in [LICENSE](LICENSE) |
| The complete application combined with Mutagen | GNU GPL version 3 distribution conditions, in [COPYING](COPYING) |
| Mutagen itself | Its upstream GPL-2.0-or-later license; this combination uses the GPLv3 option |
| Other dependencies, tools and images | Their respective licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) |
| An operator's audio, private configuration and credentials | Not licensed by this repository's source-code grants |

## Project-owned source and the complete application

Copyright 2026 wooo-li. Unless a file identifies a different owner or license,
the project's original files are offered under Apache-2.0. Preserve that license,
copyright notices and [NOTICE](NOTICE) when reusing or redistributing those files.
Unmodified third-party license texts retain their own terms.

The complete English Listening application directly imports Mutagen. When
conveying this combined application, comply with GNU GPL version 3 for the work
as a whole, while retaining the Apache-2.0 license and notices for project-owned
components. This project's chosen combined-application policy is GPL-3.0-only;
it does not remove Mutagen's upstream permission to use GPL version 2 or later.
The Apache component grant continues to permit independent reuse under its own
terms. It is not an Apache-only alternative for the complete Mutagen combination.

This follows the upstream GPLv3 option and the documented compatibility between
Apache-2.0 and GPLv3. It does not claim compatibility with GPL-2.0-only. See
[Mutagen's licensing statement](https://mutagen.readthedocs.io/en/latest/), the
[Apache compatibility explanation](https://www.apache.org/licenses/GPL-compatibility)
and the [GNU library FAQ](https://www.gnu.org/licenses/gpl-faq.html#IfLibraryIsGPL).

## Package metadata

The wheel and source archive built by this repository contain project-owned
source and licensing documents, without vendoring Mutagen. The v2 Web receiver
also includes a pinned, generated Sendspin/Noble browser SDK bundle; its component
license texts accompany it in `receiver-sdk.LICENSES.txt`. Its build recipe and
inventory are described in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
The archives' `License-Expression: Apache-2.0` describes the project-owned files;
the bundled third-party implementations retain their respective licenses. It
does not characterize every dependency installed alongside the archive or the
complete installed application as Apache-only. Installing required dependencies
does not override their licenses.

The license texts and this scope explanation accompany the archives and both
application image builds. Listing GPLv3's text in an archive does not relicense
every project-owned file under GPLv3. See the
[Python packaging metadata specification](https://packaging.python.org/en/latest/specifications/core-metadata/#license-expression).

## Conveying source, packages or images

Beginning with v3.0.2, stable releases provide public Linux container images.
The tagged source contains the application's build and installation scripts.
Each release also includes a source inventory for each image architecture,
the installed Python packages' source distributions, Debian copyright notices
and version-specific Debian source links, and the actual FFmpeg configuration.

For any distribution you make:

1. Identify the exact artifact, source revision, component versions, licenses and
   any changes. Preserve upstream copyright, license and attribution material.
2. Describe the complete Mutagen application using the GPLv3 conditions above.
   Keep its Apache component notices and all applicable third-party terms.
3. For source-form works, convey the relevant source and required license notices.
   For object-code or image distributions, satisfy an applicable GPLv3 section 6
   method for Corresponding Source. That source must match the distributed work
   and include required build/install/run scripts and required component sources,
   subject to the license's actual exclusions. Provide Installation Information
   where the license requires it. A requirements list, version tag or generic
   upstream homepage alone does not establish these requirements have been met.
4. Inventory the actual image separately. Python, the OS, FFmpeg and a reused MA
   runtime introduce components beyond the Python dependency table. Evaluate the
   actual FFmpeg build options and applicable licenses. Do not assume every image
   component is covered by a System Library exclusion.
5. Verify that recipients can obtain the required corresponding material through
   the chosen distribution method. Preserve availability for the required period.

Public-source preparation is not approval to publish a binary or container image.
Image publication requires its own artifact-specific source and notice review.
Build recipes here support local builds; they are not a substitute for that review.

## Use, commercial activity and other programs

Private use does not itself require publication of private modifications under
the GPL. Commercial use and charging for distributions are permitted when the
applicable license conditions are met. Conveying the combined application or
modified versions requires the corresponding GPL compliance; offering the source
under an additional component license does not remove those obligations.

Mere co-installation on one NAS does not apply this policy to unrelated programs,
private recordings or household configuration. HA, MA and the broker
remain separately licensed services. Their actual distribution relationships must
be considered when packaging them together.

## Contributions and patents

Project-owned contributions are accepted under Apache-2.0 as described in
[CONTRIBUTING.md](CONTRIBUTING.md), with its existing patent terms. Contributors
must preserve this combined-distribution policy and identify added third-party
material. There is no additional CLA or custom patent restriction in this project.
Consult Apache-2.0 section 3 and GPLv3 section 11 for their respective patent grants
and conditions; this document does not replace either license text.

## Release procedure

Use [RELEASING](docs/RELEASING.md) to prepare source publication. Keep private
connection details, raw operational logs and backups outside source and release
artifacts. Do not represent a privacy scan or test pass as a legal warranty about
an arbitrary downstream distribution.

Installed packages and application images may carry only the licensing documents.
The complete documentation and contribution/release procedures are also available
in the [source repository](https://github.com/wooo-li/english-listening-community).
