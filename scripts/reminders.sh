#!/bin/bash

# Every 15 minutes: queue whatever reminders are due.
python manage.py send_reminders --send
