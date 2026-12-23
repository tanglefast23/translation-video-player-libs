#!/usr/bin/env python3
"""Proves that verify.py fails on bad input. Takes the same options as verify.py, for a build that passes.
Every case starts from a copy of the good input, breaks one thing, and must exit 1 with the expected message."""
import concurrent.futures as cf, os, pathlib, re, shutil, subprocess, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
args = dict(zip(sys.argv[1::2], map(lambda p: pathlib.Path(p).absolute(), sys.argv[2::2])))
T = pathlib.Path(tempfile.mkdtemp()); MAC = "macos-arm64_x86_64"
def clone(src, name): d = T / name; subprocess.run(["cp", "-Rc", str(src), str(d)], check=True); return d
def verify(only, **change):
    a = {**args, **{"--" + k.replace("_", "-"): v for k, v in change.items()}}
    r = subprocess.run([sys.executable, str(HERE / "verify.py"), *(["--only", only] if only else []), *[str(x) for kv in a.items() for x in kv]], capture_output=True, text=True, timeout=900)
    return r.returncode, r.stdout + r.stderr
def lib(libs, n, sl=MAC): return libs / f"{n}.xcframework" / sl / f"{n}.framework" / n
def swap(old, new):
    def f(libs):
        p = lib(libs, "Libavutil"); b = p.read_bytes(); assert old in b and len(old) == len(new); p.write_bytes(b.replace(old, new))
    return f
def add(code, name="extra", minos="12.0", to="Libavfilter"):
    def f(libs):
        p = lib(libs, to); d = pathlib.Path(tempfile.mkdtemp(dir=T)); (d / f"{name}.c").write_text(code); parts = []
        for arch in ("arm64", "x86_64"):
            subprocess.run(["lipo", "-thin", arch, p, "-output", d / f"{arch}.a"], check=True)
            if arch == "arm64":
                subprocess.run(["clang", "-arch", arch, f"-mmacosx-version-min={minos}", "-c", d / f"{name}.c", "-o", d / f"{name}.o"], check=True)
                subprocess.run(["ar", "-r", d / f"{arch}.a", d / f"{name}.o"], check=True, capture_output=True)
            parts.append(d / f"{arch}.a")
        subprocess.run(["lipo", "-create", *parts, "-output", p], check=True)
    return f
def edit(rel, fn):
    def f(d): p = d / rel; p.write_text(fn(p.read_text()))
    return f
nogpl = lambda s: re.sub(r'(_filter_deps=")[^"]*\bgpl\b[^"]*"', r'\1"', s)
LIBS = [
 ("library folder removed", lambda l: shutil.rmtree(l / "Libass.xcframework"), "library folder is missing: Libass"),
 ("iPhone slice removed", lambda l: shutil.rmtree(l / "Libdav1d.xcframework/ios-arm64"), "Libdav1d is missing from ios-arm64"),
 ("extra library", lambda l: shutil.copytree(l / "Libass.xcframework", l / "Gmp.xcframework"), "unexpected library: Gmp"),
 ("LGPL 3 licence text", swap(b"license: LGPL version 2.1 or later", b"license: LGPL version 3 or later  "), "licence text is"),
 ("GPL licence text", swap(b"license: LGPL version 2.1 or later", b"license: GPL version 2 or later   "), "licence text is"),
 ("GPL build setting", swap(b"--disable-gpl", b"--enable-gpl "), "forbidden build setting --enable-gpl"),
 ("minimum OS too new", add("int extra_x;", minos="26.0"), "minimum OS 26.0"),
 ("GPL filter", add("int ff_vf_delogo;", "vf_delogo"), "forbidden filter delogo"),
 ("version 3 filter", add("int ff_vf_lensfun;", "vf_lensfun"), "forbidden filter lensfun"),
 ("GPL mpv file", add("int xx;", "video_out_vo_x11.c", to="Libmpv"), "file from mpv's GPL list is present"),
 ("GPL-headed AC-3 code", add("int ff_ac3dsp_init_aarch64;"), "symbol from a file with a GPL header"),
 ("network protocol", add("int ff_http_protocol;"), "network protocol http is present"),
 ("GnuTLS symbol", add("extern int gnutls_init(void); int extra_y(void){return gnutls_init();}"), "forbidden symbol _gnutls_init"),
]
def case_lib(i, c):
    d = clone(args["--libs"], f"libs{i}"); c[1](d); r = verify("libraries", libs=d); shutil.rmtree(d); return c[0], c[2], r
def case(name, want, fn): return name, want, fn()
def bad_src(which, rel, fn, name, only="libraries"):
    d = clone(args[which], name); edit(rel, fn)(d); return verify(only, **{which[2:].replace("-", "_"): d})
def bad_allow(fn, name): p = T / name; p.write_text(fn((HERE / "allowed-files.txt").read_text())); return verify("sources", allow=p)
ac3 = "libavcodec/ac3dsp.c"; gplhead = lambda s: s.replace("GNU Lesser General Public", "GNU General Public")
def gpl(s): return gplhead(s)
def lgpl3(s): return "/* This file is version 2 of the allocator. */\n".join([s.replace("version 2.1 of the License", "version 3 of the License", 1), ""])
def lgpl3_tag(s): return "/* SPDX-License-Identifier: LGPL-3.0-or-later */\n" + s[s.index("*/") + 2:]
def header(change, extra=""):  # the same header in the build and in the expected source, so only the header check can catch it
    tag = f"{change.__name__}{len(extra)}"
    d = clone(args["--dist"], f"dist_{tag}"); s = clone(args["--ffmpeg-src"], f"src_{tag}"); t = next(x for x in d.glob("FFmpeg-*") if x.is_dir())
    for x in (t, s): edit("libavutil/mem.c", change)(x)
    al = T / f"allow_{tag}"; al.write_text((HERE / "allowed-files.txt").read_text() + extra)
    return verify("sources", dist=d, ffmpeg_src=s, built_at=args["--dist"], allow=al)
def changed_source():
    d = clone(args["--dist"], "dist_changed"); t = next(x for x in d.glob("FFmpeg-*") if x.is_dir()); edit("libavcodec/videotoolbox.c", lambda s: s.replace("OpenGLTextureCompat", "MetalCompat"))(t)
    return verify("sources", dist=d, built_at=args["--dist"])
OTHER = [
 ("missing source folder", "is missing", lambda: verify("libraries", mpv_src=T / "nothing-here")),
 ("empty FFmpeg GPL list", "list is empty or too short: FFmpeg GPL filters", lambda: bad_src("--ffmpeg-src", "configure", nogpl, "ff_nogpl")),
 ("empty LICENSE.md list", "list is empty or too short: FFmpeg LICENSE.md files", lambda: bad_src("--ffmpeg-src", "LICENSE.md", lambda s: "", "ff_nomd")),
 ("empty mpv GPL list", "list is empty or too short: mpv GPL files", lambda: bad_src("--mpv-src", "Copyright", lambda s: "", "mpv_nocopy")),
 ("empty allowed list", "list of allowed files is empty", lambda: bad_allow(lambda s: "", "allow_empty")),
 ("file without header not on the list", "libavcodec/faandct.c: has no licence header", lambda: bad_allow(lambda s: re.sub(r"(?m)^ffmpeg libavcodec/faandct.c .*\n", "", s), "allow_short")),
 ("file with a GPL header", "libavutil/mem.c: has a GPL header", lambda: header(gpl)),
 ("GPL header hidden by a pattern on the list", "has a GPL header", lambda: header(gpl, "ffmpeg libavutil/m* test entry\n")),
 ("LGPL 3 header, with version 2 named later in the file", "libavutil/mem.c: has an LGPL 3 header", lambda: header(lgpl3)),
 ("LGPL 3 SPDX tag", "libavutil/mem.c: has an LGPL 3 header", lambda: header(lgpl3_tag)),
 ("LGPL 3 header hidden by a pattern on the list", "libavutil/mem.c: has an LGPL 3 header", lambda: header(lgpl3, "ffmpeg libavutil/m* test entry\n")),
 ("source changed after our patch", "videotoolbox.c differ", changed_source),
]
fail = 0
print("control: the good libraries ", end="", flush=True); r = verify("libraries"); print("pass" if r[0] == 3 else f"FAIL exit {r[0]}\n{r[1]}"); fail += r[0] != 3
print("control: the good sources   ", end="", flush=True); r = verify("sources"); print("pass" if r[0] == 3 else f"FAIL exit {r[0]}\n{r[1]}"); fail += r[0] != 3
with cf.ThreadPoolExecutor(3) as ex:
    jobs = [ex.submit(case_lib, i, c) for i, c in enumerate(LIBS)] + [ex.submit(case, *c) for c in OTHER]
    for j in jobs:
        name, want, (code, out) = j.result(); hit = [l.strip() for l in out.splitlines() if "PROBLEM" in l and want in l]
        ok = code == 1 and bool(hit); fail += not ok
        print(f"{'pass' if ok else 'FAIL'}  {name}: exit {code}; {hit[0][:150] if hit else 'expected message not found: ' + want}", flush=True)
shutil.rmtree(T); print(f"{len(LIBS) + len(OTHER) + 2 - fail} passed, {fail} failed"); sys.exit(bool(fail))
