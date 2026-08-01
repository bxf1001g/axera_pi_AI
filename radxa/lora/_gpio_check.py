#!/usr/bin/env python3
import paramiko, sys
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("192.168.137.64", username="radxa", password="radxa", timeout=15)
cmds = [
    "gpioinfo 2>/dev/null | grep -E 'PB5|PL7|PD10|PD11|PD12|PD13' || gpioinfo",
    "ls -l /dev/gpiochip*",
    "groups radxa",
]
for cmd in cmds:
    print("===", cmd, "===")
    _, o, e = c.exec_command(cmd, timeout=60)
    sys.stdout.buffer.write(o.read())
    sys.stdout.buffer.write(e.read())
c.close()
