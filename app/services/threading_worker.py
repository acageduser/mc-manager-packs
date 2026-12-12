"""Qt worker with cooperative cancellation and deterministic thread cleanup."""
from threading import Event
from PySide6.QtCore import QObject, Signal, Slot, QThread

class Worker(QObject):
    progressed=Signal(float); message=Signal(str); finished=Signal(object); failed=Signal(str)
    started=Signal(); completed=Signal()
    def __init__(self,fn,*args,**kwargs):
        super().__init__(); self.fn=fn; self.args=args; self.kwargs=kwargs; self.stop=Event()
    def cancel(self):
        self.stop.set(); self.message.emit('Cancellation requested; finishing or rolling back safely.')
    @Slot()
    def run(self):
        self.started.emit()
        try:
            result=self.fn(*self.args,**self.kwargs,progress=lambda p:self.progressed.emit(max(0.,min(1.,float(p)))),log=lambda m:self.message.emit(str(m)),cancelled=self.stop.is_set)
            self.finished.emit(result)
        except Exception as exc: self.failed.emit(str(exc))
        finally: self.completed.emit()

def run_in_thread(fn,*args,**kwargs):
    thread=QThread(); worker=Worker(fn,*args,**kwargs); worker.moveToThread(thread)
    thread.started.connect(worker.run); worker.completed.connect(thread.quit)
    thread.finished.connect(worker.deleteLater)
    return thread,worker
