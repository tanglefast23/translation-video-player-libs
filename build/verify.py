#!/usr/bin/env python3
"""Licence and content check for the rebuilt FFmpeg and mpv libraries. Exits 1 on any problem.

  verify.py --libs XCFrameworks --dist WORK/MPVKit/dist --ninja WORK/venv/bin/ninja
            --ffmpeg-src PRISTINE/FFmpeg --mpv-src PRISTINE/mpv --patches ../patches [--allow allowed-files.txt]

--libs        folder with all 23 .xcframework folders
--dist        the build folder; its dependency records name every file the compiler read
--*-src       untouched upstream source trees of the exact release tags
"""
import argparse, collections, concurrent.futures as cf, hashlib, json, pathlib, re, shutil, subprocess, sys, tempfile

REBUILT = "Libmpv Libavcodec Libavdevice Libavfilter Libavformat Libavutil Libswresample Libswscale".split()
FFMPEG = REBUILT[1:]
REUSED = ("Libass Libbluray Libdav1d Libdovi Libfreetype Libfribidi Libharfbuzz Libluajit Libplacebo "
          "Libshaderc_combined Libuavs3d Libuchardet Libunibreak MoltenVK lcms2").split()
# slice folder, arch, build folder name, platform numbers allowed, minimum OS
SLICES = [("ios-arm64", "arm64", "ios", {"2"}, "15.0"),
          ("ios-arm64_x86_64-simulator", "arm64", "isimulator", {"7"}, "15.0"),
          ("ios-arm64_x86_64-simulator", "x86_64", "isimulator", {"7", "2"}, "15.0"),
          ("macos-arm64_x86_64", "arm64", "macos", {"1"}, "12.0"),
          ("macos-arm64_x86_64", "x86_64", "macos", {"1"}, "12.0")]
NETWORK = set("""http https httpproxy tcp udp udplite tls dtls rtp srtp rtmp rtmpt rtmpe rtmps rtmpte rtmpts ffrtmpcrypt
 ffrtmphttp ftp gopher gophers mmsh mmst icecast unix sctp prompeg ipfs_gateway ipns_gateway hls libsrt librist libssh
 libsmbclient libzmq librtmp librtmpe librtmps librtmpt librtmpte android_content amqp libamqp""".split())
CRYPTO = re.compile(r"^_*(gnutls_|__?gmp[znqf]?_|gmp_|mpz_|mpn_|nettle_|hogweed|SSL_|SSLCreateContext|SSLHandshake|SSLWrite|SSLRead)", re.I)
GPL_SYMBOLS = re.compile(r"^_ff_(ac3dsp_init_aarch64|ac3_\w+_neon|float_to_fixed24_neon|crc32c?_aarch64)$")

problems = []
def bad(msg):
    problems.append(msg); print("  PROBLEM:", msg)

def run(*cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, **kw)
    if r.returncode: raise RuntimeError(f"{cmd[0]} failed: {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout.decode(errors="replace")

def need(path, what):
    p = pathlib.Path(path)
    if not p.exists():
        print(f"PROBLEM: {what} is missing: {p}\nRESULT: PROBLEMS (1)"); sys.exit(1)
    return p.resolve()

# ---------------------------------------------------------------- forbidden names, read from the sources
def gpl_lists(ff, mpv):
    conf = (ff / "configure").read_text()
    comps = {}
    for name, deps in re.findall(r'^([a-z0-9_]+)_deps(?:_any)?="([^"]*)"', conf, re.M):
        lic = set(deps.split()) & {"gpl", "gplv3", "version3", "lgplv3", "nonfree"}
        if lic: comps[name] = " ".join(sorted(lic))
    def block(n):
        m = re.search(rf'^{n}="\n(.*?)^"', conf, re.M | re.S); return m.group(1).split() if m else []
    ext = {n: block(f"EXTERNAL_LIBRARY_{n}_LIST") for n in ("GPL", "GPLV3", "VERSION3", "NONFREE")}
    md = (ff / "LICENSE.md").read_text()
    files = set(re.findall(r"`(?:lib\w+/(?:x86/)?)?([a-z0-9_]+)\.(?:c|asm)`", md.split("Specifically, the GPL parts")[1].split("Should you, for")[0])) \
        if "Specifically, the GPL parts" in md else set()
    part = (mpv / "Copyright").read_text().split("still GPL only")
    mp = set(re.sub(r"\.?\*$|\.[ch]$", "", p.split("/")[-1]) for p in re.findall(r"^ +((?:audio|stream|video)/\S+)", part[1], re.M)) if len(part) > 1 else set()
    filters = {n[:-7]: l for n, l in comps.items() if n.endswith("_filter")}
    print(f"forbidden lists: {len(comps)} FFmpeg parts, {len(filters)} of them filters, {len(files)} files in LICENSE.md, "
          f"{sum(map(len, ext.values()))} outside libraries, {len(mp)} mpv files")
    for what, v, least in (("FFmpeg GPL parts", comps, 20), ("FFmpeg GPL filters", filters, 20), ("FFmpeg LICENSE.md files", files, 20), ("mpv GPL files", mp, 10),
                           *((f"FFmpeg {k} libraries", v, 1) for k, v in ext.items())):
        if len(v) < least: bad(f"list is empty or too short: {what} has {len(v)}, expected {least} or more")
    if filters and "lensfun" not in filters: bad("the version 3 filter lensfun is missing from the forbidden list")
    return comps, filters, files, ext, mp

# ---------------------------------------------------------------- binaries
def inspect(libs, tmp, name, sl, arch):
    d = libs / f"{name}.xcframework" / sl
    f = d / f"{name}.framework" / name
    if not f.exists(): f = d / f"lib{name}.a"
    if not f.exists(): return None
    t = tmp / f"{name}-{sl}-{arch}.a"
    if "Non-fat" in run("lipo", "-info", f): shutil.copy(f, t)
    else: run("lipo", "-thin", arch, f, "-output", t)
    r = dict(size=t.stat().st_size, sha=hashlib.sha256(t.read_bytes()).hexdigest())
    if name in REBUILT: r["objs"] = [o for o in run("ar", "-t", t).split("\n") if o.endswith((".o", ".obj"))]
    syms = [l.split() for l in subprocess.run(["nm", t], capture_output=True).stdout.decode(errors="replace").splitlines()]
    r["syms"] = {s[-1] for s in syms if len(s) >= 2}; r["defs"] = {s[-1] for s in syms if len(s) == 3}
    vers, cmd, plat = collections.Counter(), "", ""
    for l in run("otool", "-l", t).splitlines():
        w = l.split()
        if len(w) != 2: continue
        if w[0] == "cmd": cmd = w[1]
        elif w[0] == "platform" and cmd == "LC_BUILD_VERSION": plat = w[1]
        elif w[0] == "minos": vers[(plat, w[1])] += 1
        elif w[0] == "version" and cmd == "LC_VERSION_MIN_IPHONEOS": vers[("2", w[1])] += 1
        elif w[0] == "version" and cmd == "LC_VERSION_MIN_MACOSX": vers[("1", w[1])] += 1
    r["vers"] = vers
    if name in FFMPEG:
        s = run("strings", "-a", "-", t)
        r["lic"] = set(re.findall(r"^.*\bGPL version .*$|^.*license: .*$|^.*nonfree and unredistributable.*$", s, re.M)); r["conf"] = set(re.findall(r"--prefix=.*$", s, re.M))
    t.unlink(); return r

def check_binaries(libs, lists):
    comps, filters, files, ext, mp = lists
    want = set(REBUILT + REUSED); have = {p.name[:-12] for p in libs.glob("*.xcframework")}
    for n in sorted(want - have): bad(f"library folder is missing: {n}")
    for n in sorted(have - want): bad(f"unexpected library: {n}")
    tmp = pathlib.Path(tempfile.mkdtemp())
    with cf.ThreadPoolExecutor(8) as ex:
        jobs = {(n, s[0], s[1]): ex.submit(inspect, libs, tmp, n, s[0], s[1]) for s in SLICES for n in sorted(want & have)}
        data = {}
        for k, j in jobs.items():
            try: data[k] = j.result()
            except Exception as e: bad(f"cannot read {' '.join(k)}: {e}")
    shutil.rmtree(tmp)
    v = lambda x: tuple(int(i) for i in x.split("."))
    for sl, arch, _, plats, minos in SLICES:
        w = f"{sl} {arch}"; here = {n: data.get((n, sl, arch)) for n in want & have}
        for n, r in here.items():
            if r is None:
                bad(f"{n} is missing from {w}"); continue
            if not r["vers"]: bad(f"{n} {w}: no minimum OS recorded")
            for (p, m), c in r["vers"].items():
                if p not in plats: bad(f"{n} {w}: {c} objects are for platform {p}, expected {sorted(plats)}")
                if n in REBUILT and (m != minos or p != min(plats, key=lambda q: q != sorted(plats)[-1])): bad(f"{n} {w}: minimum OS {m} platform {p}, expected {minos}")
                elif v(m) > v(minos): bad(f"{n} {w}: minimum OS {m} is newer than {minos}")
            for s in sorted(x for x in r["syms"] if CRYPTO.match(x))[:5]: bad(f"{n} {w}: forbidden symbol {s}")
            if n in FFMPEG:
                exp = f"{n.lower()} license: LGPL version 2.1 or later"
                if r["lic"] != {exp}: bad(f"{n} {w}: licence text is {sorted(r['lic'])}, expected only '{exp}'")
                conf = " ".join(r["conf"]).split()
                if not conf: bad(f"{n} {w}: no build settings recorded")
                for f in conf:
                    m = re.match(r"--enable-([a-z0-9_-]+)$", f); x = m and m[1].replace("-", "_")
                    if x in {"gpl", "version3", "nonfree", "network", "gnutls", "openssl", "securetransport", "gcrypt", "libtls"} or any(x in e for e in ext.values()): bad(f"{n} {w}: forbidden build setting {f}")
                for f in ("--disable-network", "--disable-gpl", "--disable-version3", "--disable-nonfree"):
                    if conf and f not in conf: bad(f"{n} {w}: build setting {f} is missing")
        ff = [here.get(n) for n in FFMPEG]; m = here.get("Libmpv")
        if not all(ff) or not m: continue
        defs = set().union(*(r["defs"] for r in ff)); objs = {re.sub(r"\.o$", "", o) for r in ff for o in r["objs"]}
        mo = {re.sub(r"(\.(c|m))?\.o$", "", o) for o in m["objs"]}
        for g in sorted(filters):
            if any(re.fullmatch(rf"_ff_[av](f|src|sink|vf|af)?_?{re.escape(g)}", d) for d in defs) or objs & {f"vf_{g}", f"af_{g}", f"vsrc_{g}"}: bad(f"{w}: forbidden filter {g} is present")
        for g, l in sorted(comps.items()):
            if g not in filters and "_ff_" + g in defs: bad(f"{w}: forbidden part {g} is present")
        for g in sorted(files & objs): bad(f"{w}: file from FFmpeg's GPL list is present: {g}")
        for g in sorted(mp):
            for o in mo:
                if re.search(rf"(^|_){re.escape(g)}", o): bad(f"{w}: file from mpv's GPL list is present: {o}")
        for s in sorted(d for d in defs if GPL_SYMBOLS.match(d)): bad(f"{w}: symbol from a file with a GPL header: {s}")
        for p in sorted(NETWORK): 
            if f"_ff_{p}_protocol" in defs: bad(f"{w}: network protocol {p} is present")
        # the same patterns must find things that are really there
        for what, ok in (("yadif filter symbol", "_ff_vf_yadif" in defs), ("yadif object", "vf_yadif" in objs), ("file protocol", "_ff_file_protocol" in defs), ("mpv gpu-next object", any(re.search(r"(^|_)vo_gpu_next", o) for o in mo))):
            if not ok: bad(f"{w}: the check itself is broken, it cannot see the {what}")
        print(f"  {w}: {sum(r is not None for r in here.values())} libraries, {sum(len(r['objs']) for r in ff)} FFmpeg objects, {len(m['objs'])} mpv objects")
    return data

# ---------------------------------------------------------------- sources
RANK = ["GPL", "LGPL3", "LGPL without version", "LGPL"]   # the strictest one found decides

def spdx(expression):
    """Reads one SPDX tag. Of several choices joined by OR, the best one counts."""
    def one(e):
        k = [("LGPL3" if m[2] == "3" else "LGPL") if m[1] == "L" else "GPL" for m in re.finditer(r"\b(A|L|)GPL-?v?(\d)", e)]
        return min(k, key=RANK.index) if k else None
    choices = [one(e) for e in re.split(r"\bOR\b", expression)]
    return None if None in choices else max(choices, key=RANK.index)

def licence_of(text):
    """LGPL (2.x or later), LGPL3, LGPL without version, GPL, or None when no such header is recognised."""
    found = {spdx(m) for m in re.findall(r"SPDX-License-Identifier:([^\n]*)", text)}
    t = re.sub(r"SPDX-License-Identifier:[^\n]*", " ", text); t = re.sub(r"[\s*#/;%-]+", " ", t)
    if re.search(r"(?<!Lesser )(?<!Library )(?<!LESSER )General Public Licen[sc]e", re.sub(r"\bGNU (Affero )?", "", t), re.I) and \
       re.search(r"GNU (Affero )?General Public|under the GPL|the General Public", t, re.I): found.add("GPL")
    if re.search(r"\bA?GPL ?v?[23]", t): found.add("GPL")
    # the version must stand in the licence sentence: right after the licence name, or right before it
    names = list(re.finditer(r"(?:Lesser|Library) General Public Licen[sc]e|\bLGPL", t, re.I)); versions = set()
    for i, m in enumerate(names):
        after = t[m.end():min(m.end() + 160, names[i + 1].start() if i + 1 < len(names) else len(t))]
        v = re.match(r"[ ,(]*(?:version |v)?(\d)", after, re.I) or re.search(r"\b(?:version |v)(\d)", after, re.I) or re.search(r"\bversion (\d)[\d.]* (?:or (?:any )?later )?of the (?:GNU )?$", t[:m.start()], re.I)
        if v: versions.add(v[1])
    if names: found.add("LGPL without version" if not versions else "LGPL" if versions == {"2"} else "LGPL3")
    found.discard(None)
    return min(found, key=RANK.index) if found else None

def load_allow(p):
    a = []
    for l in p.read_text().splitlines():
        if l.strip() and not l.startswith("#"):
            kind, pat, why = l.split(None, 2); a.append((kind, re.compile(re.escape(pat).replace(r"\*", ".*") + r"\Z"), why, [0]))
    if len(a) < 5: bad("the list of allowed files is empty or too short")
    return a

def allowed(a, kind, path):
    for k, pat, _, n in a:
        if k == kind and pat.match(path): n[0] += 1; return True
    return False

def named(a, kind, path):
    """True when the list names this very file, not a pattern."""
    return any(k == kind and ".*" not in pat.pattern and pat.match(path) for k, pat, _, _ in a)

def sdk(p): return bool(re.search(r"/(Applications/Xcode[^/]*\.app|Library/Developer)/|/usr/(include|lib)/|/System/Library/", p))

def files_read(lib, cwd, ninja, tree):
    """Every file the compiler read for one slice, plus the names of the objects those records cover."""
    out, objs = set(), set()
    def add(base, s):
        p = pathlib.Path(s); out.add((p if p.is_absolute() else base / p).resolve())
    if lib == "libmpv":
        cur = None
        for l in run(ninja, "-t", "deps", cwd=cwd).splitlines():
            if l.startswith("    "): add(cwd, l.strip())
            elif ": #deps" in l: objs.add(l.split(":")[0].split("/")[-1])
        for c in json.loads((cwd / "compile_commands.json").read_text()): add(pathlib.Path(c["directory"]), c["file"])
        for l in run(ninja, "-t", "inputs", "libmpv.a", cwd=cwd).splitlines():
            p = pathlib.Path(l.strip().strip("'")); p = p if p.is_absolute() else cwd / p
            if p.is_file() and p.suffix not in (".o", ".a", ".symbols") and not re.search(r"/venv/|/bin/[^/]+$|/Python\.framework/", str(p.resolve())): add(cwd, str(p))  # not the build tools
    else:
        for d in cwd.rglob("*.d"):
            objs.add(d.stem + ".o")
            for t in re.sub(r"\\\n", " ", d.read_text(errors="replace")).split():
                if t != "\\" and not t.endswith(":"): add(cwd, t)
    return out, objs

def check_sources(a, data, allow):
    tmp = pathlib.Path(tempfile.mkdtemp()); kinds = collections.defaultdict(collections.Counter)
    for lib, src, sub, names in (("FFmpeg", a.ffmpeg_src, "ffmpeg", FFMPEG), ("libmpv", a.mpv_src, "mpv", ["Libmpv"])):
        exp = tmp / sub; subprocess.run(["cp", "-Rc", str(src), str(exp)], check=True); shutil.rmtree(exp / ".git", ignore_errors=True)
        pats = sorted((a.patches / sub).glob("*.patch"))
        if not pats: bad(f"no patches found in {a.patches / sub}")
        for p in pats: run("git", "apply", "--whitespace=nowarn", p, cwd=exp, env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp), "HOME": str(tmp)})
        trees = [t for t in a.dist.glob(f"{lib}-*") if t.is_dir()]
        if len(trees) != 1: bad(f"expected one {lib} source folder in the build, found {len(trees)}"); continue
        tree = trees[0]; seen = {}
        # the whole tree, not only the files read, must equal upstream plus our patches
        diff = subprocess.run(["diff", "-rq", "-x", ".git", "-x", "subprojects", str(exp), str(tree)], capture_output=True, text=True).stdout.splitlines()
        for l in diff: bad(f"{lib} source tree is not upstream plus our patches: {l.replace(str(exp), 'EXPECTED').replace(str(tree), 'BUILT')}")
        for sl, arch, plat, _, _ in SLICES:
            cwd = a.dist / lib / plat / "scratch" / arch
            if not cwd.is_dir(): bad(f"build records are missing: {cwd}"); continue
            files, objs = files_read(lib, cwd, a.ninja, tree); w = f"{sl} {arch}"; c = collections.Counter()
            if len(files) < 300: bad(f"{lib} {w}: only {len(files)} files in the build records")
            for n in names:
                r = (data or {}).get((n, sl, arch))
                if r:
                    for o in set(r["objs"]) - objs:
                        if not allowed(allow, "object", o): bad(f"{n} {w}: no build record for object {o}")
            if a.built_at != a.dist: files = {a.dist / f.relative_to(a.built_at) if a.built_at in f.parents else f for f in files}
            for f in files:
                if f not in seen:
                    s = str(f)
                    if sdk(s): seen[f] = "Apple SDK"
                    elif not f.is_file(): seen[f] = "gone"; bad(f"{lib}: file named in the build record no longer exists: {f}")
                    else:
                        if tree in f.parents: rel = str(f.relative_to(tree)); kind = sub
                        elif a.dist in f.parents: rel = str(f.relative_to(a.dist)); rel = re.sub(r"^(\w+)/\w+/(scratch|thin)/\w+/", r"\1/", rel); kind = "generated" if rel.startswith(lib + "/") else "header"
                        else: rel, kind = s, "outside"; bad(f"{lib}: the compiler read a file from outside the build: {s}")
                        lic = licence_of(f.read_text(errors="replace")); ok = allowed(allow, kind, rel)
                        if ok and lic in ("GPL", "LGPL3") and not named(allow, kind, rel): ok = False  # a pattern may not hide a GPL or LGPL 3 header
                        if ok: seen[f] = "allowed exception"
                        elif lic == "LGPL": seen[f] = "LGPL 2.x or later"
                        else: seen[f] = "NOT ALLOWED"; seen[(f, "why")] = f"{rel}: " + ({"GPL": "has a GPL header", "LGPL3": "has an LGPL 3 header", "LGPL without version": "has an LGPL header without a version"}.get(lic, "has no licence header and is not on the allowed list")) + f" [{kind}]"
                c[seen[f]] += 1
                if seen[f] == "NOT ALLOWED": bad(f"{lib} {w}: {seen[(f, 'why')]}")
            print(f"  {lib} {w}: {len(files)} files read: " + ", ".join(f"{k} {n}" for k, n in sorted(c.items())))
    shutil.rmtree(tmp)
    for k, pat, why, n in allow:
        if not n[0]: print(f"  note: allowed entry not used: {k} {pat.pattern}")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ("libs", "dist", "ninja", "ffmpeg-src", "mpv-src", "patches"): ap.add_argument("--" + x, required=True, type=pathlib.Path)
    ap.add_argument("--allow", type=pathlib.Path, default=pathlib.Path(__file__).with_name("allowed-files.txt"))
    ap.add_argument("--built-at", type=pathlib.Path, help="where the build folder was during the build, if --dist was moved or copied since")
    ap.add_argument("--only", choices=["libraries", "sources"], help="run one half; never reports CLEAN, exits 3 when that half has no problem")
    a = ap.parse_args()
    for x in ("libs", "dist", "ninja", "ffmpeg_src", "mpv_src", "patches", "allow"):
        p = need(getattr(a, x), x) if x != "ninja" else (need(a.ninja, x) and a.ninja.absolute()); setattr(a, x, p)
    a.built_at = a.built_at.resolve() if a.built_at else a.dist
    for p in (a.ffmpeg_src / "configure", a.ffmpeg_src / "LICENSE.md", a.mpv_src / "Copyright", a.mpv_src / "meson.build", a.patches / "ffmpeg", a.patches / "mpv"): need(p, "source file")
    # positive control: a file with a plain GPL header must be recognised, an LGPL one must not
    ctl = "This program is free software under the terms of the GNU {}General Public License as published by the Free Software Foundation; either version 2 of the License"
    if licence_of(ctl.format("")) != "GPL" or licence_of(ctl.format("Lesser ")) != "LGPL" or \
       licence_of(ctl.format("Lesser ").replace("version 2", "version 3") + ". This is version 2 of the file.") != "LGPL3": bad("the licence header reader is broken")
    lists = gpl_lists(a.ffmpeg_src, a.mpv_src)
    data = None
    if a.only != "sources": print("libraries:"); data = check_binaries(a.libs, lists)
    if a.only != "libraries": print("sources:"); check_sources(a, data, load_allow(a.allow))
    if a.only and not problems: print(f"RESULT: PARTIAL, only {a.only} checked, no problems"); sys.exit(3)
    print(f"RESULT: {'PROBLEMS (%d)' % len(problems) if problems else 'CLEAN'}"); sys.exit(1 if problems else 0)

if __name__ == "__main__": main()
