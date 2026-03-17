#!/bin/bash
PROFILE_DIR="$HOME/Library/Application Support/Google/Chrome"
PROFILE_NAME="Default"

echo "Menutup Chrome..."
pkill -x "Google Chrome" 2>/dev/null
sleep 3

# Hapus lock file agar Chrome bisa dibuka ulang
rm -f "$PROFILE_DIR/SingletonLock"
rm -f "$PROFILE_DIR/SingletonCookie"
rm -f "$PROFILE_DIR/SingletonSocket"

echo "Membuka Chrome dengan profile $PROFILE_NAME + remote debugging port 9222..."
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir="$PROFILE_DIR" \
  --profile-directory="$PROFILE_NAME" \
  --no-first-run \
  --no-default-browser-check \
  "https://cat.bkn.go.id/simulasi/" \
  &> /tmp/chrome_debug.log &

echo -n "Menunggu Chrome siap"
for i in $(seq 1 20); do
  sleep 1
  if curl -s http://127.0.0.1:9222/json/version > /dev/null 2>&1; then
    echo ""
    echo "✅ Chrome siap dengan profile $PROFILE_NAME!"
    echo "👉 Login di Chrome, lalu jalankan:"
    echo "   .venv/bin/python3 test_login.py"
    exit 0
  fi
  echo -n "."
done
echo ""
echo "❌ Gagal. Cek log: cat /tmp/chrome_debug.log"
