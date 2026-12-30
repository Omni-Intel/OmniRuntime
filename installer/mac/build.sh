#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p work dist
team="${DEVELOPER_TEAM:-}"
[[ -z "$team" || "$team" =~ ^[A-Z0-9]{10}$ ]] || exit 1
digest=$(awk 'NR==1{print $1}' ../payload.sha256)
[[ "$digest" =~ ^[a-f0-9]{64}$ ]]
case "${1:-distribution}" in
  distribution)
    app="dist/OmniRuntime Setup.app"
    id=cn.omni.runtime.setup
    name="OmniRuntime Setup"
    flags=(-D DISTRIBUTION)
    ;;
  office-manual)
    [[ -z "$team" ]] || { echo "Office-only build must not use distribution credentials"; exit 1; }
    app="office/OmniRuntime Office Setup R2.app"
    id=cn.omni.runtime.setup.office.manual
    name="OmniRuntime Office Setup R2"
    flags=(-D OFFICE_MANUAL)
    ;;
  *) exit 2 ;;
esac
# Separate generated sources also allow parallel review builds.
generated="work/$id.swift"
mkdir -p "$app/Contents/"{MacOS,Resources}
cp ../payload.zip "$app/Contents/Resources/"
[[ "$(shasum -a 256 "$app/Contents/Resources/payload.zip"|awk '{print $1}')" == "$digest" ]]
printf 'enum Build { static let digest="%s",team="%s" }\n' "$digest" "$team" >"$generated"
cat >"$app/Contents/Info.plist" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleName</key><string>$name</string>
<key>CFBundleIdentifier</key><string>$id</string>
<key>CFBundleExecutable</key><string>OmniRuntimeSetup</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1229.32</string>
<key>CFBundleShortVersionString</key><string>2026.12.29.3</string>
<key>LSMinimumSystemVersion</key><string>12.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
XML
swiftc "${flags[@]}" -swift-version 5 -target arm64-apple-macosx12.0 -module-cache-path "$PWD/work/modules" -O Trust.swift Setup.swift "$generated" -o "$app/Contents/MacOS/OmniRuntimeSetup"
codesign --force --sign - --options runtime --timestamp=none "$app"
codesign --verify --strict "$app"
shasum -a 256 "$app/Contents/MacOS/OmniRuntimeSetup" "$app/Contents/Resources/payload.zip"
codesign --verify --strict -R="identifier \"$id\"" "$app"
echo "Local ad hoc review only. Never distribute this build."
