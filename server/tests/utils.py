import re
import shutil
from pathlib import Path

from django.core import mail
from django.core.mail import EmailMessage


def create_empty_directory(directory_path: Path) -> None:
    shutil.rmtree(directory_path, ignore_errors=True)
    directory_path.mkdir(exist_ok=True)


def get_otp_from_email_logs(directory_path: Path) -> str:
    files = list(directory_path.glob("*"))

    if not files:
        raise ValueError("File not found")

    html_content = files[0].read_text()

    # Use regular expression to find content between <strong> tags
    strong_contents = re.findall(
        r'<strong style="font-size: 130%">(.*?)</strong>', html_content, re.DOTALL
    )

    return strong_contents[0]


def sent_emails() -> list[EmailMessage]:
    """Every email so far, the queued ones sent first."""
    from server.task.models import Task

    for task in Task.objects.filter(type=Task.TaskType.SEND_EMAIL, completed_at=None):
        task.run_task()
    return mail.outbox
