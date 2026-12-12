#!/usr/bin/env bash
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "=================================================================="
echo "⚡ SMART ENERGY METER — REAL ESP32 HARDWARE SERVER (NO SIMULATOR)"
echo "=================================================================="

lsof -ti:8080 | xargs kill -9 2>/dev/null
pkill -f "simulator.py" 2>/dev/null
sleep 0.5

LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')
echo "🌐 Laptop IPv4 Address : ${LOCAL_IP:-Check Wi-Fi Settings}"
echo "🎯 ESP32 Telemetry URL : http://${LOCAL_IP:-YOUR_LAPTOP_IP}:8080/api/v1/telemetry"
echo "=================================================================="
echo "Press Ctrl+C to stop the server."
echo ""

if command -v open >/dev/null 2>&1; then
    (sleep 1.5 && open "http://127.0.0.1:8080") &
elif command -v xdg-open >/dev/null 2>&1; then
    (sleep 1.5 && xdg-open "http://127.0.0.1:8080") &
fi

python3 server.py
