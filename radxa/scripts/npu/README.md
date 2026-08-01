# Radxa A733 NPU — Vivante ACUITY / VIPLite toolchain (run on WSL2 Ubuntu x86_64)

Windows cannot run the Pegasus converter natively. Use **WSL2** or a Linux PC.

## Prerequisites

1. [WSL2 Ubuntu 22.04](https://learn.microsoft.com/en-us/windows/wsl/install)
2. Docker in WSL: `sudo apt install docker.io && sudo usermod -aG docker $USER`
3. Radxa Model Zoo — [model-zoo-download](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/model-zoo-download)

   Or direct download in WSL:
   ```bash
   bash ~/radxa/scripts/npu/download_toolchain.sh
   # wget https://dl.radxa.com/cubie/allwinner-model-zoo.tar.gz
   ```

Image for **A733 (Cubie A7S)**: `ubuntu-npu:v2.0.10.1`

```bash
# In WSL — after loading docker image from Radxa
docker load -i ubuntu-npu_v2.0.10.1.tar
docker run -it --name model-zoo -v $HOME/axonyx-npu:/workspace axonyx/ubuntu-npu:v2.0.10.1
```

(Adjust image name to match your downloaded tarball.)

## Step 1 — Export ONNX on Windows (already done)

```powershell
py -3 training/export_bird_yolo26s_radxa.py
```

Copy `training/radxa/bird_yolo26s_v7_640.onnx` into WSL:

```bash
mkdir -p ~/axonyx-npu/models
cp /mnt/d/Git/AI_bird_repellent/training/radxa/bird_yolo26s_v7_640.onnx ~/axonyx-npu/models/
```

## Step 2 — Use Radxa YOLO26 example as template

Inside Model Zoo, copy `examples/yolo26/` layout:

1. Place pruned ONNX in `convert_model/python/`
2. Run `onnx_extract.py` (Radxa script — removes unsupported ops)
3. In Docker container:
   ```bash
   cd /workspace/examples/yolo26/convert_model
   ./pegasus_import.sh bird_yolo26s_5
   ./pegasus_quantize.sh bird_yolo26s_5 pcq 12   # use ~12 calibration images from your bird dataset
   ./pegasus_export_ovx_nbg.sh bird_yolo26s_5 pcq a733
   ```
4. Output: `model/bird_yolo26s_5_pcq_a733.nb`

## Step 3 — Adapt postprocess for 5 classes

Radxa `yolov26_6_post.cpp` defaults to **80 COCO classes**.

Our classes: `bird`, `flocks`, `unwanted_birds`, `crows`, `idle_bird`.

Change `num_classes` and label table when integrating into `thunder_server` NPU path.

## Step 4 — Deploy to Cubie

```bash
scp model/*.nb radxa@192.168.137.64:~/models/
scp -r yolo26_demo_linux_a733/* radxa@192.168.137.64:~/npu_demo/
```

On Cubie:

```bash
echo 'export LD_LIBRARY_PATH=$HOME/lib:$LD_LIBRARY_PATH' >> ~/.bashrc
sudo chmod 666 /dev/vipcore
cd ~/npu_demo && ./yolo26_demo_a733 -nb ~/models/bird_yolo26s_5_pcq_a733.nb -i test.jpg
```

## Integration plan (Python thunder_server)

| Phase | Backend | Notes |
|-------|---------|-------|
| **Now** | `--backend onnx` | Ultralytics + onnxruntime on CPU |
| **Next** | subprocess to `yolo26_demo_a733` per frame | Quick NPU validation |
| **Later** | VIPLite Python/C++ binding in detection thread | Production |

## Accuracy notes

| Stage | Expected impact |
|-------|-----------------|
| FP32 ONNX on CPU | ~same as `.pt` |
| PCQ INT8 `.nb` | Small drop — run `yolo val` on bird val set after deploy |

Official perf (YOLO26s 640 on A733): ~28.7 FPS inference only ([Radxa docs](https://docs.radxa.com/en/cubie/a7s/app-dev/npu-dev/model-zoo/yolo26)).
