#!/usr/bin/env bash
# Empacota "dist/SEI Conversor.app" num .dmg com atalho para /Applications.
# Uso: packaging/macos/criar_dmg.sh VERSAO
set -euo pipefail
VERSAO="${1:?informe a versão}"
case "$(uname -m)" in arm64) ARQ="AppleSilicon" ;; *) ARQ="Intel" ;; esac
APP="dist/SEI Conversor.app"
DMG="dist/SEI-Conversor-${VERSAO}-macOS-${ARQ}.dmg"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp -R "$APP" "$TMP/"
ln -s /Applications "$TMP/Applications"
# Assinatura ad-hoc (sem Apple Developer ID): necessária para rodar em Apple Silicon.
codesign --force --deep --sign - "$TMP/SEI Conversor.app"
codesign --verify --deep --strict "$TMP/SEI Conversor.app"
# hdiutil às vezes falha com "Resource busy" nos runners; tenta de novo.
for tentativa in 1 2 3; do
  if hdiutil create -volname "SEI Conversor" -srcfolder "$TMP" -ov -format UDZO "$DMG"; then break; fi
  [ "$tentativa" = 3 ] && exit 1
  sleep 5
done
echo "$DMG"
