#!/usr/bin/env bash
# Rebuilds FFmpeg n8.1.4 and mpv v0.41.0 as LGPL 2.1 or later, from scratch.
#   usage: build.sh <new-work-folder>
# Source changes: only the files in ../patches/ffmpeg and ../patches/mpv.
# The build steps come from MPVKit 1.0.0 (LGPL 3.0), changed by build-recipe.patch.
# MPVKit's own source patches are deleted before anything is built.
# Needs: macOS, Xcode, python3, git, curl. Nothing is installed outside the work folder.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="${1:?usage: build.sh <new-work-folder>}"
PATCHES="$HERE/../patches"
PLATFORMS="${PLATFORMS:-ios,macos}"          # "ios" means device + simulator
MPVKIT_COMMIT=288527dffbc6d3e63cce147fc7b520c64a791603
GH=https://github.com/mpvkit
# folder | file name | url | sha256 published by GitHub for the release asset
ARCHIVES=(
"libunibreak-0.17.5|libunibreak|$GH/libass-build/releases/download/0.17.5/libunibreak-all.zip|a7a9c0afa36e2301eec583e5575c30c1609357045d718565d06faf93abc56617"
"libfreetype-0.17.5|libfreetype|$GH/libass-build/releases/download/0.17.5/libfreetype-all.zip|d5fb41dd3d66c6e433b389a398571b51b8d65f3f9e81f10ee61d5434a647749e"
"libfribidi-0.17.5|libfribidi|$GH/libass-build/releases/download/0.17.5/libfribidi-all.zip|7ae8cf8c8b16a8b4ebc004f3368044d9baf8454398d18d9e8bc37964b04a2fe6"
"libharfbuzz-0.17.5|libharfbuzz|$GH/libass-build/releases/download/0.17.5/libharfbuzz-all.zip|ff67179fb84a9a0f34b2ba276c4028823fecd90315cf18496be400cdfc768a3e"
"libass-0.17.5|libass|$GH/libass-build/releases/download/0.17.5/libass-all.zip|d5e4b6046d0a4198fb97083816348b2229071749de8c429747a9558c325a1d3a"
"libbluray-1.4.0|libbluray|$GH/libbluray-build/releases/download/1.4.0/libbluray-all.zip|c0302f43258ba41d9661dea0be4a7c9c1dd59d30d284ecfbf7319157c8e8a8de"
"libuavs3d-1.2.1-fix|libuavs3d|$GH/libuavs3d-build/releases/download/1.2.1-fix/libuavs3d-all.zip|8644c7a8182679dbe762b522356606220bb6d2196a5ec65511eda42ef48b3e7a"
"libdovi-3.3.2|libdovi|$GH/libdovi-build/releases/download/3.3.2/libdovi-all.zip|81b85386016a012391c473674ef96e4e494fa76aef2f7b6c102a335e844644f8"
"vulkan-1.4.2|vulkan|$GH/moltenvk-build/releases/download/1.4.2/MoltenVK-all.zip|551bf9ee4e6fe1f9a148a6aef8eff5e5e6e0c0be9dedda2405812023d4a38c60"
"libshaderc-2025.5.0|libshaderc|$GH/libshaderc-build/releases/download/2025.5.0/libshaderc-all.zip|1079da73a292e5b2cea6a02fa2208c4935ead79a98043f81708424510e0ab53f"
"lcms2-2.17.0|lcms2|$GH/lcms2-build/releases/download/2.17.0/lcms2-all.zip|8c118b2c04e2440ecf25ffebfa7952ebb09aba83a71378e3b9ed45dae3a6115a"
"libplacebo-7.360.1|libplacebo|$GH/libplacebo-build/releases/download/7.360.1/libplacebo-all.zip|cdb8a07563bca119ca909ab4a3503825c27678736cdab294338b0a7dbe2cf35c"
"libdav1d-1.5.3|libdav1d|$GH/libdav1d-build/releases/download/1.5.3/libdav1d-all.zip|5d9ca131372bc9513100dbc43a59582ad1cf7acf6136ad4e6fecd63dc0075d82"
"libuchardet-0.0.8|libuchardet|$GH/libuchardet-build/releases/download/0.0.8/libuchardet-all.zip|21407ffd33ce5550f7adf0759c268ac3c8022a90f80b2a9a25e8273fd27814bb"
"libluajit-2.1.0-fix|libluajit|$GH/libluajit-build/releases/download/2.1.0-fix/libluajit-all.zip|15a2b0d2b013074cefcfacfcb9df4ea7e5624e76decdb7c3b0556c3068a2816b"
)
[[ -e "$WORK" ]] && { echo "ERROR: $WORK already exists; choose a new folder" >&2; exit 1; }
mkdir -p "$WORK"; WORK="$(cd "$WORK" && pwd -P)"

echo "== tools"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/pip" install -q --disable-pip-version-check meson==1.4.2 ninja==1.13.2 pkgconf==3.0.7.post0
mkdir "$WORK/tools" "$WORK/pc"
for t in meson ninja pkg-config python3; do ln -s "$WORK/venv/bin/$t" "$WORK/tools/$t"; done
printf 'Name: libXML\nDescription: system libxml2\nVersion: 2.9.13\nLibs: -lxml2\nCflags: -iwithsysroot/usr/include/libxml2\n' > "$WORK/pc/libxml-2.0.pc"
printf 'Name: zlib\nDescription: system zlib\nVersion: 1.2.12\nLibs: -lz\nCflags:\n' > "$WORK/pc/zlib.pc"

echo "== MPVKit build scripts"
git -c advice.detachedHead=false clone -q --depth 1 --branch 1.0.0 $GH/MPVKit.git "$WORK/MPVKit"
[[ "$(git -C "$WORK/MPVKit" rev-parse HEAD)" == "$MPVKIT_COMMIT" ]] || { echo "ERROR: MPVKit commit mismatch" >&2; exit 1; }
git -C "$WORK/MPVKit" apply "$HERE/build-recipe.patch"
P="$WORK/MPVKit/Sources/BuildScripts/patch"
rm -rf "$P"; mkdir -p "$P/libmpv" "$P/FFmpeg"
cp "$PATCHES"/mpv/*.patch "$P/libmpv/"; cp "$PATCHES"/ffmpeg/*.patch "$P/FFmpeg/"

echo "== prebuilt libraries"
for e in "${ARCHIVES[@]}"; do IFS='|' read -r dir name url sha <<<"$e"
  d="$WORK/MPVKit/dist/$dir"; mkdir -p "$d"
  curl -fsSL --retry 3 --connect-timeout 30 --max-time 900 "$url" -o "$d/$name.zip"
  got="$(shasum -a 256 "$d/$name.zip" | cut -d' ' -f1)"
  [[ "$got" == "$sha" ]] || { echo "ERROR: checksum mismatch for $name: $got" >&2; exit 1; }
  (cd "$d" && unzip -q -o "$name.zip"); echo "  verified $name"
done

echo "== build ($PLATFORMS)"
cd "$WORK/MPVKit"
export LGPL_TOOL_PATH="$WORK/tools" LGPL_SYSTEM_PC_DIR="$WORK/pc"
xcrun swift build -c release --scratch-path "$WORK/swift" --package-path Sources/BuildScripts
"$(xcrun swift build -c release --scratch-path "$WORK/swift" --package-path Sources/BuildScripts --show-bin-path)/build" "platform=$PLATFORMS" > "$WORK/build.log" 2>&1 \
  || { tail -60 "$WORK/build.log"; echo "ERROR: build failed, see $WORK/build.log" >&2; exit 1; }

echo "== collect"
mkdir "$WORK/XCFrameworks"
for l in Libmpv Libavcodec Libavdevice Libavfilter Libavformat Libavutil Libswresample Libswscale; do
  unzip -q "dist/release/$l.xcframework.zip" -d "$WORK/XCFrameworks"
done
(cd dist/release && shasum -a 256 Lib{mpv,avcodec,avdevice,avfilter,avformat,avutil,swresample,swscale}.xcframework.zip) | tee "$WORK/SHA256SUMS"
echo "DONE: $WORK/XCFrameworks"
