#!/bin/bash

# Every 15 minutes: queue whatever reminders are due.
flock -n /tmp/reminders.lock python manage.py send_reminders --send
