#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
IMAGE_NAME="manager-bozp-oldlinux-build"
CONTAINER_NAME="manager-bozp-oldlinux-builder"

echo "== Manažer BOZP – build AppImage pro starší Linux =="
echo "Projekt: $PROJECT_DIR"

# Obraz staví jen systémové balíčky. Zdroje projektu se připojí až při běhu kontejneru,
# proto kontext nesmí být celý projekt.
DOCKER_CONTEXT="$(mktemp -d -p /tmp)"
cleanup_docker_context() {
  local context="${DOCKER_CONTEXT:-}"
  DOCKER_CONTEXT=""
  case "$context" in
    /tmp/*)
      if [ -d "$context" ] && [ ! -L "$context" ] && [ "$context" != "/tmp" ]; then
        rm -rf -- "$context"
      fi
      ;;
  esac
}
trap cleanup_docker_context EXIT

cat > "$DOCKER_CONTEXT/Dockerfile" <<'EOF'
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y \
    python3 python3-venv python3-pip \
    build-essential \
    libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 \
    libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
    libxcb-xinerama0 libxcb-xinput0 libxcb-randr0 libxcb-shape0 \
    libxcb-sync1 libxcb-xfixes0 libxcb1 libx11-xcb1 \
    wget curl file desktop-file-utils patchelf fuse \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
EOF

shopt -s nullglob dotglob
context_entries=("$DOCKER_CONTEXT"/*)
shopt -u nullglob dotglob
if [ "${#context_entries[@]}" -ne 1 ] || [ "$(basename "${context_entries[0]}")" != "Dockerfile" ]; then
  echo "Kontext Dockeru smí obsahovat jen Dockerfile."
  exit 1
fi

echo "== Stavím Docker image =="
docker build -t "$IMAGE_NAME" -f "$DOCKER_CONTEXT/Dockerfile" "$DOCKER_CONTEXT"
cleanup_docker_context
trap - EXIT

echo "== Odstraňuji případný starý kontejner =="
docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true

# Kontejner startuje jako root jen kvůli úklidu vlastních artefaktů.
# Sestavení pak běží pod UID a GID uživatele, který skript spustil.
HOST_UID="$(id -u)"
HOST_GID="$(id -g)"

echo "== Spouštím build uvnitř Ubuntu 22.04 =="
set +e
docker run --rm \
  --name "$CONTAINER_NAME" \
  -e HOST_UID="$HOST_UID" \
  -e HOST_GID="$HOST_GID" \
  -v "$PROJECT_DIR:/src" \
  -w /src \
  "$IMAGE_NAME" \
  bash -lc "$(cat <<'CONTAINER_SCRIPT'
    set -euo pipefail

    case "${HOST_UID:-}" in
      ""|*[!0-9]*) echo "CHYBA: neplatné UID sestavení."; exit 1 ;;
    esac
    case "${HOST_GID:-}" in
      ""|*[!0-9]*) echo "CHYBA: neplatné GID sestavení."; exit 1 ;;
    esac
    if ! command -v setpriv >/dev/null 2>&1; then
      echo "CHYBA: v obrazu chybí setpriv."
      exit 1
    fi

    echo "== Čistím starší build artefakty =="
    python3 -B /src/packaging/clean_old_release_artifacts.py --root /src

    install -d -o "$HOST_UID" -g "$HOST_GID" -m 700 /tmp/builder-home
    cat > /tmp/builder-run.sh << "BUILDER_SCRIPT"
set -euo pipefail
umask 022
export PYTHONDONTWRITEBYTECODE=1

echo "== Vytvářím venv =="
    python3 -m venv .venv-oldlinux
    source .venv-oldlinux/bin/activate

    echo "== Aktualizuji pip =="
    pip install --upgrade pip wheel setuptools

    echo "== Instaluji závislosti =="
    if [ -f requirements.txt ]; then
      pip install -r requirements.txt
    else
      echo "CHYBA: requirements.txt nenalezen."
      exit 1
    fi

    echo "== PyInstaller build =="
    pip install -r requirements-build.txt

    if [ ! -f /src/zdroje/preklady/qtbase_cs.qm ]; then
      echo "Chybí zdroje/preklady/qtbase_cs.qm (český Qt překlad)."
      exit 1
    fi

    mapfile -t QT_THEME_BINARIES < <(python3 -B -c "from core.packaging.qt_platform_plugins import pyinstaller_binary_specs; print(chr(10).join(pyinstaller_binary_specs()))")
    ADD_THEME_BINARIES=()
    for spec in "${QT_THEME_BINARIES[@]}"; do
      ADD_THEME_BINARIES+=(--add-binary "$spec")
    done

    pyinstaller \
      --onedir \
      --windowed \
      --name ManazerBOZP \
      --specpath build \
      --paths /src \
      --add-data "/src/moduly:moduly" \
      --add-data "/src/core:core" \
      --add-data "/src/ciselniky:ciselniky" \
      --add-data "/src/zdroje:zdroje" \
      --hidden-import PySide6.QtCharts \
      --hidden-import openpyxl \
      --hidden-import et_xmlfile \
      "${ADD_THEME_BINARIES[@]}" \
      /src/main.py

    QT_CHARTS_LIB="dist/ManazerBOZP/_internal/PySide6/Qt/lib/libQt6Charts.so.6"
    if [ ! -f "$QT_CHARTS_LIB" ]; then
      echo "Chybí knihovna QtCharts ($QT_CHARTS_LIB)."
      exit 1
    fi

    PORTAL_PLUGIN="dist/ManazerBOZP/_internal/PySide6/Qt/plugins/platformthemes/libqxdgdesktopportal.so"
    if [ ! -f "$PORTAL_PLUGIN" ]; then
      echo "Chybí Qt platform-theme plugin xdgdesktopportal ($PORTAL_PLUGIN)."
      exit 1
    fi

    python3 -B /src/packaging/overit_distribucni_balicek.py \
      --balicek dist/ManazerBOZP \
      --zdroj /src

    echo "== Připravuji AppDir =="
    APP_DISPLAY_NAME="$(python3 -B -c "from core.version import app_display_name; print(app_display_name())")"
    mkdir -p AppDir/usr/bin
    cp -r dist/ManazerBOZP/* AppDir/usr/bin/

    cat > AppDir/ManazerBOZP.desktop <<EOF
[Desktop Entry]
Type=Application
Name=${APP_DISPLAY_NAME}
Exec=ManazerBOZP
Icon=manazer-bozp
Categories=Office;
Terminal=false
EOF

    mkdir -p AppDir/usr/share/applications
    cp AppDir/ManazerBOZP.desktop AppDir/usr/share/applications/

    mkdir -p AppDir/usr/share/icons/hicolor/256x256/apps

    if [ -f ikona.png ]; then
      cp ikona.png AppDir/usr/share/icons/hicolor/256x256/apps/manazer-bozp.png
    elif [ -f icon.png ]; then
      cp icon.png AppDir/usr/share/icons/hicolor/256x256/apps/manazer-bozp.png
    else
      echo "UPOZORNĚNÍ: ikona.png/icon.png nenalezena, vytvářím jednoduchou ikonu."
      python3 - <<PY
try:
    from PIL import Image
    img = Image.new("RGBA", (256, 256), (255, 255, 255, 0))
    img.save("AppDir/usr/share/icons/hicolor/256x256/apps/manazer-bozp.png")
except Exception:
    import struct, zlib
    width = height = 256
    raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * width for _ in range(height))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t+d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    open("AppDir/usr/share/icons/hicolor/256x256/apps/manazer-bozp.png", "wb").write(png)
PY
    fi

    cat > AppDir/AppRun <<EOF
#!/usr/bin/env bash
HERE="\$(dirname "\$(readlink -f "\${0}")")"
exec "\${HERE}/usr/bin/ManazerBOZP" "\$@"
EOF
    chmod +x AppDir/AppRun

    echo "== Ověřuji linuxdeploy =="
    LINUXDEPLOY_APPIMAGE="/src/linuxdeploy-x86_64.AppImage"
    python3 /src/packaging/verify_linuxdeploy.py "$LINUXDEPLOY_APPIMAGE"
    chmod +x "$LINUXDEPLOY_APPIMAGE"

    echo "== Rozbaluji linuxdeploy bez FUSE =="
    LINUXDEPLOY_WORKDIR="$(mktemp -d)"
    (
      cd "$LINUXDEPLOY_WORKDIR"
      "$LINUXDEPLOY_APPIMAGE" --appimage-extract >/dev/null
    )
    LINUXDEPLOY="$LINUXDEPLOY_WORKDIR/squashfs-root/AppRun"

    # --- vyber-vystupni-appimage ---
    snapshot_appimages() {
      local dest="$1"
      (
        shopt -s nullglob
        local path
        for path in ./*.AppImage; do
          stat --printf '%i\t%s\t%Y\t%n\n' "$path"
        done | LC_ALL=C sort
      ) > "$dest"
    }

    publish_built_appimage() {
      local before="$1"
      local after="$2"
      local output_name="ManagerBOZP-oldlinux.AppImage"
      local -a candidates=()
      local line path base

      while IFS= read -r line; do
        [ -z "$line" ] && continue
        path="${line##*$'\t'}"
        base="$(basename "$path")"
        if [ "$base" = "linuxdeploy-x86_64.AppImage" ]; then
          continue
        fi
        candidates+=("$path")
      done < <(comm -13 "$before" "$after")

      if [ "${#candidates[@]}" -eq 0 ]; then
        echo "AppImage nebyl vytvořen. Starší balíčky v pracovním adresáři zůstaly nedotčené."
        exit 1
      fi
      if [ "${#candidates[@]}" -gt 1 ]; then
        echo "Sestavení změnilo více AppImage souborů a výsledek nelze určit:"
        printf ' - %s\n' "${candidates[@]}"
        exit 1
      fi

      if [ "$(basename "${candidates[0]}")" != "$output_name" ]; then
        mv -- "${candidates[0]}" "$output_name"
      fi
      chmod 755 ManagerBOZP-oldlinux.AppImage
    }
    # --- konec-vyber-vystupni-appimage ---

    echo "== Tvořím AppImage =="
    appimage_before="$(mktemp)"
    appimage_after="$(mktemp)"
    snapshot_appimages "$appimage_before"
    "$LINUXDEPLOY" \
      --appdir AppDir \
      --output appimage
    snapshot_appimages "$appimage_after"
    publish_built_appimage "$appimage_before" "$appimage_after"
    rm -f "$appimage_before" "$appimage_after"

    echo "== HOTOVO =="
    ls -lh ManagerBOZP-oldlinux.AppImage
    stat -c "%u:%g %a %n" ManagerBOZP-oldlinux.AppImage

    python3 -B /src/packaging/clean_old_release_artifacts.py \
      --root /src \
      --only squashfs-root \
      --temp "$LINUXDEPLOY_WORKDIR"
BUILDER_SCRIPT
    chown "$HOST_UID:$HOST_GID" /tmp/builder-run.sh
    chmod 700 /tmp/builder-run.sh

    echo "== Sestavuji jako uživatel ${HOST_UID}:${HOST_GID} =="
    exec setpriv \
      --reuid="$HOST_UID" \
      --regid="$HOST_GID" \
      --clear-groups \
      --no-new-privs \
      --inh-caps=-all \
      env HOME=/tmp/builder-home \
      bash /tmp/builder-run.sh
CONTAINER_SCRIPT
)"
docker_status=$?
set -e
if [ "$docker_status" -ne 0 ]; then
  echo "Sestavení v kontejneru skončilo s kódem ${docker_status}."
  exit "$docker_status"
fi

OUTPUT_APPIMAGE="$PROJECT_DIR/ManagerBOZP-oldlinux.AppImage"
owner_uid="$(stat -c "%u" "$OUTPUT_APPIMAGE")"
owner_gid="$(stat -c "%g" "$OUTPUT_APPIMAGE")"
owner_mode="$(stat -c "%a" "$OUTPUT_APPIMAGE")"
if [ "$owner_uid" != "$HOST_UID" ] || [ "$owner_gid" != "$HOST_GID" ] || [ "$owner_mode" != "755" ]; then
  echo "CHYBA: $OUTPUT_APPIMAGE patří ${owner_uid}:${owner_gid} a má oprávnění ${owner_mode}."
  echo "Má patřit uživateli sestavení ${HOST_UID}:${HOST_GID} a mít oprávnění 755."
  exit 1
fi

foreign_output="$(
  find "$PROJECT_DIR/build" "$PROJECT_DIR/dist" "$PROJECT_DIR/AppDir" "$PROJECT_DIR/.venv-oldlinux" \
    \( ! -user "$HOST_UID" -o ! -group "$HOST_GID" \) \
    -print -quit
)"
if [ -n "$foreign_output" ]; then
  echo "CHYBA: výstup sestavení nepatří uživateli, který sestavení spustil: $foreign_output"
  exit 1
fi

echo
echo "Hotovo:"
echo "$OUTPUT_APPIMAGE"
