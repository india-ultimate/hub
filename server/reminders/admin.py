from django.contrib import admin

from server.reminders.models import PausedTournament, ReminderOptOut, ReminderSent


@admin.register(ReminderSent)
class ReminderSentAdmin(admin.ModelAdmin[ReminderSent]):
    list_display = ["user", "kind", "key", "step", "sent_at"]
    list_filter = ["kind", "step"]
    search_fields = ["user__email", "key"]
    raw_id_fields = ["user"]


@admin.register(ReminderOptOut)
class ReminderOptOutAdmin(admin.ModelAdmin[ReminderOptOut]):
    list_display = ["user", "group"]
    list_filter = ["group"]
    raw_id_fields = ["user"]


@admin.register(PausedTournament)
class PausedTournamentAdmin(admin.ModelAdmin[PausedTournament]):
    list_display = ["tournament", "paused_by", "paused_at"]
    raw_id_fields = ["tournament", "paused_by"]
