"""Observed process RSS, sampled rather than advertised as an exact OS peak."""
import threading
import psutil


class PeakRSS:
    def __enter__(self):
        self.process=psutil.Process()
        self.peak=self.process.memory_info().rss
        self.stop=threading.Event()
        def sample():
            while not self.stop.wait(.05):
                self.peak=max(self.peak,self.process.memory_info().rss)
        self.thread=threading.Thread(target=sample,daemon=True)
        self.thread.start()
        return self

    def __exit__(self,*args):
        self.peak=max(self.peak,self.process.memory_info().rss)
        self.stop.set()
        self.thread.join()
