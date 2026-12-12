"""Conservative Linux clock evidence, without an NTP query or service-manager bus."""

import ctypes
from datetime import datetime, timedelta
import time

from scripts.prospective.contracts import UTC
from scripts.prospective.dispatcher import CLOCK_LIMIT, ClockReading

STA_UNSYNC = 0x0040
STA_CLOCKERR = 0x1000
TIME_ERROR = 5


class Timex(ctypes.Structure):
    _fields_ = [
        ("modes", ctypes.c_uint),
        *[(name, ctypes.c_long) for name in ("offset", "freq", "maxerror", "esterror")],
        ("status", ctypes.c_int),
        *[(name, ctypes.c_long) for name in (
            "constant", "precision", "tolerance", "tv_sec", "tv_usec", "tick",
            "ppsfreq", "jitter",
        )],
        ("shift", ctypes.c_int),
        *[(name, ctypes.c_long) for name in ("stabil", "jitcnt", "calcnt", "errcnt", "stbcnt")],
        ("tai", ctypes.c_int),
        ("padding", ctypes.c_int * 11),
    ]


def clock_uncertainty(result, status, maxerror_us, esterror_us):
    if (result < 0 or result >= TIME_ERROR or status & (STA_UNSYNC | STA_CLOCKERR)
            or maxerror_us < 0 or esterror_us < 0):
        return None
    uncertainty = timedelta(microseconds=max(maxerror_us, esterror_us))
    return uncertainty if uncertainty <= CLOCK_LIMIT else None


def host_clock():
    if ctypes.sizeof(ctypes.c_long) != 8:
        return ClockReading(datetime.now(UTC), time.monotonic(), None)
    tx = Timex()
    result = ctypes.CDLL(None, use_errno=True).adjtimex(ctypes.byref(tx))
    return ClockReading(datetime.now(UTC), time.monotonic(),
                        clock_uncertainty(result, tx.status, tx.maxerror, tx.esterror))
