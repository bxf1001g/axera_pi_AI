#!/usr/bin/env python3
import paramiko, sys
sys.path.insert(0, r"d:\Git\AI_bird_repellent\radxa\lora")
from gpio_radxa import gpio_line_from_header_pin
c=paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect('192.168.137.64', username='radxa', password='radxa', timeout=15)
_,o,_=c.exec_command('cd ~/radxa/lora && python3 -c "from gpio_radxa import gpio_line_from_header_pin; print(12, gpio_line_from_header_pin(12)); print(15, gpio_line_from_header_pin(15))"')
sys.stdout.buffer.write(o.read())
_,o,_=c.exec_command('gpioinfo | grep PIN_1')
sys.stdout.buffer.write(o.read())
c.close()
