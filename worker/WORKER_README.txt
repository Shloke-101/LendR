LendR worker
============

This small program connects your computer to a LendR network so it can share idle
CPU and memory and earn credits. It runs only LendR's built-in, verifiable maths
workloads. It never runs code or commands sent by other people.

Requirements: Python 3.11 or newer (https://www.python.org/downloads/).

1. In the LendR dashboard, open My Machines -> Add machine and copy the connect key.

2. In this folder, install the dependencies once:
     Windows:        py -m pip install -r requirements.txt
     macOS / Linux:  python3 -m pip install -r requirements.txt

3. Start the worker (replace KEY and the address with your own):
     Windows:        py main.py --key KEY --api-url https://your-lendr-site
     macOS / Linux:  python3 main.py --key KEY --api-url https://your-lendr-site

4. Back in the dashboard, the machine shows Online. Turn on Sharing to start earning.

Stop the worker at any time with Ctrl+C. The machine then shows Offline.
Optional limits: --max-cpu 70 --max-ram 80 (percent). Otherwise the limits from
the dashboard Settings page are used.
