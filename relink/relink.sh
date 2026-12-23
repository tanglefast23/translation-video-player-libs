#!/usr/bin/env bash
# Builds a new MPVKitRuntime for an installed copy of the app, using your own version
# of one or more libraries. It uses only the libraries on the release page, the copy of
# the app you have, and Xcode. It changes nothing inside the app.
#
#   relink.sh <App.app> <folder with the .xcframework folders> <new output folder>
set -euo pipefail
[[ $# -eq 3 ]] || { echo "usage: relink.sh <App.app> <libraries folder> <new output folder>" >&2; exit 1; }
APP="$(cd "$1" && pwd)"; LIBS="$(cd "$2" && pwd)"; OUT="$3"
[[ -e "$OUT" ]] && { echo "ERROR: $OUT already exists" >&2; exit 1; }
find_binary() { find "$APP" -path "*/$1.framework/*" -name "$1" -type f | head -1; }
OLD="$(find_binary MPVKitRuntime)"; USER_LIB="$(find_binary MediaEngine)"
[[ -n "$OLD" && -n "$USER_LIB" ]] || { echo "ERROR: MPVKitRuntime or MediaEngine not found in $APP" >&2; exit 1; }
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT

for ARCH in $(lipo -archs "$OLD"); do
  # platform numbers: 1 macOS, 2 iOS, 7 iOS simulator
  read -r PLATFORM MIN < <(vtool -arch "$ARCH" -show-build "$OLD" | awk '/platform/{p=$2} /minos/{print p, $2; exit}')
  EXTRA=()
  case "$PLATFORM" in
    1|MACOS) SDK=macosx; SLICE=macos-arm64_x86_64; TARGET="$ARCH-apple-macos$MIN" ;;
    2|IOS) SDK=iphoneos; SLICE=ios-arm64; TARGET="$ARCH-apple-ios$MIN"; EXTRA=(-framework OpenGLES -framework UIKit) ;;
    7|IOSSIMULATOR) SDK=iphonesimulator; SLICE=ios-arm64_x86_64-simulator; TARGET="$ARCH-apple-ios$MIN-simulator"; EXTRA=(-framework OpenGLES -framework UIKit) ;;
    *) echo "ERROR: unknown platform $PLATFORM" >&2; exit 1 ;;
  esac
  SDKROOT="$(xcrun --sdk "$SDK" --show-sdk-path)"
  SWIFT="$(xcode-select -p)/Toolchains/XcodeDefault.xctoolchain/usr/lib/swift/$SDK"
  INPUTS=()
  for X in "$LIBS"/*.xcframework; do
    N="$(basename "$X" .xcframework)"
    [[ "$N" == Libluajit && "$SDK" != macosx ]] && continue   # used on Mac only
    F="$X/$SLICE/$N.framework/$N"; [[ -e "$F" ]] || F="$X/$SLICE/lib$N.a"
    [[ -e "$F" ]] || { echo "ERROR: $N has no $SLICE part" >&2; exit 1; }
    INPUTS+=("$F")
  done
  # the functions the app calls in this framework; the linker must keep them
  nm -arch "$ARCH" -m -u "$USER_LIB" | awk '/\(from MPVKitRuntime\)/{for(i=1;i<=NF;i++)if($i=="external")print $(i+1)}' | sort -u > "$T/needed"
  [[ -s "$T/needed" ]] || { echo "ERROR: the app does not seem to use MPVKitRuntime" >&2; exit 1; }
  sed 's/^/-Wl,-u,/' "$T/needed" > "$T/keep.rsp"
  xcrun --sdk "$SDK" clang -dynamiclib -target "$TARGET" -isysroot "$SDKROOT" -o "$T/$ARCH" "@$T/keep.rsp" "${INPUTS[@]}" \
    -install_name @rpath/MPVKitRuntime.framework/$( [[ "$SDK" == macosx ]] && echo Versions/A/ )MPVKitRuntime -compatibility_version 1 -current_version 1 \
    -L"$SWIFT" -L"$SDKROOT/usr/lib/swift" ${EXTRA[@]+"${EXTRA[@]}"} \
    -framework AVFoundation -framework AudioToolbox -framework CoreAudio -framework CoreFoundation -framework CoreGraphics \
    -framework CoreMedia -framework CoreText -framework CoreVideo -framework Foundation -framework IOSurface -framework Metal \
    -framework QuartzCore -framework VideoToolbox -lbz2 -lc++ -lexpat -liconv -lxml2 -lz
  nm -arch "$ARCH" -gUj "$T/$ARCH" | sort -u > "$T/have"
  MISSING="$(comm -23 "$T/needed" "$T/have")"
  [[ -z "$MISSING" ]] || { echo "ERROR: your libraries lack functions the app needs:" $MISSING >&2; exit 1; }
  echo "$ARCH: linked, $(wc -l < "$T/needed" | tr -d ' ') functions the app needs are present"
done
lipo -create $(for A in $(lipo -archs "$OLD"); do echo "$T/$A"; done) -output "$OUT/MPVKitRuntime"
echo "DONE: $OUT/MPVKitRuntime"
echo "Replace this file in your own copy of the app, then sign the copy again (see README):"
echo "  ${OLD#"$APP"/}"
