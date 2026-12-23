#!/usr/bin/env python3
"""
RichyOS Task Manager - System stats, running processes, end task.
QML/Qt-based, controller-friendly.
"""
import os
import sys
import psutil

try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
    from PySide6.QtCore import QObject, QTimer, Signal, Slot, Property, QUrl
except ImportError:
    print("PySide6/psutil not available. Install with: pip install PySide6 psutil")
    sys.exit(1)

class ProcessModel(QObject):
    def __init__(self):
        super().__init__()
        self._processes = []

    @Property('QVariantList', notify=Signal())
    def processes(self):
        return self._processes

    @Slot()
    def refresh(self):
        self._processes = []
        for proc in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'status', 'username']):
            try:
                info = proc.info
                if info['cpu_percent'] is not None and info['cpu_percent'] > 0.1:
                    self._processes.append({
                        'pid': info['pid'],
                        'name': info['name'] or 'Unknown',
                        'cpu': round(info['cpu_percent'], 1),
                        'mem': round(info['memory_percent'], 1),
                        'status': info['status'] or '?',
                        'user': info['username'] or '?',
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        # Sort by CPU descending
        self._processes.sort(key=lambda x: x['cpu'], reverse=True)
        self.processesChanged.emit()

    processesChanged = Signal()

class SystemStats(QObject):
    def __init__(self):
        super().__init__()
        self._cpu = 0.0
        self._mem = 0.0
        self._disk = 0.0
        self._net_up = 0
        self._net_down = 0

    @Property(float, notify=Signal())
    def cpu(self): return self._cpu
    @Property(float, notify=Signal())
    def mem(self): return self._mem
    @Property(float, notify=Signal())
    def disk(self): return self._disk
    @Property(int, notify=Signal())
    def netUp(self): return self._net_up
    @Property(int, notify=Signal())
    def netDown(self): return self._net_down

    @Slot()
    def update(self):
        self._cpu = psutil.cpu_percent(interval=0.1)
        mem = psutil.virtual_memory()
        self._mem = mem.percent
        disk = psutil.disk_usage('/')
        self._disk = disk.percent
        net = psutil.net_io_counters()
        self._net_up = net.bytes_sent
        self._net_down = net.bytes_recv
        self.statsChanged.emit()

    statsChanged = Signal()

class TaskManager(QObject):
    def __init__(self):
        super().__init__()
        self.process_model = ProcessModel()
        self.stats = SystemStats()

    @Slot(int)
    def killProcess(self, pid):
        try:
            p = psutil.Process(pid)
            p.terminate()
            p.wait(timeout=3)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.TimeoutExpired):
            try:
                p.kill()
            except Exception:
                pass
        self.process_model.refresh()

    @Slot()
    def refreshAll(self):
        self.process_model.refresh()
        self.stats.update()

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("RichyOS Task Manager")
    app.setOrganizationName("RichyOS")

    engine = QQmlApplicationEngine()

    # Register models
    taskman = TaskManager()
    engine.rootContext().setContextProperty("taskManager", taskman)
    engine.rootContext().setContextProperty("processModel", taskman.process_model)
    engine.rootContext().setContextProperty("systemStats", taskman.stats)

    # Load QML
    qml_path = os.path.join(os.path.dirname(__file__), "qml", "TaskManager.qml")
    engine.load(QUrl.fromLocalFile(qml_path))

    if not engine.rootObjects():
        sys.exit(-1)

    # Initial refresh
    taskman.refreshAll()

    # Auto-refresh timer
    timer = QTimer()
    timer.timeout.connect(taskman.refreshAll)
    timer.start(2000)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()