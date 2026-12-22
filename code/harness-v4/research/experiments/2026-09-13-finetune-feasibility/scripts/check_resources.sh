#!/bin/bash
# オープンモデルを呼ぶ前に、機械の空きを 3 分空けて 2 回測る。見る物は、メモリの追い出し（vm_stat の Swapouts）の増分と、1 分の load average。
# Swapouts の増分が 100 を超えた時と、load average が 2 回のどちらかで 8 以上だった時は、終わりの値 1 を返し、呼ぶ側は何も送らずに止まる（ほかの表示は参考）。
set -uo pipefail

read_metrics() {
  local VM_STAT_OUT PAGE_SIZE
  VM_STAT_OUT=$(vm_stat)
  PAGE_SIZE=$(sysctl -n hw.pagesize)
  PAGES_FREE=$(echo "$VM_STAT_OUT" | awk -F'[ .]+' '/Pages free/ {print $3}')
  PAGES_INACTIVE=$(echo "$VM_STAT_OUT" | awk -F'[ .]+' '/Pages inactive/ {print $3}')
  PAGES_PURGEABLE=$(echo "$VM_STAT_OUT" | awk -F'[ .]+' '/Pages purgeable/ {print $3}')
  PAGES_SPECULATIVE=$(echo "$VM_STAT_OUT" | awk -F'[ .]+' '/Pages speculative/ {print $3}')
  SWAPOUTS=$(echo "$VM_STAT_OUT" | awk -F'[ .]+' '/Swapouts/ {print $2}')
  LOAD1=$(uptime | awk -F'load averages?:' '{print $2}' | awk '{print $1}')
  USABLE_GB=$(python3 -c "print(f'{(${PAGES_FREE:-0}+${PAGES_INACTIVE:-0}+${PAGES_PURGEABLE:-0}+${PAGES_SPECULATIVE:-0}) * $PAGE_SIZE / (1024**3):.3f}')")
}

TS1=$(date '+%Y-%m-%d %H:%M:%S %Z')
read_metrics
SWAPOUTS_1=$SWAPOUTS; LOAD1_1=$LOAD1; USABLE_1=$USABLE_GB; FREE_1=$PAGES_FREE
echo "--- 測定1: $TS1 ---"
echo "  swapouts累積=${SWAPOUTS_1}  load1=${LOAD1_1}  参考:使えるメモリ概算=${USABLE_1}GB (Pages free単独=${FREE_1}ページ)"

sleep 180

TS2=$(date '+%Y-%m-%d %H:%M:%S %Z')
read_metrics
SWAPOUTS_2=$SWAPOUTS; LOAD1_2=$LOAD1; USABLE_2=$USABLE_GB; FREE_2=$PAGES_FREE
echo "--- 測定2 (3分後): $TS2 ---"
echo "  swapouts累積=${SWAPOUTS_2}  load1=${LOAD1_2}  参考:使えるメモリ概算=${USABLE_2}GB (Pages free単独=${FREE_2}ページ)"

SWAPOUT_DELTA=$((SWAPOUTS_2 - SWAPOUTS_1))
echo "--- 判定 ---"
echo "  swapouts増分(${TS1} -> ${TS2}, 3分間隔): ${SWAPOUT_DELTA}"
echo "  load1: ${LOAD1_1} -> ${LOAD1_2}"
echo "  ollama ps: $(curl -s --max-time 5 http://localhost:11434/api/ps 2>/dev/null || echo '{"error":"unreachable"}')"

LOAD_OK=$(python3 -c "print(1 if float('$LOAD1_1') < 8.0 and float('$LOAD1_2') < 8.0 else 0)")

if [ "$SWAPOUT_DELTA" -le 100 ] && [ "$LOAD_OK" = "1" ]; then
  echo "RESOURCE_CHECK: OK (swapouts増分ほぼ0、load1<8)。実行してよい。"
  exit 0
else
  echo "RESOURCE_CHECK: NG (swapouts増分=${SWAPOUT_DELTA}, load_ok=${LOAD_OK})。実行しない。"
  exit 1
fi
