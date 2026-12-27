"""Read-only IP Helper counters and optional synchronous IPv4 echo."""
import ctypes as c
import ipaddress
from contextlib import contextmanager

u32, u64, ptr = c.c_uint32, c.c_uint64, c.c_void_p
dll = c.WinDLL("iphlpapi.dll", use_last_error=True)


def bind(name, result, *args):
    f = getattr(dll, name)
    f.restype, f.argtypes = result, args
    return f


# netioapi.h MIB_IF_ROW2. Keep unused fields for ABI alignment.
class Row(c.Structure):
    _fields_ = [
        ("luid", u64), ("index", u32), ("guid", c.c_byte * 16),
        ("alias", c.c_wchar * 257), ("description", c.c_wchar * 257),
        ("addr_len", u32), ("addresses", c.c_byte * 64),
        ("mtu", u32), ("kind", u32), ("media", u32 * 5),
        ("flags", c.c_ubyte), ("status", u32), ("admin", u32),
        ("connected", u32), ("network", c.c_byte * 16), ("connection", u32),
        ("speeds", u64 * 2), ("rx", u64), ("in_stats", u64 * 8),
        ("tx", u64), ("out_stats", u64 * 8),
    ]


class Table(c.Structure):
    _fields_ = [("count", u32), ("first", Row)]


get_table = bind("GetIfTable2", u32, c.POINTER(c.POINTER(Table)))
free = bind("FreeMibTable", None, ptr)
get_row = bind("GetIfEntry2", u32, c.POINTER(Row))


def check(code):
    if code:
        raise c.WinError(code)


def interfaces():
    table = c.POINTER(Table)()
    check(get_table(c.byref(table)))
    try:
        rows = (Row * table.contents.count).from_address(
            c.addressof(table.contents) + Table.first.offset)
        return {r.index: (r.luid, bool(r.flags & 1), r.kind)
                for r in rows if r.status == 1 and not r.flags & 2}
    finally:
        free(table)


def counter_reader(index, luid):
    # Keep identity in memory only. Do not mix samples across networks.
    identity = None

    def read():
        nonlocal identity
        row = Row(luid=luid)
        check(get_row(c.byref(row)))
        if row.status != 1 or row.connected == 2:
            raise OSError("Interface disconnected. Restart capture.")
        current = (bytes(row.guid), bytes(row.network))
        if row.index != index or row.luid != luid or identity not in (None, current):
            raise OSError("Interface or network changed. Restart capture.")
        identity = current
        return row.rx, row.tx

    return read


create = bind("IcmpCreateFile", ptr)
close = bind("IcmpCloseHandle", c.c_int, ptr)
send = bind("IcmpSendEcho", u32, ptr, u32, ptr, c.c_ushort, ptr, ptr, u32, u32)


@contextmanager
def echo(target):
    ip = ipaddress.IPv4Address(target)
    allowed = ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if not any(ip in ipaddress.ip_network(net) for net in allowed) or ip.packed[-1] in (0, 255):
        raise ValueError("Use an authorized loopback or private IPv4 host ending in 1–254")
    address = int.from_bytes(ip.packed, "little")
    handle = create()
    if handle == ptr(-1).value:
        raise c.WinError()
    reply = (u32 * 256)()

    def ping():
        # ICMP_ECHO_REPLY starts with Address, Status, RoundTripTime.
        if not send(handle, address, b"LL", 2, None, reply, c.sizeof(reply), 400):
            error = c.get_last_error()
            if error == 11010:
                return None
            raise c.WinError(error)
        if reply[1] == 11010:
            return None
        check(reply[1])
        return reply[2]

    try:
        yield ping
    finally:
        close(handle)
