import logging
import subprocess

logger = logging.getLogger(__name__)

RECORDING = ('🎙️ يسجّل…', 'اضغط الاختصار مرة أخرى للإيقاف', 0)
TRANSCRIBING = ('⏳ يفرّغ…', 'لحظة…', 0)
AUTO_STOPPED = ('⏱️ بلغ التسجيل أقصى مدة', 'يفرّغ ما سُجّل…', 0)
NOTHING_HEARD = ('لم يُلتقط كلام', 'جرّب مرة أخرى', 3000)
CANCELLED = ('أُلغي التسجيل', 'لم يُلصق شيء', 3000)
MISSING_MODEL = ('النموذج غير موجود', 'شغّل: mustamli setup', 5000)
DONE_TITLE = '✓ تم'
COPIED_TITLE = '✓ نُسخ، الصقه بـ Ctrl+V'
ERROR_TITLE = 'خطأ في الإملاء'
NOT_STARTED_TITLE = 'تعذّر تشغيل مُستملي'


class Notifier:
    def __init__(self):
        self.notification_id = '0'

    def command(self, title, body, timeout_ms):
        if not body:
            # Cinnamon hangs notify-send when a notification with a body is replaced by one without.
            raise ValueError('notification body must not be empty')
        return [
            'notify-send',
            '-p',
            '-r',
            self.notification_id,
            '-a',
            'مُستملي',
            '-t',
            str(timeout_ms),
            '--',
            title,
            body,
        ]

    def show(self, title, body, timeout_ms=0):
        command = self.command(title, body, timeout_ms)
        try:
            result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=2)
        except subprocess.TimeoutExpired:
            return
        except OSError:
            logger.exception('could not show a notification')
            return
        self.notification_id = result.stdout.strip() or self.notification_id

    def error(self, error):
        self.show(ERROR_TITLE, str(error) or type(error).__name__, 5000)
