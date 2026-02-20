#!/bin/bash
# Get the directory where the script is located
DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$DIR"

# Launch the app using the virtual environment
source .venv/bin/activate
python3 ui_pyside.py
