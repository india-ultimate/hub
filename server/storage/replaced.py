"""Delete a file from storage once the row that held it points elsewhere."""

import logging
from typing import Any

import cloudinary.exceptions
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models.signals import post_save, pre_save

logger = logging.getLogger(__name__)

# Vaccination certificates are archived, not replaced, so they stay out.
FIELDS = {
    "server.Team": ("image",),
    "server.Tournament": ("logo_light", "logo_dark"),
    "server.Accreditation": ("certificate",),
}
_OLD = "_replaced_files"


def delete_on_commit(old: str, new: str) -> None:
    if not old or old == new:
        return

    def delete() -> None:
        try:
            default_storage.delete(old)
        except (OSError, cloudinary.exceptions.Error):
            logger.exception("Couldn't delete the replaced file %s", old)

    transaction.on_commit(delete)


def _remember(
    sender: Any,
    instance: Any,
    raw: bool = False,
    update_fields: frozenset[str] | None = None,
    **kwargs: Any,
) -> None:
    old = {}
    for name in FIELDS[sender._meta.label]:
        if update_fields is not None and name not in update_fields:
            continue
        # A fresh upload is uncommitted and a cleared field has no name;
        # skip the query otherwise.
        file = getattr(instance, name)
        if instance.pk and not raw and (not file._committed or not file.name):
            old[name] = (
                sender._default_manager.filter(pk=instance.pk).values_list(name, flat=True).first()
            )
    setattr(instance, _OLD, old)


def _delete(sender: Any, instance: Any, **kwargs: Any) -> None:
    for name, old in getattr(instance, _OLD, {}).items():
        delete_on_commit(old or "", getattr(instance, name).name)
    setattr(instance, _OLD, {})


def connect() -> None:
    for label in FIELDS:
        pre_save.connect(_remember, sender=label, dispatch_uid=f"replaced-pre-{label}")
        post_save.connect(_delete, sender=label, dispatch_uid=f"replaced-post-{label}")
