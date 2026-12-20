"""Skills — named capabilities an agent exposes. Each skill is a thin wrapper
around one or more tools.

Keeping skills in their own layer means:
 - The prompt tells the LLM 'you have skills X, Y, Z' (vocabulary for the agent)
 - The Python code gives those skills real implementations (behavior)
 - Swapping a skill (e.g. upgrading duplicate_detect) is a one-file change
"""
