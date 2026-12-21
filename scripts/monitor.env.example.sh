#!/bin/bash
# Copy to a private file outside the repository, fill in local values, and source it
# before starting the monitor. Do not commit the filled-in copy.

# Failure alert recipient (required to send failure emails).
export TIBO_MONITOR_FAILURE_EMAIL="alerts@example.invalid"
# Local notifier script for Feishu announcements (unset keeps notifications queued).
export TIBO_MONITOR_FEISHU_NOTIFY="/path/to/notify-feishu.sh"
# Proxy candidates in priority order.
export TIBO_PROXY_CANDIDATES="http://127.0.0.1:7897,http://127.0.0.1:7892"
# Optional: pin the analysis model for the monitor process only.
# export TIBO_ANALYSIS_MODEL="gpt-6.1-sol"
# export TIBO_ANALYSIS_REASONING="high"
