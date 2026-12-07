#!/usr/bin/env python3
"""Build the image/version matrix for the Kind chart installation tests.

Run from the repository root: python3 hack/kind-matrix.py
Requires authenticated GitHub CLI access and Docker with the buildx plugin.

Read the backend's published stable releases, ignoring drafts and prereleases.
Test latest, the two highest minor lines, and 0.4.z with psql initialization.
Test latest and all stable lines outside the exclusion list with trustd
initialization. Both modes reuse the same immutable digest for any shared tag.

Print the matrix as JSON. In GitHub Actions, also set the matrix step output and
write the selected tags, modes, and digests to the job summary. Fail if fewer
than two stable release lines exist or an image digest cannot be resolved.
"""

import json
import os
import re
import subprocess


# Native initialization was backported to 0.4.z, 0.5.z, and 0.6.z.
TRUSTD_EXCLUDED_LINES = {(0, 1), (0, 2), (0, 3), (0, 7)}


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
    return sorted(lines, reverse=True)


def build_matrix(releases, resolve):
    lines = release_lines(releases)
    psql_lines = lines[:2]
    if (0, 4) in lines[2:]:
        psql_lines.append((0, 4))
    psql_tags = ["latest", *(f"{major}.{minor}.z" for major, minor in psql_lines)]
    trustd_tags = ["latest"] + [
        f"{major}.{minor}.z" for major, minor in lines
        if (major, minor) not in TRUSTD_EXCLUDED_LINES
    ]
    images = {tag: resolve(tag) for tag in dict.fromkeys(psql_tags + trustd_tags)}
    return {"include": [
        {
            "tag": tag,
            "image": images[tag],
            "mode": mode,
            "api_version": "v2" if tag == "0.4.z" else "v3",
        }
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
            summary.write("| Image tag | Initialization | Smoke-test API | Resolved image |\n|---|---|---|---|\n")
            for case in matrix["include"]:
                summary.write(f"| {case['tag']} | {case['mode']} | {case['api_version']} | `{case['image']}` |\n")


if __name__ == "__main__":
    main()
