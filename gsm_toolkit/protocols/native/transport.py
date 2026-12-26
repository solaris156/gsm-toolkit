"""Warstwa transportu: USB bulk (pyusb) i port szeregowy (pyserial) z jednym interfejsem."""
from __future__ import annotations

import time


class TransportError(IOError):
    pass


class Transport:
    """Interfejs: write(data), read(size, timeout) -> bytes (może zwrócić mniej), close()."""

    def write(self, data: bytes) -> None:  # pragma: no cover - interfejs
        raise NotImplementedError

    def read(self, size: int = 65536, timeout: float = 2.0) -> bytes:  # pragma: no cover
        raise NotImplementedError

    def close(self) -> None:
        pass

    def read_exact(self, size: int, timeout: float = 5.0) -> bytes:
        buf = bytearray()
        end = time.monotonic() + timeout
        while len(buf) < size:
            left = end - time.monotonic()
            if left <= 0:
                raise TransportError(f"Przekroczony czas: odebrano {len(buf)}/{size} B")
            chunk = self.read(size - len(buf), min(left, 1.0))
            buf += chunk
        return bytes(buf)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class UsbBulkTransport(Transport):
    """USB bulk przez pyusb: pierwszy interfejs z parą endpointów bulk IN/OUT."""

    def __init__(self, vid: int, pid: int | None = None, interface: int | None = None):
        try:
            import usb.core
            import usb.util
        except ImportError as e:  # pragma: no cover
            raise TransportError("Brak pyusb (pip install pyusb) oraz libusb-1.0") from e
        self._usb = usb
        kw = {"idVendor": vid} | ({"idProduct": pid} if pid is not None else {})
        try:
            dev = usb.core.find(**kw)
        except usb.core.NoBackendError as e:  # pragma: no cover
            raise TransportError("Brak biblioteki libusb-1.0 (apt install libusb-1.0-0)") from e
        if dev is None:
            raise TransportError(f"Nie znaleziono urządzenia USB {vid:04x}:{pid or 0:04x} (kabel, udev, tryb).")
        self.dev = dev
        try:
            dev.set_configuration()
        except usb.core.USBError:
            pass
        cfg = dev.get_active_configuration()
        self.ep_in = self.ep_out = None
        for intf in cfg:
            if interface is not None and intf.bInterfaceNumber != interface:
                continue
            ein = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(
                e.bEndpointAddress) == usb.util.ENDPOINT_IN and usb.util.endpoint_type(e.bmAttributes) == 2)
            eout = usb.util.find_descriptor(intf, custom_match=lambda e: usb.util.endpoint_direction(
                e.bEndpointAddress) == usb.util.ENDPOINT_OUT and usb.util.endpoint_type(e.bmAttributes) == 2)
            if ein is not None and eout is not None:
                try:
                    if dev.is_kernel_driver_active(intf.bInterfaceNumber):
                        dev.detach_kernel_driver(intf.bInterfaceNumber)
                except (NotImplementedError, usb.core.USBError):
                    pass
                usb.util.claim_interface(dev, intf.bInterfaceNumber)
                self.intf = intf.bInterfaceNumber
                self.ep_in, self.ep_out = ein, eout
                break
        if self.ep_in is None:
            raise TransportError("Brak endpointów bulk w urządzeniu")
        self.max_packet = self.ep_out.wMaxPacketSize

    def write(self, data: bytes) -> None:
        try:
            self.ep_out.write(data, timeout=10000)
            if data and len(data) % self.max_packet == 0:
                self.ep_out.write(b"", timeout=2000)     # ZLP
        except self._usb.core.USBError as e:
            raise TransportError(f"Błąd zapisu USB: {e}") from e

    def read(self, size: int = 65536, timeout: float = 2.0) -> bytes:
        try:
            return bytes(self.ep_in.read(max(size, self.ep_in.wMaxPacketSize), timeout=int(timeout * 1000)))
        except self._usb.core.USBTimeoutError:
            return b""
        except self._usb.core.USBError as e:
            if "timed out" in str(e).lower():
                return b""
            raise TransportError(f"Błąd odczytu USB: {e}") from e

    def close(self) -> None:
        try:
            self._usb.util.release_interface(self.dev, self.intf)
            self._usb.util.dispose_resources(self.dev)
        except Exception:  # noqa: BLE001
            pass


class SerialTransport(Transport):
    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 1.0):
        try:
            import serial
        except ImportError as e:  # pragma: no cover
            raise TransportError("Brak pyserial (pip install pyserial)") from e
        self.ser = serial.Serial(port, baudrate=baudrate, timeout=timeout, write_timeout=10)

    def write(self, data: bytes) -> None:
        self.ser.write(data)
        self.ser.flush()

    def read(self, size: int = 65536, timeout: float = 2.0) -> bytes:
        self.ser.timeout = timeout
        first = self.ser.read(1)
        if not first:
            return b""
        n = min(self.ser.in_waiting, size - 1)
        return first + (self.ser.read(n) if n > 0 else b"")

    def close(self) -> None:
        self.ser.close()


class LoopbackDevice(Transport):
    """Baza symulatorów: on_host_write(data) generuje odpowiedzi do kolejki odczytu."""

    def __init__(self):
        self._out = bytearray()
        self.closed = False

    def respond(self, data: bytes) -> None:
        self._out += data

    def on_host_write(self, data: bytes) -> None:  # pragma: no cover - nadpisywane
        raise NotImplementedError

    def write(self, data: bytes) -> None:
        self.on_host_write(bytes(data))

    def read(self, size: int = 65536, timeout: float = 2.0) -> bytes:
        chunk = bytes(self._out[:size])
        del self._out[:size]
        return chunk

    def close(self) -> None:
        self.closed = True
