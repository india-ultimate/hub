#!/bin/bash

# Store new channel videos and link them to their matches.
flock -n -E 75 /tmp/videos.lock python manage.py sync_videos "$@"
status=$?
if [ "$status" -eq 75 ]; then
    echo "$(date -u '+%F %T') videos: skipped, the previous run is still going"
fi
exit "$status"
