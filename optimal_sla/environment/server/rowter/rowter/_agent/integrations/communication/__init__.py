"""Tools the rowter uses to communicate with the user.

This package holds tools whose purpose is to surface a message to the
caller (UI, CLI, eval harness) rather than retrieve data. The harness
short-circuits these on tool-call dispatch — they have no executable
.call() path.
"""
