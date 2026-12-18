#!/bin/bash
# Go to this script's folder, wherever it's run from
cd "$(dirname "$0")"

# Create the virtual environment the first time
if [ ! -d "venv" ]; then
    echo "Setting up virtual environment..."
    python3 -m venv venv
fi

source venv/bin/activate

# Install/update packages if requirements.txt exists
if [ -f "requirements.txt" ]; then
    pip install -q -r requirements.txt
fi

python main.py