# Releasing dmt

dmt is published on PyPI as `biform-dmt`. A release is an ordinary pull
request. Merging it to `main` publishes it: `.github/workflows/release.yml`
sees a `pyproject.toml` version with no `v<version>` tag yet, builds the
sdist and wheel, checks that `pyproject.toml`, `CHANGELOG.md` and
`dmt --version` agree, publishes to PyPI with trusted publishing, then
creates the tag and a GitHub release from the matching CHANGELOG section.
Nothing is tagged or uploaded by hand.

## Steps

1. Start a branch from an up-to-date `main`, named `release-<version>`,
   for example `release-0.1.0a14`.
2. Refresh the lock file. Its header gives the command:

   ```
   uv pip compile requirements.txt --universal --python-version 3.11 \
       --generate-hashes --no-header -o requirements.lock
   ```

   Write the output to a scratch file first, then put the header from
   the old `requirements.lock` back in front of it. The command picks the
   newest versions that `requirements.txt` allows, so this is the step
   where dependencies move. Read the diff. If a version changed, run the
   whole test suite on it before you go on.
3. Set `version` in `pyproject.toml`. While dmt is in alpha, versions are
   `0.1.0aN` (PEP 440).
4. In `CHANGELOG.md`, rename `## Unreleased` to `## <version> (<YYYY-MM-DD>)`.
   The release workflow looks for a heading that starts with
   `## <version>` and fails without one.
5. In `README.md`, remove each "(unreleased)" mark from features that this
   release ships.
6. Run the checks locally:
   - the CI suite:
     `PYTHONPATH=tools python -m pytest -q -p no:cacheprovider -p ci_pytest_plugin --import-mode=importlib verification`
   - `hotdocs lint` and `hotdocs decision-drift`
   - `python tools/check_docs.py`
   - build the wheel, install it in a fresh virtual environment, and check
     that `dmt --version` prints `dmt <version>`.
7. Open the pull request "Release <version>". Its description lists what
   ships, taken from the CHANGELOG section, and its Docs line names
   `CHANGELOG.md`, `README.md` and this file if it changed.
8. Merge when CI is green. Then check that the Release workflow run
   passed, that PyPI shows the new version, and that the `v<version>` tag
   and GitHub release exist.

## After the release

- Start a new `## Unreleased` section in `CHANGELOG.md` with the next
  change that lands.
- The Homebrew tap follows PyPI by itself: its `follow-pypi` workflow
  updates the formula to the new version. Check that it did.

## If something goes wrong

- If the workflow fails before "Publish to PyPI", nothing was published.
  Fix the problem in a new pull request. The next push to `main` tries
  again, because the version still has no tag.
- If PyPI has the version but the tag or GitHub release is missing, re-run
  only the failed "Tag and GitHub release" job from the workflow run.
  Don't re-run the whole workflow: the publish step would try to upload
  the same version again, and PyPI refuses it.
- PyPI never accepts the same version twice. If a published release is
  broken, yank it on PyPI and release the next `0.1.0aN`.
