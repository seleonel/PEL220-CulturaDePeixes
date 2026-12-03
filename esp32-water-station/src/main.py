from machine import Pin
import onewire
import ds18x20
import time

SENSOR_PIN = 4
READ_INTERVAL_SECONDS = 5

bus = onewire.OneWire(Pin(SENSOR_PIN))
sensor = ds18x20.DS18X20(bus)
devices = sensor.scan()

print('Aquaculture IoT - Temperature Sensor')

if not devices:
    print('ERROR: DS18B20 not found on GPIO 4')
else:
    print('DS18B20 found:', devices)

while devices:
    sensor.convert_temp()
    time.sleep_ms(750)

    temperature = sensor.read_temp(devices[0])
    print('Temperature: {:.1f} C'.format(temperature))

    time.sleep(READ_INTERVAL_SECONDS)
