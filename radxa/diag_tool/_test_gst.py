import subprocess
import time

import paramiko

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(
    "192.168.137.64",
    username="radxa",
    password="radxa",
    timeout=10,
    allow_agent=False,
    look_for_keys=False,
)

test_script = r'''
import subprocess, time, select, sys
argv = ["sudo", "-n", "gst-launch-1.0", "-q",
    "v4l2src", "device=/dev/video4", "en-awisp=1", "en-largemode=0", "!",
    "video/x-raw,format=NV12,width=1920,height=1080,framerate=15/1", "!",
    "identity", "drop-allocation=true", "!",
    "videoscale", "!", "video/x-raw,width=1280,height=720", "!",
    "videoconvert", "!", "video/x-raw,format=BGR,width=1280,height=720", "!",
    "fdsink", "fd=1", "sync=false"]
w, h = 1280, 720
need = w * h * 3
proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
start = time.time()
got = 0
while time.time() - start < 20:
    if proc.poll() is not None:
        print("proc exited", proc.returncode, proc.stderr.read(2000).decode(errors='replace'))
        break
    r, _, _ = select.select([proc.stdout], [], [], 1.0)
    if r:
        chunk = proc.stdout.read(need)
        if chunk and len(chunk) == need:
            got += 1
            print("frame", got, "elapsed", round(time.time()-start, 1))
            if got >= 3:
                break
    else:
        print("wait...", round(time.time()-start, 1))
proc.terminate()
print("done got", got)
'''

sftp = c.open_sftp()
with sftp.open("/tmp/test_gst_read.py", "w") as f:
    f.write(test_script)
sftp.close()

_, o, e = c.exec_command(
    "pkill -f thunder_server; echo radxa | sudo -S pkill -f gst-launch; sleep 2; "
    "python3 /tmp/test_gst_read.py 2>&1",
    timeout=40,
)
print(o.read().decode(errors="replace").encode("ascii", "replace").decode())
print(e.read().decode(errors="replace"))
c.close()
