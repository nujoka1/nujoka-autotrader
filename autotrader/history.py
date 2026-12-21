"""Bounded EURUSD legacy hourly feed decoder and offline comparison input."""
import csv
import hashlib
import io
import lzma
import struct
import time
from urllib.error import HTTPError
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path
from urllib.request import urlopen
from .paper import Quote
from .development_boundary import START, END, development_month, guard_utc_interval, guard_month_file, guard_legacy_unnamed, path_month

RECORD = struct.Struct(">IIIff")
MAX_COMPRESSED = 8 * 1024 * 1024
MAX_RAW = 32 * 1024 * 1024

def decode_hour(blob, hour):
    if hour.tzinfo is None or hour.utcoffset() != timedelta(0) or any((hour.minute,hour.second,hour.microsecond)):
        raise ValueError("UTC hour required")
    if not blob or len(blob) > MAX_COMPRESSED:
        raise ValueError("invalid compressed size")
    decoder = lzma.LZMADecompressor(memlimit=64 * 1024 * 1024)
    raw = decoder.decompress(blob,max_length=MAX_RAW+1)
    if len(raw)>MAX_RAW or not decoder.eof or decoder.unused_data or not raw or len(raw)%RECORD.size:
        raise ValueError("invalid decoded size or stream")
    last = -1
    for ms, ask, bid, av, bv in RECORD.iter_unpack(raw):
        if not last <= ms < 3600000:
            raise ValueError("invalid tick offset/order")
        last = ms
        yield Quote(hour+timedelta(milliseconds=ms),D(bid)/100000,D(ask)/100000)

def minute_samples(ticks):
    """Last observed quote in each UTC minute; no synthetic forward fill."""
    last = None
    bucket = None
    selected = None
    for tick in ticks:
        if last is not None and tick.time < last:
            raise ValueError("out of order ticks")
        last = tick.time
        minute = tick.time.replace(second=0,microsecond=0)
        if bucket is not None and minute != bucket:
            if minute-bucket != timedelta(minutes=1):
                raise ValueError("missing minute; use a contiguous session")
            yield selected
        bucket, selected = minute, tick
    if selected is not None:
        yield selected

def fetch_hour(hour):
    if hour.tzinfo is None or hour.utcoffset() != timedelta(0) or any((hour.minute,hour.second,hour.microsecond)):
        raise ValueError("UTC hour required")
    url = ("https://datafeed.dukascopy.com/datafeed/EURUSD/"
           f"{hour.year:04d}/{hour.month-1:02d}/{hour.day:02d}/{hour.hour:02d}h_ticks.bi5")
    blob = download(url)
    if not blob or len(blob)>MAX_COMPRESSED:
        raise ValueError("invalid response size")
    return url, blob

def acquire(start, hours):
    if type(hours) is not int or not 1 <= hours <= 24:
        raise ValueError("hours must be 1 through 24")
    if type(start) is not datetime or any((start.minute,start.second,start.microsecond)):
        raise ValueError("UTC hour required")
    guard_utc_interval(start, start+timedelta(hours=hours))
    provenance=[]
    def ticks():
        for i in range(hours):
            hour=start+timedelta(hours=i)
            url,blob=fetch_hour(hour)
            provenance.append({"url":url,"sha256":hashlib.sha256(blob).hexdigest(),"bytes":len(blob)})
            yield from decode_hour(blob,hour)
    samples=tuple(minute_samples(ticks()))
    if len(samples)!=hours*60 or samples[0].time.replace(second=0,microsecond=0)!=start:
        raise ValueError("incomplete requested minute coverage")
    return samples,provenance

def csv_bytes(quotes):
    stream=io.StringIO(newline="")
    writer=csv.writer(stream,lineterminator="\n")
    writer.writerow(["timestamp","bid","ask"])
    for q in quotes:
        writer.writerow([q.time.isoformat(),str(q.bid),str(q.ask)])
    return stream.getvalue().encode("utf-8")


def download(url, opener=urlopen, sleeper=time.sleep):
    """At most three attempts; honor numeric Retry-After up to 30 seconds.
    Longer or unrecognized provider delays abort rather than bypass limits.
    """
    for attempt in range(3):
        try:
            with opener(url, timeout=20) as response:
                return response.read(MAX_COMPRESSED+1)
        except HTTPError as exc:
            if exc.code not in (429, 503) or attempt == 2:
                raise
            header = exc.headers.get("Retry-After") if exc.headers else None
            if header is not None:
                if not header.isascii() or not header.isdigit() or len(header)>3:
                    raise
                delay = int(header)
                if delay > 30:
                    raise
            else:
                delay = 5 * (2 ** attempt)
            sleeper(max(1, delay))
    raise AssertionError("unreachable")


def import_csv(path, *, first=None):
    """Bounded development CSV. Unnamed legacy fixtures cannot prove provenance before reading."""
    path = Path(path)
    if first is None:
        first = path_month(path.parent.absolute())
    if first is None:
        guard_legacy_unnamed(path.parent, (path.name,))
        lo, hi = START, END
    else:
        first, last = development_month(first)
        guard_month_file(path, first)
        lo, hi = first, last+timedelta(days=1)
    with open(path, "rb") as stream:
        payload = stream.read(MAX_RAW + 1)
    if len(payload) > MAX_RAW:
        raise ValueError("CSV too large")
    reader = csv.reader(io.StringIO(payload.decode("utf-8"), newline=""))
    if next(reader, None) != ["timestamp", "bid", "ask"]:
        raise ValueError("expected timestamp,bid,ask")
    def ticks():
        for row in reader:
            if len(row) != 3:
                raise ValueError("invalid CSV row")
            stamp = datetime.fromisoformat(row[0])
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("explicit timezone required")
            stamp = stamp.astimezone(timezone.utc)
            if not lo <= stamp.date() < hi:
                raise ValueError("CSV row outside admitted development interval")
            yield Quote(stamp, D(row[1]), D(row[2]))
    samples = tuple(minute_samples(ticks()))
    if not samples:
        raise ValueError("empty CSV")
    return samples, hashlib.sha256(payload).hexdigest()
