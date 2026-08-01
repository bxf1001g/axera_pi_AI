# Phase 2b-a — persistent NPU worker + 2×2 tiling in production

**Status:** implemented in repo; rebuild demo with `--server` on WSL, deploy to Cubie, then bench.

## What changed

| Component | Change |
|-----------|--------|
| `patch_bird_demo_server.py` | Adds `--server` to `yolo26_demo_a733` — load `.nb` once, `INFER <path>` on stdin |
| `npu_persistent.py` | Python bridge to long-lived demo process |
| `npu_detector.py` | Persistent worker + `infer_mode=tile_2x2` (default for NPU) |
| `field_config.py` | NPU defaults: conf 0.40, 25 fps, 1080p stream, tile_2x2 |
| `thunder_server.py` | `--infer-mode`, `--tile-overlap` |

## Build server demo (WSL)

```bash
bash /mnt/d/Git/AI_bird_repellent/radxa/scripts/npu/phase1_build_demo.sh
```

Deploy:

```bash
scp -r ~/axonyx-npu/bird_yolo26s_5/install/yolo26_demo_linux_a733/* radxa@192.168.137.64:~/npu_demo/
```

## Run pond trial

```bash
export LD_LIBRARY_PATH=$HOME/npu_demo/lib:$LD_LIBRARY_PATH
cd ~/radxa
PYTHONPATH=$HOME/radxa python3 thunder_server.py \
  --backend npu \
  --source imx415 --capture-device /dev/video5 \
  --capture-width 1920 --capture-height 1080 --no-large-mode \
  --capture-fps 25 --warmup-frames 10 \
  --stream-width 1920 --stream-height 1080 \
  --imgsz 640 --infer-every 1 --conf 0.40 \
  --infer-mode tile_2x2 --tile-overlap 0.15 \
  --confirm-hits 2 --frames 2
```

## Fallbacks

| Env / flag | Behavior |
|------------|----------|
| Demo without `--server` | Phase 2a subprocess per tile (~640 ms / 2×2 frame) |
| `AXONYX_NPU_LEGACY=1` | Force Phase 2a subprocess |
| `--infer-mode full` | Single 640 letterbox (faster, fewer distant birds) |

## Expected timing (A733, bird .nb)

| Mode | Per full 1080p frame |
|------|----------------------|
| 2a subprocess, tile_2x2 | ~600–700 ms |
| **2b-a server, tile_2x2** | **~200–400 ms** (4× ~35 ms infer + post) |
| 2b-b ctypes VIPLite | ~120–150 ms (Phase 2b-b if needed) |

Radxa doc baseline: ~35 ms infer + ~6 ms post when network stays loaded.

## Next (2b-b)

Only if pond results need more speed after 2b-a: native `libNBGlinker.so` ctypes, no demo subprocess.

## References

- [Radxa YOLO26 NPU](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26)
- `docs/radxa/NPU_DEPLOY.md`
- `docs/radxa/PHASE2_STATUS.md` (Phase 2a)
