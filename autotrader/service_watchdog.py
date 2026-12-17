"""Local service liveness and bounded systemd watchdog notification."""
import os
import socket
import threading
from pathlib import Path
from time import monotonic

def notify(message):
    address=os.environ.get("NOTIFY_SOCKET")
    if not address:
        return False
    if address.startswith("@"):
        address="\0"+address[1:]
    with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as s:
        s.settimeout(2)
        s.sendto(message.encode(),address)
    return True

class Watchdog:
    def __init__(self,path,*,progress_limit=3600,interval=10,clock=monotonic,sender=notify):
        if not 1<=interval<progress_limit:
            raise ValueError("invalid watchdog limits")
        self.path=Path(path)
        self.limit=progress_limit
        self.interval=interval
        self.clock=clock
        self.sender=sender
        self.guard=threading.Lock()
        self.stop=threading.Event()
        self.last=clock()
        self.state="starting"
        self.thread=None

    def progress(self,state):
        with self.guard:
            self.last=self.clock()
            self.state=state

    def pulse(self):
        from .history_service import heartbeat
        with self.guard:
            age=max(0,self.clock()-self.last)
            state=self.state
        healthy=age<self.limit
        heartbeat(self.path,"alive" if healthy else "progress_timeout",
                  processing_state=state,progress_age_seconds=round(age,3),
                  progress_limit_seconds=self.limit)
        if healthy:
            self.sender("WATCHDOG=1")
        return healthy

    def loop(self):
        while not self.stop.wait(self.interval):
            try:
                if not self.pulse():
                    return
            except Exception:
                # Stop notifying; systemd owns restart decisions.
                return

    def __enter__(self):
        self.sender("READY=1")
        self.pulse()
        self.thread=threading.Thread(target=self.loop,name="history-watchdog",daemon=True)
        self.thread.start()
        return self

    def __exit__(self,*exc):
        self.stop.set()
        if self.thread is not None:
            self.thread.join(timeout=self.interval+3)
        self.sender("STOPPING=1")
