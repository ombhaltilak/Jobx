---
description: Open the local analytics dashboard in the browser
agent: jobmail
---
Start the dashboard in the background with bash (I will approve it):
`nohup python3 scripts/dashboard.py > applications/dashboard.log 2>&1 &`
If port 8765 is already in use, it is already running: just tell me to open http://127.0.0.1:8765
Then tell me the address in one line.
