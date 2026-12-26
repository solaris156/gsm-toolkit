"""Natywna sesja EDL: Sahara (identyfikacja + loader) -> Firehose. Interfejs zgodny z protocols.edl.EdlTool."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.core.safety import OpContext
from gsm_toolkit.protocols.native.firehose import FirehoseClient
from gsm_toolkit.protocols.native.sahara import SaharaClient

QC_VID, EDL_PID = 0x05C6, 0x9008


def open_edl_transport():
    from gsm_toolkit.protocols.native.transport import UsbBulkTransport
    return UsbBulkTransport(QC_VID, EDL_PID)


class NativeEdl:
    """Leniwe połączenie: identyfikacja w trybie poleceń, potem programmer i Firehose."""

    def __init__(self, loader: str | Path | None = None, memory: str = "", transport=None, log=None):
        self.loader = Path(loader) if loader else None
        self.memory = memory or "ufs"
        self._t = transport
        self.log = log or (lambda s: None)
        self.ident: dict = {}
        self.fh: FirehoseClient | None = None

    @property
    def t(self):
        if self._t is None:
            self._t = open_edl_transport()
        return self._t

    def identify(self) -> dict:
        if not self.ident:
            s = SaharaClient(self.t, self.log)
            hello = s.connect()
            self.ident = {**s.command_mode_info(), "sahara": hello}
            self._sahara = s
        return self.ident

    def check_loader(self) -> dict:
        from gsm_toolkit.protocols.edl import validate_programmer
        if not self.loader:
            raise ValueError("Wskaż plik programmera (firehose)")
        ident = self.identify()
        return validate_programmer(self.loader, ident["hwid"][2:], ident["pk_hash"])

    def firehose(self, ctx: OpContext | None = None) -> FirehoseClient:
        if self.fh is None:
            ident = self.identify()
            if not self.loader:
                raise ValueError("Do operacji Firehose wskaż plik programmera")
            self._sahara.upload_loader(self.loader, progress=ctx.progress if ctx else None)
            self.fh = FirehoseClient(self.t, self.memory, self.log)
            self.fh.configure()
            self.log(f"Firehose gotowy, pamięć {self.fh.memory}, urządzenie {ident.get('serial')}")
        return self.fh

    # interfejs EdlTool
    def info(self, ctx: OpContext | None = None) -> dict:
        res = dict(self.identify())
        if self.loader:
            res["zgodność_loadera"] = self.check_loader()
            res["gpt"] = self.firehose(ctx).read_gpt()
        return res

    def storage_info(self, ctx: OpContext | None = None) -> dict:
        return self.firehose(ctx).storage_info()

    def read_partition(self, name: str, out: Path, ctx: OpContext) -> Path:
        return self.firehose(ctx).read_partition(name, out, ctx)

    def write_partition(self, name: str, image: Path, ctx: OpContext) -> str:
        return self.firehose(ctx).write_partition(name, Path(image), ctx)

    def erase_partition(self, name: str, ctx: OpContext) -> str:
        return self.firehose(ctx).erase_partition(name, ctx)

    def peek(self, address: int, size: int, ctx: OpContext | None = None) -> bytes:
        return self.firehose(ctx).peek(address, size)

    def reset(self) -> str:
        if self.fh:
            self.fh.reset()
        return "reset"

    def close(self) -> None:
        if self._t is not None:
            self._t.close()
