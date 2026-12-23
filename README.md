# Video libraries for Translation Video Player

This page holds the source code, patches, build scripts and compiled files of the video libraries inside **Translation Video Player** for Mac, iPhone and iPad.

FFmpeg and mpv are the main two. Both are used under the GNU Lesser General Public License (LGPL), version 2.1 or later. The other libraries carry their own licences, listed below.

This is not an official FFmpeg or mpv page. Those projects did not make or approve these files.

- FFmpeg: https://ffmpeg.org
- mpv: https://mpv.io

## What is where

| Place | What it holds |
|---|---|
| `patches/` | Every change made to FFmpeg, mpv and libbluray, one file per change, with dates |
| `build/` | The script that builds FFmpeg and mpv, and the script that checks the result |
| `build-recipes/` | The build scripts of the other LGPL libraries |
| `relink/` | The script that puts your own version of a library into the app |
| `licenses/` | The licence text of every library |
| `SHA256SUMS` | Checksums of every file on the release page |
| Release `lgpl21-1` | The 23 compiled libraries that ship in the app, and exact source archives |

## Exact versions

These two were built by us:

| Library | Version | Commit | Licence |
|---|---|---|---|
| FFmpeg | n8.1.4 | b591b1fc0f69af869a2462963b96ef8aeeb456b6 | LGPL 2.1 or later |
| mpv | v0.41.0 | 41f6a645068483470267271e1d09966ca3b9f413 | LGPL 2.1 or later |

FFmpeg gives seven of the 23 files: Libavcodec, Libavdevice, Libavfilter, Libavformat, Libavutil, Libswresample and Libswscale.

These 15 were built by the [mpvkit project](https://github.com/mpvkit). We copy its files unchanged:

| Library | Version | Licence |
|---|---|---|
| libplacebo | 7.360.1 | LGPL 2.1 or later |
| libbluray, with libudfread | 1.4.0, two patches by mpvkit | LGPL 2.1 or later |
| GNU FriBidi | 1.0.16 | LGPL 2.1 or later |
| uchardet | 0.0.8 | LGPL 2.1 or later, chosen from MPL 1.1, GPL 2 or LGPL 2.1 |
| FreeType | 2.14.3 | FreeType License |
| libass | 0.17.5 | ISC |
| HarfBuzz | 14.2.0 | Old MIT |
| libunibreak | 6.1 | zlib |
| dav1d | 1.5.3 | BSD 2-clause |
| uavs3d | commit 0e20d2c291853f196c68922a264bcd8471d75b68 | BSD 3-clause |
| libdovi | 3.3.2 | MIT |
| Little CMS | 2.17 | MIT |
| MoltenVK | 1.4.2 | Apache 2.0 |
| shaderc, with glslang and SPIRV-Tools | 2025.5 | Apache 2.0 and others |
| LuaJIT, used on Mac only | commit 2460b3ff | MIT |

Some of these contain smaller parts under other licences. The files in `licenses/` list them.

## How the libraries were built

- FFmpeg and mpv were built without their GPL parts and without LGPL version 3 parts.
- FFmpeg was built without network protocols and without TLS libraries.
- Three FFmpeg files that carry a GPL notice were left out. See `patches/ffmpeg/0001`.
- The build steps come from [MPVKit 1.0.0](https://github.com/mpvkit/MPVKit), which is under the LGPL 3.0. Our edits to those steps are in `build/build-recipe.patch`, under the same licence. They are tools. They are not in the app.
- MPVKit's own changes to FFmpeg and mpv are not used. The script deletes them before it builds.

## Build them yourself

You need a Mac with Xcode, `python3`, `git` and `curl`. We used Xcode 27.3.

```
build/build.sh /path/to/a/new/folder
```

The script downloads everything it needs, checks each download, applies the patches and builds all versions for Mac, iPhone, iPad and the simulator. It installs nothing outside the folder you name.

To change a library, add your own patch file to `patches/ffmpeg` or `patches/mpv` before you run the script.

Your files will not match ours byte for byte. The build stores the folder path and the tool versions.

`build/verify.py` checks the licence notice of every source file that went into the build. `build/verify_test.py` proves that the check fails when it should. Run either with `--help` or read the first lines for the options.

## Rebuild libplacebo, libbluray, FriBidi or uchardet

These four are LGPL libraries that the mpvkit project built. We ship its files unchanged. Its build scripts are in `build-recipes/`:

| Library | Archive | Also needs |
|---|---|---|
| FriBidi | `libass-build.tar.gz` | `BuildShared.tar.gz` |
| libplacebo | `libplacebo-build.tar.gz` | `BuildShared.tar.gz` |
| uchardet | `libuchardet-build.tar.gz` | `BuildShared.tar.gz` |
| libbluray, with libudfread | `libbluray-build.tar.gz` | nothing |

**Read this first.** Unlike our own script, these scripts need [Homebrew](https://brew.sh). They use it to install missing tools on your Mac, such as pkg-config, wget, meson, ninja and cmake. The libplacebo script may also install the Python package jinja2. They also download other parts while they run:

- `libass-build` also builds libunibreak, FreeType, HarfBuzz and libass, from GitHub.
- `libplacebo-build` downloads Little CMS, libdovi, shaderc, MoltenVK and SPIRV-Cross.
- `libbluray-build` first downloads compiled copies of OpenSSL and FreeType. OpenSSL is not in our app.

Steps. The example is libplacebo:

1. Unpack `BuildShared.tar.gz` and the library's archive into the same empty folder.
2. Point the script at your copy of BuildShared. Otherwise it downloads the newest version from GitHub. Skip this step for libbluray.

```
sed -i '' 's|url: "https://github.com/mpvkit/BuildShared.git", branch: "main"|path: "../../../BuildShared"|' libplacebo-build/Sources/BuildScripts/Package.swift
```

3. Unpack our source archive under the exact folder name in the table below. If the folder exists, the script uses it. If not, the script downloads the source by its version tag.

```
mkdir -p libplacebo-build/dist/libplacebo-v7.360.1
tar xf libplacebo-v7.360.1-cee9b076.tar.xz -C libplacebo-build/dist/libplacebo-v7.360.1 --strip-components 1
```

| Library | Source archive on the release page | Folder |
|---|---|---|
| FriBidi | `fribidi-v1.0.16-68162bab.tar.xz` | `libass-build/dist/libfribidi-v1.0.16` |
| libplacebo | `libplacebo-v7.360.1-cee9b076.tar.xz` | `libplacebo-build/dist/libplacebo-v7.360.1` |
| uchardet | `uchardet-v0.0.8-ae6302a0.tar.xz` | `libuchardet-build/dist/libuchardet-v0.0.8` |
| libbluray | `libbluray-1.4.0-9f07fbb2.tar.xz` | `libbluray-build/dist/libbluray-1.4.0` |

4. For libbluray only, add the two patches yourself. The script adds them only to source it downloaded.

```
for p in /path/to/this/repo/patches/libbluray/*.patch; do patch -p1 -d libbluray-build/dist/libbluray-1.4.0 < "$p"; done
```

5. Make your own changes to the source. Then build:

```
cd libplacebo-build
make build platform=ios,macos
```

The finished library is a zip in the `dist/release` folder.

We checked steps 1 to 4, and that each build script itself compiles. We did not run these four builds.

## Use your own version in the app

All 23 libraries sit in one separate file in the app, `MPVKitRuntime.framework`. On iPhone and iPad there are 22, because LuaJIT is used on Mac only. That framework holds no other code of the app, so you do not need any of our source code to replace it.

1. Put all the `.xcframework` folders in one folder. Use yours for the library you changed and ours for the rest.
2. Make a copy of the app. Run `relink/relink.sh "/path/to/your copy.app" <that folder> <new output folder>`.
3. Replace the `MPVKitRuntime` file inside your copy with the new one. The script prints where it goes.
4. Sign your copy again. On a Mac:

```
codesign --force --deep --sign - "/path/to/your copy.app"
```

A copy you sign yourself loses the rights that come with our signature. It may not see your purchase.

On iPhone and iPad, Apple requires every app to be signed with a developer account before it can be installed.

## Source code

The release page holds the exact source archives of FFmpeg, mpv, libplacebo, libbluray, FriBidi and uchardet. The archives are untouched upstream source. Apply the files in `patches/` to get the source we built.

## Help

Open an issue on this page.
