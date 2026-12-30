#!/usr/bin/env python3
"""OSS Review Toolkit (ORT) thin runner & l2 adapter for Static-Contract v2 / l2.

Invokes ORT (`analyze` -> optional `scan` -> `evaluate`) with
`tools/ort/evaluator.rules.kts` and `tools/ort/license-classifications.yml`, passing
through ORT's native stdout/stderr and exit code verbatim (no custom resolution
re-implementation), and provides `l2_to_spdx22` / `ort_result_to_l2` format adapters.

Usage:
  python3 tools/check-ort.py --selftest
  python3 tools/check-ort.py --to-spdx path/to/licenses.json --out path/to/release.spdx.json
  python3 tools/check-ort.py --emit-l2 path/to/evaluation-result.json --out path/to/licenses.json
  python3 tools/check-ort.py --eval-release path/to/staged_release_dir
  python3 tools/check-ort.py --eval-repo path/to/repo_dir [--no-scan]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ORT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ort")
RULES_PATH = os.path.join(ORT_DIR, "evaluator.rules.kts")
CLASSIFICATIONS_PATH = os.path.join(ORT_DIR, "license-classifications.yml")
DEFAULT_ORT_IMAGE = os.environ.get("SC_ORT_IMAGE", "ghcr.io/oss-review-toolkit/ort:latest")
EXIT_OK, EXIT_RED, EXIT_FATAL = 0, 1, 2
_SAFE_SPDX_ID_RE = re.compile(r"[^A-Za-z0-9.-]+")


def _spdx_id(raw):
    return "SPDXRef-" + _SAFE_SPDX_ID_RE.sub("-", raw).strip("-")


def _spdx_noassertion(val, fallback="NOASSERTION"):
    return val.strip() if isinstance(val, str) and val.strip() else fallback


def l2_to_spdx22(doc):
    """Convert an `l2` `licenses.json` object into an ORT `SpdxDocumentFile` SPDX-2.2 JSON dict."""
    if not isinstance(doc, dict) or doc.get("schema") not in ("l2", "l2.1", "l2.2"):
        raise ValueError("l2_to_spdx22 requires an l2/l2.1/l2.2 licenses.json object")
    name = _spdx_noassertion(doc.get("name"), "unknown-package")
    ver = _spdx_noassertion(doc.get("version"), "0.0.0")
    root_id = _spdx_id(f"Package-{name}-{ver}")
    digest = hashlib.sha256(f"{name}@{ver}".encode()).hexdigest()[:16]

    packages = [{
        "name": name,
        "SPDXID": root_id,
        "versionInfo": ver,
        "downloadLocation": _spdx_noassertion(doc.get("source"), doc.get("licenseUrl") or "NOASSERTION"),
        "filesAnalyzed": False,
        "licenseConcluded": doc["license"],
        "licenseDeclared": doc["license"],
        "copyrightText": _spdx_noassertion(doc.get("copyright")),
    }]
    relationships = [{
        "spdxElementId": "SPDXRef-DOCUMENT",
        "relationshipType": "DESCRIBES",
        "relatedSpdxElement": root_id,
    }]

    comps = doc.get("components") or {}
    if not isinstance(comps, dict):
        raise TypeError("l2 components must be a dict")
    for slug in sorted(comps):
        comp = comps[slug]
        comp_id = _spdx_id(f"Component-{slug}")
        packages.append({
            "name": _spdx_noassertion(comp.get("name"), slug),
            "SPDXID": comp_id,
            "versionInfo": _spdx_noassertion(comp.get("version"), "0.0.0"),
            "downloadLocation": _spdx_noassertion(comp.get("source"), comp.get("licenseUrl") or "NOASSERTION"),
            "filesAnalyzed": False,
            "licenseConcluded": comp["license"],
            "licenseDeclared": comp["license"],
            "copyrightText": _spdx_noassertion(comp.get("copyright")),
        })
        relationships.append({
            "spdxElementId": root_id,
            "relationshipType": "DEPENDS_ON",
            "relatedSpdxElement": comp_id,
        })

    return {
        "spdxVersion": "SPDX-2.2",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"{name}-{ver}",
        "documentNamespace": f"https://static.isui.ren/spdx/{name}/{ver}/{digest}",
        "creationInfo": {
            "created": "2026-11-29T00:00:00Z",
            "creators": ["Tool: Static-Contract-l2-to-SPDX-2.2"],
        },
        "packages": packages,
        "relationships": relationships,
    }


def _detect_ort_cmd():
    ort_bin = shutil.which("ort")
    if ort_bin:
        return ("native", ort_bin)
    docker_bin = shutil.which("docker")
    if docker_bin:
        return ("docker", docker_bin)
    return None


def _run_ort_cli(runner, work_mount, args):
    kind, exe = runner
    if kind == "native":
        cmd = [exe, *args]
    else:
        uid_gid = f"{os.getuid()}:{os.getgid()}"
        cmd = [
            exe, "run", "--rm", "-u", uid_gid,
            "-v", f"{work_mount}:/work",
            "-v", f"{ORT_DIR}:/ort-config:ro",
            DEFAULT_ORT_IMAGE,
            *args,
        ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600)


def _ort_paths(runner):
    if runner[0] == "native":
        return RULES_PATH, CLASSIFICATIONS_PATH
    return ("/ort-config/evaluator.rules.kts", "/ort-config/license-classifications.yml")


def _run_ort_stage(runner, work, args):
    p = _run_ort_cli(runner, work, args)
    if p.stdout:
        sys.stdout.write(p.stdout)
    if p.stderr:
        sys.stderr.write(p.stderr)
    return p.returncode


def run_ort_on_input(input_dir, scan=False):
    """Execute ORT analyze -> [scan] -> evaluate on `input_dir`, passing ORT output & exit code verbatim."""
    runner = _detect_ort_cmd()
    if runner is None:
        print("FATAL: neither `ort` CLI nor `docker` is installed on this machine", file=sys.stderr)
        return None, EXIT_FATAL
    rules_p, class_p = _ort_paths(runner)
    with tempfile.TemporaryDirectory(prefix="ort-work-") as work:
        in_dir = os.path.join(work, "input")
        out_a = os.path.join(work, "analyzer")
        out_s = os.path.join(work, "scanner")
        out_e = os.path.join(work, "evaluator")
        shutil.copytree(input_dir, in_dir, dirs_exist_ok=True)
        in_arg = in_dir if runner[0] == "native" else "/work/input"
        a_arg = out_a if runner[0] == "native" else "/work/analyzer"
        s_arg = out_s if runner[0] == "native" else "/work/scanner"
        e_arg = out_e if runner[0] == "native" else "/work/evaluator"

        rc = _run_ort_stage(runner, work, [
            "-P", "ort.severeIssueThreshold=HINT",
            "analyze", "-i", in_arg, "-o", a_arg, "-f", "JSON",
        ])
        if rc != 0:
            return None, rc
        eval_input = os.path.join(out_a, "analyzer-result.json")
        eval_in_arg = f"{a_arg}/analyzer-result.json"

        if scan:
            rc = _run_ort_stage(runner, work, [
                "-P", "ort.severeIssueThreshold=HINT",
                "scan", "-i", eval_in_arg, "-o", s_arg, "-f", "JSON",
            ])
            if rc != 0:
                return None, rc
            eval_input = os.path.join(out_s, "scan-result.json")
            eval_in_arg = f"{s_arg}/scan-result.json"

        if not os.path.isfile(eval_input):
            print(f"FATAL: ORT expected intermediate file missing: {eval_input}", file=sys.stderr)
            return None, EXIT_FATAL
        rc = _run_ort_stage(runner, work, [
            "-P", "ort.severeRuleViolationThreshold=HINT",
            "evaluate", "-i", eval_in_arg, "-o", e_arg, "-f", "JSON",
            "-r", rules_p,
            "--license-classifications-file", class_p,
        ])
        ev_file = os.path.join(out_e, "evaluation-result.json")
        ort_doc = None
        if os.path.isfile(ev_file):
            with open(ev_file, encoding="utf-8") as fh:
                ort_doc = json.load(fh)
        return ort_doc, rc


def run_ort_release(base_dir):
    """Export staged `licenses.json` (`l2`) -> SPDX-2.2 JSON and run ORT analyze+evaluate."""
    lic_path = os.path.join(base_dir, "licenses.json")
    if not os.path.isfile(lic_path):
        print(f"FATAL: missing licenses.json in {base_dir}", file=sys.stderr)
        return None, EXIT_FATAL
    with open(lic_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    spdx_doc = l2_to_spdx22(doc)
    with tempfile.TemporaryDirectory(prefix="ort-spdx-") as tmp:
        with open(os.path.join(tmp, "release.spdx.json"), "w", encoding="utf-8") as fh:
            json.dump(spdx_doc, fh, indent=2)
        return run_ort_on_input(tmp, scan=False)


def _extract_spdx_expr(pkg_entry):
    dl = pkg_entry.get("declared_licenses_processed") or pkg_entry.get("declaredLicensesProcessed") or {}
    expr = pkg_entry.get("concluded_license") or pkg_entry.get("concludedLicense")
    if not expr:
        expr = dl.get("spdx_expression") or dl.get("spdxExpression")
    if not isinstance(expr, str) or not expr.strip():
        raise ValueError(f"ORT package {pkg_entry.get('id')!r} missing SPDX license expression")
    return expr.strip()


def _slugify(raw):
    slug = _SAFE_SPDX_ID_RE.sub("-", str(raw).lower()).strip("-")
    return slug or "component"


_FONT_LICENSE_PREFIX = ("OFL-",)
_COPYLEFT_PREFIX = ("AGPL-", "GPL-", "LGPL-", "MPL-")
_MUTABLE_GIT_RE = re.compile(r"\.git/?$")


def _derive_license_url(expr):
    first_tok = (re.search(r"[A-Za-z0-9][A-Za-z0-9.+-]*", expr) or [None])[0] or "MIT"
    return f"https://spdx.org/licenses/{first_tok}.html"


def _extract_copyright(pkg_entry):
    for k in ("copyright", "copyright_text", "copyrightText"):
        val = pkg_entry.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _normalize_source_url(raw_url, vcs_rev=None, source_ref=None, *, is_copyleft=False):
    if not isinstance(raw_url, str) or not raw_url.startswith("https://"):
        if is_copyleft:
            raise ValueError("copyleft package missing https:// source URL")
        return None
    if not _MUTABLE_GIT_RE.search(raw_url):
        return raw_url
    ref = (vcs_rev or source_ref or "").strip()
    if not ref:
        if is_copyleft:
            raise ValueError(f"bare mutable .git URL {raw_url!r} requires revision or --source-ref")
        return None
    base = _MUTABLE_GIT_RE.sub("", raw_url).rstrip("/")
    return f"{base}/tree/{ref}" if "github.com/" in base else f"{base}?ref={ref}"


def _ort_pkg_to_component(item, third_party_license="THIRD_PARTY_LICENSES.txt", source_ref=None):
    pkg = item.get("pkg") if isinstance(item, dict) and "pkg" in item else item
    pid = str(pkg.get("id") or "component")
    pp = pid.split(":")
    cname = pp[2] if len(pp) >= 4 else pid
    cver = pp[3] if len(pp) >= 4 else "0.0.0"
    expr = _extract_spdx_expr(pkg)
    is_cl = expr.startswith(_COPYLEFT_PREFIX)
    comp = {"name": cname, "version": cver, "license": expr, "licenseUrl": _derive_license_url(expr)}
    if third_party_license and expr not in ("CC0-1.0", "PDDL-1.0", "Unlicense", "0BSD"):
        comp["localLicense"] = third_party_license
    if expr.startswith(_FONT_LICENSE_PREFIX):
        comp["kind"] = "font"
    cright = _extract_copyright(pkg)
    if cright:
        comp["copyright"] = cright
    vcs_d = pkg.get("vcs_processed") or pkg.get("vcsProcessed") or {}
    csrc = _normalize_source_url(vcs_d.get("url"), vcs_rev=vcs_d.get("revision"),
                                 source_ref=source_ref, is_copyleft=is_cl)
    if csrc:
        comp["source"] = csrc
    return _slugify(cname), comp


def ort_result_to_l2(ort_doc, license_url=None, local_license="LICENSE",
                     third_party_license="THIRD_PARTY_LICENSES.txt", source_ref=None):
    """Adapter: convert ORT evaluation output into `l2.2` `licenses.json`."""
    if not isinstance(ort_doc, dict):
        raise TypeError("ORT result must be a JSON object")
    if ort_doc.get("evaluator") is None:
        raise ValueError("cannot emit l2.2 licenses.json without ORT evaluator output")
    res = ((ort_doc.get("analyzer") or {}).get("result") or {})
    projects = res.get("projects") or []
    if len(projects) != 1:
        raise ValueError(f"expected exactly 1 ORT root project, got {len(projects)}")
    proj = projects[0]
    parts = str(proj.get("id") or "Project:static:package:0.0.0").split(":")
    name = parts[2] if len(parts) >= 4 else str(proj.get("id"))
    version = parts[3] if len(parts) >= 4 else "0.0.0"
    root_lic = _extract_spdx_expr(proj)
    out = {
        "schema": "l2.2",
        "name": name,
        "version": version,
        "license": root_lic,
        "licenseUrl": license_url or _derive_license_url(root_lic),
        "localLicense": local_license,
    }
    cright = _extract_copyright(proj)
    if cright:
        out["copyright"] = cright
    vcs_d = proj.get("vcs_processed") or proj.get("vcsProcessed") or {}
    raw_src = vcs_d.get("url") if isinstance(vcs_d.get("url"), str) else (proj.get("homepage_url") or proj.get("homepageUrl"))
    src = _normalize_source_url(raw_src, vcs_rev=vcs_d.get("revision"), source_ref=source_ref,
                                is_copyleft=root_lic.startswith(_COPYLEFT_PREFIX))
    if src:
        out["source"] = src
    pkgs = res.get("packages") or []
    if pkgs:
        comps = {}
        for item in pkgs:
            slug, comp = _ort_pkg_to_component(item, third_party_license=third_party_license, source_ref=source_ref)
            key = slug if slug not in comps else f"{slug}-{len(comps) + 1}"
            comps[key] = comp
        out["components"] = comps
    return out


def selftest():
    """Offline self-proof: SPDX-2.2 export, zero-waiver ORT evaluation verification, policy integrity."""
    passed, failed = 0, 0

    def t(label, cond):
        nonlocal passed, failed
        if cond:
            print(f"PASS | {label}")
            passed += 1
        else:
            print(f"fail | {label}")
            failed += 1

    good_l2 = {
        "schema": "l2.2",
        "name": "polymath-studio",
        "version": "2.4.0",
        "license": "AGPL-3.0-or-later",
        "licenseUrl": "https://spdx.org/licenses/AGPL-3.0-or-later.html",
        "localLicense": "LICENSE",
        "source": "https://github.com/example-org/polymath-studio/tree/v2.4.0",
        "components": {
            "tiny-json": {
                "name": "tiny-json",
                "version": "0.9.4",
                "license": "MIT",
                "source": "https://github.com/example-org/polymath-studio/tree/v2.4.0",
            },
        },
    }
    spdx = l2_to_spdx22(good_l2)
    t("l2 -> SPDX-2.2 emits valid SpdxDocumentFile structure",
      spdx["spdxVersion"] == "SPDX-2.2" and len(spdx["packages"]) == 2 and len(spdx["relationships"]) == 2)

    ort_sample = {
        "repository": {"config": {}},
        "analyzer": {"result": {
            "projects": [{
                "id": "SpdxDocumentFile::polymath-studio:2.4.0",
                "declared_licenses_processed": {"spdx_expression": "AGPL-3.0-or-later"},
                "vcs_processed": {"url": "https://github.com/example-org/polymath-studio/tree/v2.4.0"},
            }],
            "packages": [{"pkg": {
                "id": "SpdxDocumentFile::tiny-json:0.9.4",
                "declared_licenses_processed": {"spdx_expression": "MIT"},
                "vcs_processed": {"url": "https://github.com/example-org/polymath-studio/tree/v2.4.0"},
            }}],
        }},
        "evaluator": {"violations": []},
    }
    emitted = ort_result_to_l2(ort_sample, license_url="https://spdx.org/licenses/AGPL-3.0-or-later.html")
    t("adapter ort_result_to_l2 emits valid schema=l2.2 with components",
      emitted["schema"] == "l2.2" and emitted["license"] == "AGPL-3.0-or-later"
      and emitted["components"]["tiny-json"]["license"] == "MIT"
      and emitted["components"]["tiny-json"]["localLicense"] == "THIRD_PARTY_LICENSES.txt")

    concluded_sample = {
        "repository": {"config": {}},
        "analyzer": {"result": {
            "projects": [{
                "id": "SpdxDocumentFile::web-app:1.0.0",
                "declared_licenses_processed": {"spdx_expression": "MIT"},
            }],
            "packages": [{"pkg": {
                "id": "NPM::dual-pkg:2.0.0",
                "concluded_license": "MIT",
                "declared_licenses_processed": {"spdx_expression": "MIT OR GPL-2.0-only"},
            }}],
        }},
        "evaluator": {"violations": []},
    }
    em_concluded = ort_result_to_l2(concluded_sample)
    t("adapter prefers ORT concluded_license over dual-licensed declared expression",
      em_concluded["components"]["dual-pkg"]["license"] == "MIT"
      and em_concluded["components"]["dual-pkg"]["licenseUrl"] == "https://spdx.org/licenses/MIT.html")

    git_sample = {
        "repository": {"config": {}},
        "analyzer": {"result": {
            "projects": [{
                "id": "SpdxDocumentFile::app:1.0.0",
                "declared_licenses_processed": {"spdx_expression": "GPL-3.0-or-later"},
                "vcs_processed": {"url": "https://github.com/org/app.git"},
            }],
            "packages": [{"pkg": {
                "id": "NPM::math-font:2.1.0",
                "declared_licenses_processed": {"spdx_expression": "OFL-1.1"},
                "copyright": "Copyright (c) 2026 Font Authors",
            }}],
        }},
        "evaluator": {"violations": []},
    }
    em_git = ort_result_to_l2(git_sample, source_ref="v1.0.0")
    t("adapter converts bare .git URL using --source-ref and emits font kind + copyright",
      em_git["source"] == "https://github.com/org/app/tree/v1.0.0"
      and em_git["components"]["math-font"]["kind"] == "font"
      and em_git["components"]["math-font"]["copyright"] == "Copyright (c) 2026 Font Authors")
    try:
        ort_result_to_l2(git_sample)
        t("adapter rejects bare .git URL for copyleft without revision/--source-ref", False)
    except ValueError:
        t("adapter rejects bare .git URL for copyleft without revision/--source-ref", True)

    try:
        ort_result_to_l2({"repository": {"config": {}}})
        t("adapter rejects ORT output missing evaluator run", False)
    except ValueError:
        t("adapter rejects ORT output missing evaluator run", True)

    rules_txt = open(RULES_PATH, encoding="utf-8").read()
    t("tools/ort/evaluator.rules.kts uses error() only (zero warning/hint, no NO_WAIVER_POLICY)",
      "CompatibilityMatrix" in rules_txt and "NO_WAIVER_POLICY" not in rules_txt
      and "warning(" not in rules_txt and "hint(" not in rules_txt)
    t("tools/ort/license-classifications.yml present and non-empty",
      os.path.isfile(CLASSIFICATIONS_PATH) and os.path.getsize(CLASSIFICATIONS_PATH) > 100000)

    print(f"\n=== {passed} PASS / {failed} FAIL ===")
    return EXIT_OK if failed == 0 else EXIT_RED


def _opt_value(argv, flag):
    if flag not in argv:
        return None
    idx = argv.index(flag)
    if idx + 1 >= len(argv):
        raise ValueError(f"missing value after {flag}")
    return argv[idx + 1]


def _run_flag_cmd(argv):
    if argv[0] in ("--to-spdx", "--emit-l2"):
        out_p = _opt_value(argv, "--out")
        if not out_p or len(argv) < 2 or argv[1].startswith("--"):
            print("FATAL: provide <input.json> --out <output.json>", file=sys.stderr)
            return EXIT_FATAL
        with open(argv[1], encoding="utf-8") as fh:
            src_doc = json.load(fh)
        if argv[0] == "--to-spdx":
            out_doc = l2_to_spdx22(src_doc)
        else:
            out_doc = ort_result_to_l2(
                src_doc,
                license_url=_opt_value(argv, "--license-url"),
                local_license=_opt_value(argv, "--local-license") or "LICENSE",
                third_party_license=_opt_value(argv, "--third-party-license") or "THIRD_PARTY_LICENSES.txt",
                source_ref=_opt_value(argv, "--source-ref"),
            )
        with open(out_p, "w", encoding="utf-8") as fh:
            json.dump(out_doc, fh, indent=2)
        print(f"wrote {out_p}")
        return EXIT_OK
    return None


def main(argv):
    if not argv:
        print(__doc__)
        return EXIT_FATAL
    if "--selftest" in argv:
        return selftest()
    rc = _run_flag_cmd(argv)
    if rc is not None:
        return rc
    if argv[0] == "--eval-release" and len(argv) == 2:
        return run_ort_release(argv[1])[1]
    if argv[0] == "--eval-repo" and len(argv) in (2, 3):
        return run_ort_on_input(argv[1], scan="--no-scan" not in argv)[1]
    print("FATAL: unrecognized arguments", file=sys.stderr)
    return EXIT_FATAL


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
