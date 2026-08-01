#!/bin/bash
# Read Radxa Cubie A7S thermal zones (run on board).
set -u

echo "=== Cubie A7S temperature ==="
echo "Time: $(date)"
echo

if compgen -G "/sys/class/thermal/thermal_zone*" >/dev/null; then
  for z in /sys/class/thermal/thermal_zone*; do
    type=$(cat "$z/type" 2>/dev/null || echo unknown)
    temp=$(cat "$z/temp" 2>/dev/null || echo "")
    if [[ -n "$temp" && "$temp" =~ ^[0-9]+$ ]]; then
      printf "  %-20s %6.1f C  (%s)\n" "$type" "$(echo "scale=1; $temp/1000" | bc)" "$z"
    fi
  done
else
  echo "No thermal_zone entries under /sys/class/thermal/"
fi

echo
echo "=== CPU frequency (if available) ==="
if [[ -f /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq ]]; then
  for cpu in /sys/devices/system/cpu/cpu[0-9]*; do
    n=${cpu##*cpu}
    f=$(cat "$cpu/cpufreq/scaling_cur_freq" 2>/dev/null || echo 0)
    ghz=$(echo "scale=2; $f/1000000" | bc 2>/dev/null || echo "?")
    echo "  cpu$n: ${ghz} GHz"
  done
fi

echo
echo "=== Throttle hint ==="
max=0
for z in /sys/class/thermal/thermal_zone*/temp; do
  t=$(cat "$z" 2>/dev/null || echo 0)
  [[ "$t" =~ ^[0-9]+$ ]] || continue
  (( t > max )) && max=$t
done
if (( max > 0 )); then
  c=$(echo "scale=1; $max/1000" | bc)
  if (( max >= 85000 )); then
    echo "  HOT: ${c} C — thermal throttling likely"
  elif (( max >= 70000 )); then
    echo "  WARM: ${c} C — normal under YOLO + camera load"
  else
    echo "  OK: ${c} C"
  fi
fi

echo
echo "Watch live: watch -n2 'for z in /sys/class/thermal/thermal_zone*/temp; do t=\$(cat \$z); echo \"\$z: \$(echo \"scale=1; \$t/1000\" | bc) C\"; done'"
