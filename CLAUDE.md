# Project rule
After every code change add an entry to "Update Logs.txt" (newest first), bump APP_VERSION in dlp/constants.py to match,
then run: python Publisher/release_tool.py manifest
