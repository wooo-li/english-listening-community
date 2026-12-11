# Publish a stable CuckooCue release

1. Update the application version, default image references, changelog and bilingual release notes. Check download links against the asset names. Follow the [image-selection and upgrade checks](../AGENTS.md#verify-image-selection-for-each-release) with the previous release cached.
2. Merge the reviewed release PR after CI passes. Tag that commit as `v<version>` and push the tag. The [release workflow](../.github/workflows/release-image.yml) builds the amd64 and arm64 images, verifies their runtime versions and publishes a versioned, anonymously readable GHCR image.
3. Wait for the tag CI and release workflow, including the Windows packaging job. Open the draft release and check its Windows household and speaker EXEs, Mac ZIP, Linux setup DEB, both Linux speaker DEBs (amd64 and arm64), both NAS YAMLs, Compose ZIP and the two architecture-specific source archives. Check that the Compose ZIP’s `compose.web-updates.yaml` is byte-for-byte identical to the NAS web-update asset. Verify that both pin the release’s application and updater digests and that the manual YAMLs have no Docker socket mount. Review the distribution requirements in [Licensing](../LICENSING.md).
4. Publish the draft as **Latest** after verification. As a signed-out visitor, use both project homepages to open the latest release, read the installation instructions in each language and download an installer.

## Historical checklist for the first public release

This procedure prepares the first public source release. Preparation may be
completed in a private repository. Changing visibility and publishing a release
are separate, explicit maintainer actions; no CI job performs them.

### Prepared release scope

- Release: standalone 2.2.0 source, tag `v2.2.0`. Playback skips missing voice files before dispatch. The source release includes six offline MP3s covering the start of a session, the end of a session and completion of a plan in Mandarin and English. Record the reviewed commit before changing repository visibility.
- Project-owned source: Apache-2.0. Complete application with Mutagen: GPLv3
  distribution conditions. See [LICENSING](../LICENSING.md).
- Deliverable: Git repository source and local-build instructions. No image or
  binary dependency bundle is automatically uploaded by this procedure.
- No household audio, configuration, credentials, SQLite files or private
  operational backups are release assets.

### Before the public switch

1. Review and commit the final source. Check its complete history and author
   identity, not only the working tree. Run `python tools/check_public_sources.py`
   and privately compare it with any known secret values. Inspect the staged diff.
2. Confirm the version and scope of LICENSE, COPYING, LICENSING.md, NOTICE and
   THIRD_PARTY_NOTICES.md. Verify all five files are included in wheel/sdist and
   both application image recipes. Retain Mutagen and its declared upstream terms.
3. Build the wheel/source archive, inspect license metadata and contents, and
   verify the actual container's license files. Confirm application code, runtime
   dependencies, UI and private deployment state are unchanged for a packaging-only
   update. Any behavioral change needs its appropriate acceptance tests.
4. Wait for CI at the intended commit. Confirm the referenced NAS acceptance
   evidence and any later package-only verification. Do not describe historical
   tests as a fresh audible test of a changed implementation.
5. Inspect Actions logs and artifacts, release notes, tags and assets for private
   details: Actions history/logs become public when the repository does. Remove or
   replace unsuitable artifacts before publication through the normal GitHub UI/API.
6. Review the private draft release, if prepared, against its target commit.
   Keep it a draft until the maintainer decides to publish. Record any differences
   between an already-tested runtime revision and later documentation-only commits.
7. Confirm any planned patent filing/public-disclosure needs for the actual
   material being published. Unrelated future inventions do not require a custom
   exception to this project's existing licenses.

Do not infer permission to make a repository public from a request to prepare
these items. The old private development archive stays private and is not a
release source.

### At publication

Keep the install links on both README pages pointing to `/releases/latest`. Start each stable release description with its tagged ZIP download and installation guides at that same tag, in both languages. Mark the new stable release as latest.

- Explicitly change the intended new repository to public.
- Enable private vulnerability reporting and verify SECURITY's reporting route.
- Configure a main-branch rule requiring pull requests and the Python 3.13/3.14,
  UI and container CI checks; block force-push/deletion, with an explicit maintainer
  bypass if the project needs one. Do not require another human reviewer when the
  project has only one active maintainer.
- Review dependency graph/Dependabot alerts and secret scanning/push protection
  availability; enable suitable features and check the resulting status.
- Verify repository links and the source release as an unauthenticated visitor.
  Publish the reviewed release/tag at the intended commit and date the Changelog.
  A prepared draft must not point to an unreviewed later commit.

Some GitHub Free private repositories cannot enable branch rules or private
vulnerability reporting. Record them as pending-public-configuration, rather than
claiming they are enabled or changing the account's paid plan to bypass the gate.
Current feature availability must be checked when performing publication.

## Reviewing distributable images and binaries

Use an additional artifact-specific licensing/source review before uploading an
image, executable bundle or vendored dependencies. Record its digest, complete
component inventory, upstream notices, modifications, exact Corresponding Source
and build/install/run instructions. Provide source access and Installation
Information where required by the applicable licenses. Pinning a requirement or
linking a generic upstream homepage alone is not sufficient evidence.

The MA compatibility base contains more than this application and may include
Mutagen independently. FFmpeg licensing depends on its build. A repository's
Apache metadata or a passing privacy scan does not license all of an image as
Apache-2.0.

## References

- [Repository visibility consequences](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)
- [Private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository)
- [Validation evidence](../validation/README.md)
- [Licensing and distribution](../LICENSING.md)
