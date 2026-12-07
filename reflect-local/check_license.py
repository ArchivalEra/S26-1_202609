#!/usr/bin/env python3
"""
PINNED: Consumer extension enforcing Static-Contract l2.1 license & ORT gate.
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zreflect"))

from gate import main_selftest_or, meta  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_NAME = chr(0x7AD9) + chr(0x70B9)
L2_CHECKER = os.path.join(REPO, "tools", "check-license-l2.py")
ORT_CHECKER = os.path.join(REPO, "tools", "check-ort.py")
LIC_MANIFEST = os.path.join(REPO, SITE_NAME, "licenses.json")
DIST_DIR = os.path.join(REPO, SITE_NAME, "dist")


def _run_py(script, *args):
    return subprocess.run(
        [sys.executable, script, *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _pkg_sync_errors(repo=REPO):
    site = os.path.join(repo, SITE_NAME)
    with open(os.path.join(site, "package.json"), encoding="utf-8") as fh:
        pkg = json.load(fh)
    with open(os.path.join(site, "licenses.json"), encoding="utf-8") as fh:
        lic = json.load(fh)
    errs = []
    if lic.get("schema") != "l2.1":
        errs.append(f"schema={lic.get('schema')!r} != 'l2.1'")
    if lic.get("version") != pkg.get("version"):
        errs.append(f"version={lic.get('version')!r} != package.json {pkg.get('version')!r}")
    if lic.get("license") != pkg.get("license"):
        errs.append(f"license={lic.get('license')!r} != package.json {pkg.get('license')!r}")
    comps = lic.get("components") or {}
    for dep in sorted((pkg.get("dependencies") or {}).keys()):
        slug = dep.replace("-", "_")
        if slug not in comps:
            errs.append(f"missing component {slug!r} for dependency {dep!r}")
    return errs


def run(_argv):
    """PINNED: run Static-Contract l2.1 + ORT selftests, manifest check, and dist rolling check."""
    checks = [
        ("l2_selftest", L2_CHECKER, ("--selftest",)),
        ("ort_selftest", ORT_CHECKER, ("--selftest",)),
        ("l2_manifest", L2_CHECKER, (LIC_MANIFEST,)),
    ]
    if os.path.isfile(os.path.join(DIST_DIR, "licenses.json")):
        checks.append(("l2_dist", L2_CHECKER, ("--base", DIST_DIR, "--profile", "rolling")))

    for label, script, args in checks:
        res = _run_py(script, *args)
        if res.returncode != 0:
            sys.stdout.write(res.stdout)
            sys.stderr.write(res.stderr)
            print(f"FAIL ({label} rc={res.returncode})")
            return 1

    errs = _pkg_sync_errors()
    if errs:
        for err in errs:
            print(f"FAIL (pkg_sync): {err}")
        return 1

    print("OK (l2.1 licenses.json + ORT policy + package.json sync)")
    return 0


def _cases():
    """Self-tests proving l2.1 validator rejects legacy schema and missing copyleft source."""
    def rejects_legacy_schema():
        with open(LIC_MANIFEST, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["schema"] = "l2"
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as tmp:
            json.dump(doc, tmp)
            tmp.flush()
            return _run_py(L2_CHECKER, tmp.name).returncode != 0

    def rejects_missing_copyleft_source():
        with open(LIC_MANIFEST, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc.pop("source", None)
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8") as tmp:
            json.dump(doc, tmp)
            tmp.flush()
            return _run_py(L2_CHECKER, tmp.name).returncode != 0

    def current_manifest_passes():
        return _run_py(L2_CHECKER, LIC_MANIFEST).returncode == 0 and not _pkg_sync_errors()

    return [
        ("rejects_legacy_schema", rejects_legacy_schema),
        ("rejects_missing_copyleft_source", rejects_missing_copyleft_source),
        ("current_manifest_passes", current_manifest_passes),
    ]


GATE = meta(
    "license_l2",
    "Static-Contract l2.1 许可合同（L1-L8 + ORT 策略 + package.json 闭环 + rolling）",
    runs_at="commit",
    scopes=[
        "*.json",
        "LICENSE",
        ".ort.yml",
        "tools/*",
    ],
)

if __name__ == "__main__":
    sys.exit(main_selftest_or(sys.argv[1:], "license_l2", _cases, run))
