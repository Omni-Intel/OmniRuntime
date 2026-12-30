set -eu
here=$(cd "$(dirname "$0")" && pwd)
kit="$1"
out="$2"
mkdir -p "$out"
python3.12 -ISB - "$kit" "$out" <<'PY'
import zipfile,sys,pathlib
p=pathlib.Path(sys.argv[1])
with zipfile.ZipFile(pathlib.Path(sys.argv[2])/'payload.zip','w') as z:
 for f in sorted(p.rglob('*')):
  if f.is_file() and f.name!='channel-sdk-312.zip':z.write(f,f.relative_to(p))
PY
swiftc "$here"/{Provider,main}.swift -Xlinker -sectcreate -Xlinker __DATA -Xlinker __rtkit -Xlinker "$out/payload.zip" -o "$out/runtime-install"
codesign --force --sign - --timestamp=none "$out/runtime-install"
codesign --verify --strict "$out/runtime-install"
