#!/usr/bin/env bash
# Build the rules_blender release archive and emit release notes.
# Invoked by bazel-contrib/.github/.github/workflows/release_ruleset.yaml
# at the hardcoded path `.github/workflows/release_prep.sh`.
#
# Args:
#   $1: tag name (e.g. 0.1.0). Must match VERSION in version.bzl.
#
# Side effects:
#   Writes rules_blender-${TAG}.tar.gz to the current directory. This
#   filename must match the `release_files` glob in release.yaml.
#
# Output:
#   Release notes to stdout. The release_ruleset workflow redirects
#   stdout into release_notes.txt for the GitHub release body. All
#   other noise (tar, sed, version checks) goes to stderr.

set -euo pipefail

# Redirect all stdout to stderr; keep fd 3 for the final release-notes write.
exec 3>&1 1>&2

TAG="${1:?tag_name required}"
WORKSPACE="${GITHUB_WORKSPACE:-$(pwd)}"

# Validate the tag matches version.bzl. release.yaml's `validation` job
# also guards this, but checking again here means a manual invocation
# of this script can't drift.
ON_DISK_VERSION="$(grep 'VERSION =' "${WORKSPACE}/version.bzl" | sed 's/VERSION = "//' | sed 's/"//')"
if [[ "${ON_DISK_VERSION}" != "${TAG}" ]]; then
    echo "ERROR: tag ${TAG} does not match version.bzl VERSION=${ON_DISK_VERSION}"
    exit 1
fi

# Build the source archive from tracked files, leaving out release
# infrastructure (`.github`, `.bcr`). The archive must keep the modules
# used by the BCR presubmit jobs (`examples`) and every other published
# module (`gazelle`). Paths have no leading `./` so the `strip_prefix` of
# `.bcr/gazelle/source.template.json` matches. The on-disk filename
# matches the URL in `.bcr/source.template.json` as the attestation
# subject must equal the published asset name.
ARCHIVE="rules_blender-${TAG}.tar.gz"
STAGING="$(mktemp -d)/${ARCHIVE}"
trap 'rm -rf "$(dirname "${STAGING}")"' EXIT
git -C "${WORKSPACE}" ls-files -z -- . ':!.github' ':!.bcr' \
    | tar -czf "${STAGING}" -C "${WORKSPACE}" --null --files-from=-
mv "${STAGING}" "${ARCHIVE}"

SHA256_BASE64="$(shasum --algorithm 256 "${ARCHIVE}" | awk '{ print $1 }' | xxd -r -p | base64)"

# Render release notes by substituting values into the template.
NOTES="$(mktemp)"
sed "s#{version}#${TAG}#g" "${WORKSPACE}/.github/release_notes.template" \
    | sed "s#{sha256_base64}#${SHA256_BASE64}#g" > "${NOTES}"

# Emit the rendered notes on the original stdout (fd 3) — that's the
# only thing the reusable workflow captures into release_notes.txt.
cat "${NOTES}" >&3
