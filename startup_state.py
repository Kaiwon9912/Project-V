"""Small startup event contract shared by the engine, launcher and desktop UI."""

class StartupCancelled(Exception):
    """The user closed/canceled startup between expensive operations."""


class StartupProgress:
    def __init__(self, notify, shutdown):
        self.notify = notify
        self.shutdown = shutdown
        self.stage = 'preparing'
        self.label = 'Chuẩn bị ứng dụng'
        self.progress = 0
        self.ready = False

    def checkpoint(self):
        if self.shutdown.is_set():
            raise StartupCancelled()

    def step(self, stage, label, progress, detail=''):
        self.checkpoint()
        self.stage, self.label = stage, label
        self.progress = max(self.progress, min(100, max(0, int(progress))))
        self.notify('startup', dict(stage=stage, label=label, detail=detail, progress=self.progress))
        self.notify('status', label)

    def complete(self, **details):
        self.checkpoint()
        self.ready = True
        self.progress = 100
        self.notify('startup', dict(stage='ready', label='Sẵn sàng trò chuyện', detail='Model và đầu ra âm thanh đã sẵn sàng.', progress=100))
        self.notify('ready', details)

    def failed(self, error):
        self.notify('startup_failed', dict(stage=self.stage, label=self.label, error=str(error), retryable=True))

    def cancelled(self):
        self.notify('startup_cancelled', dict(stage=self.stage, label='Đã hủy khởi động'))
