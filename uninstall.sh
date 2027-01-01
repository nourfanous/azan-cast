#!/bin/bash
# Stops and removes the background service. The ~/azan folder stays until you delete it.
sudo systemctl disable --now azan.service azan-keep-awake.service 2>/dev/null
sudo rm -f /etc/systemd/system/azan.service /etc/systemd/system/azan-keep-awake.service
sudo systemctl daemon-reload
echo "Azan service removed. To delete everything else: rm -r ~/azan"
