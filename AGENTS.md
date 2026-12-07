# Repository instructions

## Keep documentation in sync with the GUI

For every GUI change, check the documentation that describes or shows the affected screen or workflow, including changes to labels, layout, controls, navigation and behavior.

- Review both household guides (`docs/USER_GUIDE.md` and `docs/USER_GUIDE.en.md`). Check the READMEs, installation guides and other documentation wherever they cover the changed interface.
- In the same change, update affected steps, labels and links. Use the exact text users see in each language. Replace outdated screenshots with captures of the corresponding localized interface and update their alt text.
- Before marking the work complete, compare the affected instructions and screenshots with the updated GUI. If the documentation is already accurate, briefly record what you checked in the change summary.

## Verify image selection for each release

- Before tagging a release, read `listening.__version__` and check that the release tag is `v<version>`. With image overrides unset, verify that the image references resolved by each Compose entry point, the example environment and the Mac source installer use that application version. For a packaged Mac installer, check the bundled image manifest and its image ID.
- Test the upgrade path locally with the previous release image still cached. Run the installer or Compose with its normal defaults, then run `python -m listening --version` inside the resulting application container. Its output must match the release being prepared. A new tag name alone does not prove that the installer started the new image.
- Record the expected version, resolved image reference and observed runtime version in the release PR. Resolve any mismatch before publishing.
