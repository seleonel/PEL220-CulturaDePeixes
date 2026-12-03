import machine
import onewire
import ds18x20
import time


class TemperatureSensor:

    def __init__(self, pin_number):
        pin = machine.Pin(pin_number)

        one_wire = onewire.OneWire(pin)

        self.sensor = ds18x20.DS18X20(one_wire)
        self.devices = self.sensor.scan()

    def read(self):

        if not self.devices:
            return None

        self.sensor.convert_temp()

        time.sleep_ms(750)

        return round(
            self.sensor.read_temp(self.devices[0]),
            2
        )