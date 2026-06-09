from flask import Flask, Response, jsonify, request
import logging
import spidev
import time
import threading
from pathlib import Path

import yaml

from bird_detector import BirdDetectionLoop, DetectionState
from lora_protocol import (
    CMD_FIRE,
    CMD_STOP,
    WIRE_LEN,
    NonceManager,
    build_wire_packet,
)

nonce_manager = NonceManager()

# ==========================================
# 1. SPI / LoRa Hardware Setup
# ==========================================
SPI_BUS = 1
SPI_DEVICE = 0

try:
    spi = spidev.SpiDev()
    spi.open(SPI_BUS, SPI_DEVICE)
    spi.max_speed_hz = 100000 
    spi.mode = 0
except Exception as e:
    print(f"Warning: SPI not opened. {e}")

def write_reg(addr, value):
    spi.xfer2([addr | 0x80, value])

def read_reg(addr):
    return spi.xfer2([addr & 0x7F, 0x00])[1]

def write_fifo(data):
    spi.xfer2([0x80] + list(data))


def init_lora():
    """Exact register sequence from the proven plaintext Axera Pi bridge."""
    write_reg(0x01, 0x00)
    time.sleep(0.1)
    write_reg(0x01, 0x88)
    time.sleep(0.1)
    write_reg(0x01, 0x89)
    time.sleep(0.1)
    write_reg(0x06, 0x6C); write_reg(0x07, 0x40); write_reg(0x08, 0x00)  # 433 MHz
    write_reg(0x09, 0x8F); write_reg(0x0B, 0x2B); write_reg(0x0C, 0x23)  # +20 dBm
    write_reg(0x1D, 0x76); write_reg(0x1E, 0x94); write_reg(0x20, 0x00)  # modem
    write_reg(0x21, 0x08); write_reg(0x39, 0x12)
    write_reg(0x0E, 0x00); write_reg(0x0F, 0x00)

# Ensure hardware locks in before starting web server
init_lora()

# SPI bus locking for thread safety when web server and YOLO run concurrently
lora_lock = threading.Lock()
params_lock = threading.Lock()
last_fire_at = 0.0


def send_lora_packet(cmd, params=None):
    """Encrypt and transmit a 48-byte binary LoRa packet."""
    with lora_lock:
        nonce = nonce_manager.next()
        wire = build_wire_packet(cmd, nonce, params)
        if len(wire) != WIRE_LEN:
            raise ValueError(f"wire packet must be {WIRE_LEN} bytes")

        print(f"[LoRa TX] cmd=0x{cmd:02x} nonce={nonce} len={len(wire)}")
        data = list(wire)
        # SPI TX order matches proven send_lora_command() — only payload is encrypted bytes
        write_reg(0x0D, 0x00)
        write_fifo(data)
        write_reg(0x22, len(data))
        write_reg(0x40, 0x40)
        write_reg(0x12, 0xFF)
        write_reg(0x01, 0x8B)  # TX mode (Axera Pi verified)

        timeout = time.time() + 2.0
        while time.time() < timeout:
            if (read_reg(0x12) & 0x08) == 0x08:
                break
            time.sleep(0.01)

        write_reg(0x12, 0xFF)
        write_reg(0x01, 0x89)  # standby (Axera Pi verified)


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("axonyx")

CONFIG_PATH = Path(__file__).with_name("config.yaml")
detection_state = DetectionState()
detection_loop = None


def load_config():
    if not CONFIG_PATH.exists():
        log.warning("No %s — copy config.example.yaml and edit for Phase 3", CONFIG_PATH.name)
        return None
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _get_fire_params():
    with params_lock:
        return dict(params)


def _auto_fire(fire_params):
    global last_fire_at
    send_lora_packet(CMD_FIRE, fire_params)
    with params_lock:
        last_fire_at = time.time()
    with detection_state.lock:
        detection_state.last_fire_at = last_fire_at


def start_bird_detection(cfg):
    global detection_loop
    detection_loop = BirdDetectionLoop(cfg, detection_state, _get_fire_params, _auto_fire)
    detection_loop.start()
    log.info("Bird detection loop started (RTSP + YOLO)")

# ==========================================
# 2. Flask Web Server & Logic
# ==========================================
app = Flask(__name__)

# Global Parameters (Default)
params = {
    'pf': 15000, 'gf': 350, 'gp': 6, 'gg': 100,
    'sd': 0, 'sk': 500, 'sr': 3, 'sg': 300,
    'ex': 15000, 'cd': 5000
}

@app.route('/')
def index():
    return HTML_PAGE

@app.route('/settings')
def settings():
    with params_lock:
        for key in params.keys():
            if key in request.args:
                params[key] = int(request.args.get(key))
        msg = (
            f"Saved! Gas:{params['gf']}ms x{params['gp']} | "
            f"Spark:{params['sk']}ms x{params['sr']} | Purge:{params['pf']}ms"
        )
    print(f"[Settings Update] {msg}")
    return msg


def _fire_lora():
    global last_fire_at
    with params_lock:
        fire_params = dict(params)
    send_lora_packet(CMD_FIRE, fire_params)
    with params_lock:
        last_fire_at = time.time()
    with detection_state.lock:
        detection_state.last_fire_at = last_fire_at


@app.route('/fire')
def fire():
    threading.Thread(target=_fire_lora, daemon=True).start()
    return "Sequence started!"


@app.route('/test')
def test():
    comp = request.args.get('c')
    state = request.args.get('s')

    if comp == 'all' and state == 'off':
        threading.Thread(
            target=send_lora_packet, args=(CMD_STOP,), daemon=True
        ).start()
        return "🛑 EMERGENCY STOP SENT VIA LORA"
    return f"Note: Individual '{comp}' LoRa tests require C++ update. Use Emergency Stop."

@app.route('/status')
def status():
    with detection_state.lock:
        payload = {
            "firing": False,
            "step": "READY",
            "detection": {
                "armed": detection_state.armed,
                "fps": round(detection_state.fps, 1),
                "confirmed_birds": detection_state.confirmed_birds,
                "total_fires": detection_state.total_fires,
                "model_loaded": detection_state.model_loaded,
                "camera_ok": detection_state.camera_ok,
                "last_error": detection_state.last_error,
            },
        }
    return jsonify(payload)


@app.route('/api/arm')
def api_arm():
    v = request.args.get("v", "true").lower() == "true"
    with detection_state.lock:
        detection_state.armed = v
    log.info("Auto-fire armed = %s", v)
    return jsonify({"armed": v})


@app.route('/stream')
def stream():
    cfg = load_config() or {}
    target_dt = 1.0 / max(1, int(cfg.get("ui", {}).get("stream_fps", 10)))

    def gen():
        while True:
            with detection_state.lock:
                jpg = detection_state.last_frame_jpg
            if jpg:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(target_dt)

    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

# ==========================================
# 3. The Front-End UI
# ==========================================
# This is your exact HTML/CSS/JS ported cleanly into Python.
HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width,initial-scale=1.0,user-scalable=no"/>
  <title>Axonyx Gun v3.1</title>
  <style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{background:#0d0d1a;color:#e0e0ff;font-family:'Segoe UI',sans-serif;display:flex;flex-direction:column;align-items:center;padding:24px 16px}
    h1{font-size:1.5rem;color:#a78bfa;letter-spacing:2px}
    .sub{font-size:.8rem;color:#6b7280;margin-bottom:24px;text-align:center}
    .card{background:#1a1a2e;border:1px solid #2d2d4e;border-radius:12px;padding:16px;width:100%;max-width:380px;margin-bottom:16px}
    .card h3{font-size:.85rem;color:#a78bfa;margin-bottom:12px}
    .status{text-align:center;padding:20px}
    .step-label{font-size:.7rem;color:#6b7280;margin-bottom:4px}
    .step-val{font-size:1.2rem;font-weight:700;color:#34d399;min-height:1.5em}
    .step-val.active{color:#facc15;animation:pulse 1s infinite}
    .step-val.bang{color:#f87171;animation:blink .3s 3}
    @keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
    @keyframes blink{0%,100%{opacity:1}50%{opacity:0}}
    .seq{display:flex;gap:4px;justify-content:center;margin-top:12px;flex-wrap:wrap}
    .seq-step{font-size:.6rem;padding:4px 8px;border-radius:6px;background:#2d2d4e;color:#9ca3af}
    .seq-step.on{background:#7c3aed;color:#fff}
    .seq-step.done{background:#065f46;color:#34d399}
    .fire-wrap{display:flex;justify-content:center;margin:8px 0 16px}
    .fire-btn{width:160px;height:160px;border-radius:50%;border:4px solid #7c3aed;background:radial-gradient(circle,#4c1d95,#1e1b4b);color:#fff;font-size:1rem;font-weight:700;letter-spacing:2px;cursor:pointer;box-shadow:0 0 30px #7c3aed88;transition:all .15s;outline:none;-webkit-tap-highlight-color:transparent}
    .fire-btn:active{transform:scale(.93)}
    .fire-btn.disabled{border-color:#374151;background:radial-gradient(circle,#1f2937,#111827);box-shadow:none;cursor:not-allowed;color:#6b7280}
    .fire-btn.boom{border-color:#f87171;background:radial-gradient(circle,#7f1d1d,#1a0000);box-shadow:0 0 60px #f87171cc}
    .test-row{display:flex;gap:8px;margin-bottom:10px}
    .tbtn{flex:1;padding:10px 6px;border-radius:8px;border:none;font-size:.78rem;font-weight:600;cursor:pointer;color:#fff;transition:all .1s}
    .tbtn:active{transform:scale(.95)}
    .tbtn.gas{background:#0d9488}
    .tbtn.spark{background:#dc2626}
    .tbtn.fan{background:#2563eb}
    .tbtn.off{background:#374151}
    .row{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}
    .row label{font-size:.78rem;color:#9ca3af;flex:1}
    .row input[type=range]{width:110px;accent-color:#7c3aed}
    .row span{font-size:.78rem;color:#e0e0ff;width:52px;text-align:right}
    .apply{width:100%;padding:10px;border-radius:8px;border:none;background:#7c3aed;color:#fff;font-weight:600;font-size:.85rem;cursor:pointer;margin-top:4px}
    .apply:active{background:#5b21b6}
    .log{font-size:.7rem;color:#6b7280;max-height:120px;overflow-y:auto;margin-top:8px;font-family:monospace;line-height:1.6}
    .log .entry{border-bottom:1px solid #2d2d4e;padding:2px 0}
    .log .ts{color:#4b5563}
    .log .ev{color:#a78bfa}
    .toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:#374151;color:#fff;padding:8px 20px;border-radius:20px;font-size:.8rem;opacity:0;transition:opacity .3s;pointer-events:none;z-index:99}
    .toast.show{opacity:1}
  </style>
</head>
<body>
  <h1>⚡ AXONYX GUN v3.1</h1>
  <div class="sub">Axera-Pi LoRa Transmitter Mode<br>Chamber: 250×100mm · Barrel: 600×50mm</div>
  <div class="card" style="padding:10px 16px;margin-bottom:12px">
    <div style="font-size:.75rem;color:#9ca3af">YOLO auto-fire: <span id="detStatus">checking…</span></div>
    <div style="margin-top:8px;display:flex;gap:8px">
      <button class="tbtn gas" style="flex:1" onclick="setArm(true)">ARM YOLO</button>
      <button class="tbtn off" style="flex:1" onclick="setArm(false)">DISARM YOLO</button>
    </div>
  </div>

  <div class="card status">
    <div class="step-label">CURRENT STEP</div>
    <div class="step-val" id="sv">READY</div>
    <div class="seq" id="seq">
      <div class="seq-step" id="s0">PURGE</div>
      <div class="seq-step" id="s1">GAS FILL</div>
      <div class="seq-step" id="s2">SETTLE</div>
      <div class="seq-step" id="s3">SPARK</div>
      <div class="seq-step" id="s4">EXHAUST</div>
    </div>
  </div>

  <div class="fire-wrap">
    <button class="fire-btn" id="fireBtn" onclick="fire()">🔥<br>FIRE</button>
  </div>

  <div class="card">
    <h3>🧪 OVERRIDE CONTROLS</h3>
    <div class="test-row">
      <button class="tbtn off" style="background:#991b1b" onclick="test('all','off')">🛑 EMERGENCY STOP ALL</button>
    </div>
  </div>

  <div class="card">
    <h3>⏱ SEQUENCE TIMING</h3>
    <div class="row"><label>Purge 💨</label><input type="range" id="pf" min="0" max="30000" step="1000" value="15000" oninput="lbl('pf','pfl','ms')"/><span id="pfl">15000ms</span></div>
    <div class="row"><label>Gas Burst</label><input type="range" id="gf" min="50" max="1000" step="25" value="120" oninput="lbl('gf','gfl','ms')"/><span id="gfl">120ms</span></div>
    <div class="row"><label>Pulses</label><input type="range" id="gp" min="1" max="10" step="1" value="2" oninput="lbl('gp','gpl','×')"/><span id="gpl">2×</span></div>
    <div class="row"><label>Pulse Gap</label><input type="range" id="gg" min="100" max="2000" step="50" value="300" oninput="lbl('gg','ggl','ms')"/><span id="ggl">300ms</span></div>
    <div class="row"><label>Settle</label><input type="range" id="sd" min="0" max="8000" step="250" value="0" oninput="lbl('sd','sdl','ms')"/><span id="sdl">0ms</span></div>
    <div class="row"><label>Spark</label><input type="range" id="sk" min="200" max="2000" step="100" value="500" oninput="lbl('sk','skl','ms')"/><span id="skl">500ms</span></div>
    <div class="row"><label>Spark Retries</label><input type="range" id="sr" min="1" max="5" step="1" value="3" oninput="lbl('sr','srl','×')"/><span id="srl">3×</span></div>
    <div class="row"><label>Spark Gap</label><input type="range" id="sg" min="100" max="1000" step="50" value="300" oninput="lbl('sg','sgl','ms')"/><span id="sgl">300ms</span></div>
    <div class="row"><label>Exhaust</label><input type="range" id="ex" min="1000" max="30000" step="1000" value="15000" oninput="lbl('ex','exl','ms')"/><span id="exl">15000ms</span></div>
    <div class="row"><label>Cooldown</label><input type="range" id="cd" min="2000" max="20000" step="500" value="5000" oninput="lbl('cd','cdl','ms')"/><span id="cdl">5000ms</span></div>
    <button class="apply" onclick="applySettings()">💾 Apply Settings</button>
  </div>

  <div class="card">
    <h3>📋 EVENT LOG</h3>
    <div class="log" id="log"></div>
  </div>

  <div class="toast" id="toast"></div>

<script>
  let busy = false;
  function fire() {
    if (busy) return;
    busy = true;
    const btn = document.getElementById('fireBtn');
    const sv  = document.getElementById('sv');
    btn.classList.add('boom');

    fetch('/fire').then(r=>r.text()).then(m=>{toast(m);addLog('LORA TX',m)}).catch(()=>toast('Connection error'));

    const pf = +$('pf').value, gf = +$('gf').value, sd = +$('sd').value;
    const sk = +$('sk').value, ex = +$('ex').value, cd = +$('cd').value;
    const gp = +$('gp').value, gg = +$('gg').value;
    const sr = +$('sr').value, sg = +$('sg').value;
    const gasTotalMs = gf*gp + gg*(gp-1);
    const sparkTotalMs = sk*sr + sg*(sr-1);

    let t = 0;
    setStep('PURGE 💨','s0',t);
    t += pf;
    setStep('GAS FILL ('+gp+'×'+gf+'ms)','s1',t);
    t += gasTotalMs;
    setStep('SETTLE','s2',t);
    t += sd;
    setStep('💥 SPARK ('+sr+'× retries)','s3',t);
    t += sparkTotalMs;
    setStep('EXHAUST','s4',t);
    t += ex;

    setTimeout(()=>{
      sv.textContent = 'COOLDOWN';
      sv.className = 'step-val';
      btn.classList.remove('boom');
      btn.classList.add('disabled');
    }, t);

    setTimeout(()=>{
      sv.textContent = 'READY';
      btn.classList.remove('disabled');
      resetSeq();
      busy = false;
    }, t + cd);
  }

  function setStep(name, id, delay) {
    setTimeout(()=>{
      const sv = document.getElementById('sv');
      sv.textContent = name;
      sv.className = 'step-val active';
      if(name.includes('SPARK')){sv.className='step-val bang'}
      for(let i=0;i<5;i++){
        const el = document.getElementById('s'+i);
        if('s'+i===id) el.className='seq-step on';
        else if(i < parseInt(id[1])) el.className='seq-step done';
      }
    }, delay);
  }

  function resetSeq(){for(let i=0;i<5;i++)document.getElementById('s'+i).className='seq-step'}

  function test(comp, state) {
    fetch(`/test?c=${comp}&s=${state}`).then(r=>r.text()).then(m=>{toast(m);addLog('OVERRIDE',m)}).catch(()=>toast('Error'));
  }

  function applySettings() {
    const p = ['pf','gf','gp','gg','sd','sk','sr','sg','ex','cd'].map(id=>id+'='+$(`${id}`).value).join('&');
    fetch('/settings?'+p).then(r=>r.text()).then(m=>{toast(m);addLog('LORA CFG',m)}).catch(()=>toast('Error'));
  }

  function lbl(id,lid,u){document.getElementById(lid).textContent=document.getElementById(id).value+u}
  function $(id){return document.getElementById(id)}
  function addLog(type, msg) {
    const log = $('log');
    const now = new Date().toLocaleTimeString();
    log.innerHTML = `<div class="entry"><span class="ts">[${now}]</span> <span class="ev">${type}</span> ${msg}</div>` + log.innerHTML;
  }
  function toast(msg) {
    const t = $('toast');
    t.textContent = msg;
    t.classList.add('show');
    setTimeout(()=>t.classList.remove('show'), 2500);
  }
  function setArm(v){fetch('/api/arm?v='+v).then(r=>r.json()).then(j=>{toast(j.armed?'YOLO armed':'YOLO disarmed');pollDet()})}
  async function pollDet(){
    try{
      const r=await fetch('/status'); const j=await r.json(); const d=j.detection||{};
      const txt=d.camera_ok?`FPS ${d.fps} | birds ${d.confirmed_birds} | fires ${d.total_fires} | ${d.armed?'ARMED':'disarmed'}`:(d.last_error||'camera offline');
      $('detStatus').textContent=txt;
    }catch(e){$('detStatus').textContent='status unavailable'}
    setTimeout(pollDet,2000);
  }
  pollDet();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    print("\n=========================================")
    print(" AXONYX WEB SERVER & LORA BRIDGE ONLINE  ")
    print("=========================================")
    print("Connect to the Axera-Pi hotspot.")
    print("Open your mobile browser and go to: http://0.0.0.0:80")
    print("Detection stream: http://0.0.0.0:80/stream")
    print("-----------------------------------------")
    cfg = load_config()
    if cfg:
        start_bird_detection(cfg)
    else:
        log.warning("Phase 3 disabled until config.yaml exists")
    # Host on port 80 to avoid needing to type :5000 in the browser URL
    app.run(host='0.0.0.0', port=80, debug=False)