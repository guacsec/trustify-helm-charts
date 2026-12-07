#!/usr/bin/env python3
"""Build the image/version matrix for the Kind chart installation tests.

Run from the repository root: python3 hack/kind-matrix.py
Requires authenticated GitHub CLI access and Docker with the buildx plugin.

Read the backend's published stable releases and select the two highest minor
release lines numerically, ignoring drafts and prereleases. Resolve their .z
image aliases and latest to immutable manifest digests for psql initialization.
Test latest and the backported 0.4.z, 0.5.z, and 0.6.z lines with trustd
initialization. Both modes reuse the same digest for any shared tag.

Print the matrix as JSON. In GitHub Actions, also set the matrix step output and
write the selected tags, modes, and digests to the job summary. Fail if fewer
than two stable release lines exist or an image digest cannot be resolved.
"""

import json
import os
import re
import subprocess


def release_lines(releases):
    lines = set()
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        match = re.fullmatch(r"v(\d+)\.(\d+)\.\d+", release["tag_name"])
        if match:
            lines.add(tuple(map(int, match.groups())))
    if len(lines) < 2:
        raise ValueError("expected at least two published stable minor release lines")
    return [f"{major}.{minor}.z" for major, minor in sorted(lines, reverse=True)[:2]]


def build_matrix(releases, resolve):
    psql_tags = ["latest", *release_lines(releases)]
    trustd_tags = ["latest", "0.6.z", "0.5.z", "0.4.z"]
    images = {tag: resolve(tag) for tag in dict.fromkeys(psql_tags + trustd_tags)}
    return {"include": [
        {"tag": tag, "image": images[tag], "mode": mode}
        for mode, tags in [("psql", psql_tags), ("trustd", trustd_tags)]
        for tag in tags
    ]}


def resolve_image(tag):
    image = f"ghcr.io/guacsec/trustd:{tag}"
    manifest = json.loads(subprocess.check_output([
        "docker", "buildx", "imagetools", "inspect", image,
        "--format", "{{json .Manifest}}",
    ], text=True))
    digest = manifest["digest"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"invalid manifest digest for {image}")
    return f"ghcr.io/guacsec/trustd@{digest}"


def main():
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp",
        "repos/guacsec/trustify/releases?per_page=100",
    ], text=True))
    matrix = build_matrix([release for page in pages for release in page], resolve_image)
    print(json.dumps(matrix))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"matrix={json.dumps(matrix)}\n")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            summary.write("| Image tag | Initialization | Resolved image |\n|---|---|---|\n")
            for case in matrix["include"]:
                summary.write(f"| {case['tag']} | {case['mode']} | `{case['image']}` |\n")


if __name__ == "__main__":
    main()
