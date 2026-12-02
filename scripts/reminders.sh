#!/bin/bash

# Every 15 minutes: queue whatever reminders are due.
flock -n -E 75 /tmp/reminders.lock python manage.py send_reminders --send
status=$?
if [ "$status" -eq 75 ]; then
    echo "$(date -u '+%F %T') reminders: skipped, the previous run is still going"
fi
exit "$status"
