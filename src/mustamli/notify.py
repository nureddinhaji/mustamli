import logging
import re
import shutil
import subprocess

from .gvariant import literal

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
APP_NAME = 'مُستملي'


def notify_send_can_replace():
    # -r arrived in libnotify 0.7.10; Ubuntu 22.04 and Mint 21 ship 0.7.9, where every notification would fail.
    try:
        result = subprocess.run(['notify-send', '--help'], check=False, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return '--replace-id' in result.stdout


def detect_backend():
    if notify_send_can_replace():
        return 'notify-send'
    if shutil.which('gdbus'):
        return 'gdbus'
    return None


class Notifier:
    def __init__(self):
        self.notification_id = '0'
        self.backend = detect_backend()
        if self.backend is None:
            logger.warning('no notifications: neither notify-send 0.7.10 or newer nor gdbus was found')

    def command(self, title, body, timeout_ms):
        # subprocess refuses an argument holding NUL, and an error message or stderr can carry one.
        title, body = title.replace('\0', ''), body.replace('\0', '')
        if not body:
            # Cinnamon hangs notify-send when a notification with a body is replaced by one without.
            raise ValueError('notification body must not be empty')
        if self.backend == 'gdbus':
            # Every argument is typed: gdbus guesses types only if the server can be introspected, silently.
            return [
                'gdbus',
                'call',
                '--session',
                '--dest',
                'org.freedesktop.Notifications',
                '--object-path',
                '/org/freedesktop/Notifications',
                '--method',
                'org.freedesktop.Notifications.Notify',
                literal(APP_NAME),
                f'uint32 {self.notification_id}',
                "''",
                literal(title),
                literal(body),
                '@as []',
                '@a{sv} {}',
                f'int32 {timeout_ms}',
            ]
        return [
            'notify-send',
            '-p',
            '-r',
            self.notification_id,
            '-a',
            APP_NAME,
            '-t',
            str(timeout_ms),
            '--',
            title,
            body,
        ]

    def show(self, title, body, timeout_ms=0):
        if self.backend is None:
            return
        command = self.command(title, body, timeout_ms)
        try:
            result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=2)
        except subprocess.TimeoutExpired:
            return
        except OSError:
            logger.exception('could not show a notification')
            return
        if self.backend == 'gdbus':
            # The server may hand back a new id when the old notification is gone, so it is read every time.
            found = re.search(r'uint32 (\d+)', result.stdout)
            self.notification_id = found[1] if found else self.notification_id
        else:
            self.notification_id = result.stdout.strip() or self.notification_id

    def error(self, error):
        self.show(ERROR_TITLE, str(error) or type(error).__name__, 5000)
