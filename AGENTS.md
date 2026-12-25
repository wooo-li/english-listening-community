# Repository instructions

## Batch desktop acceptance tests by risk

- For small UI, copy and feature changes, run focused automated tests with the change. For ordinary bug fixes, add or run a regression test that reproduces the issue. Queue any remaining hands-on desktop checks for a shared session when the feature is complete or a release candidate is ready. Documentation-only changes that leave the UI unchanged need no desktop session.
- For major architecture refactors and changes affecting installation, permissions, service startup, upgrades, rollback, data migration or data integrity, run end-to-end acceptance on every affected platform as part of the change. Verify recovery and data retention where relevant. This rule takes priority even for a small patch.
- Keep pending scenarios in the project's release checklist with the change, platform, steps and expected result. Combine duplicates and test them on the same build. Record the build, outcome and evidence. After a fix, retest the failed scenario and related paths. A temporary build's result applies only to that build.
- Prefer repeatable automation in isolated VMs. For Windows, use SSH first and RDP only when SSH cannot complete the task. Group known packages and test steps into one approval request when permitted. Reuse authorization for retries within the approved scope.
- Before publishing, complete all outstanding desktop scenarios against the release candidate. Batching does not waive CI, GUI documentation checks or release requirements.

## Keep documentation in sync with the GUI

For every GUI change, check the documentation that describes or shows the affected screen or workflow, including changes to labels, layout, controls, navigation and behavior.

- Review both household guides (`docs/USER_GUIDE.md` and `docs/USER_GUIDE.en.md`). Check the READMEs, installation guides and other documentation wherever they cover the changed interface.
- In the same change, update affected steps, labels and links. Use the exact text users see in each language. Replace outdated screenshots with captures of the corresponding localized interface and update their alt text.
- Before marking the work complete, compare the affected instructions and screenshots with the updated GUI. If the documentation is already accurate, briefly record what you checked in the change summary.

## Verify image selection for each release

- Before tagging a release, read `listening.__version__` and check that the release tag is `v<version>`. With image overrides unset, verify that the image references resolved by each Compose entry point, the example environment and the Mac source installer use that application version. For a packaged Mac installer, check the bundled image manifest and its image ID.
- Test the upgrade path locally with the previous release image still cached. Run the installer or Compose with its normal defaults, then run `python -m listening --version` inside the resulting application container. Its output must match the release being prepared. A new tag name alone does not prove that the installer started the new image.
- Record the expected version, resolved image reference and observed runtime version in the release PR. Resolve any mismatch before publishing.
