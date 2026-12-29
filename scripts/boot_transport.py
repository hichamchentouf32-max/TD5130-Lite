"""Categorize explicit messages before the first Linux banner in a saved log."""
import re

PATTERNS = {
    "tftp_server": r"TFTP server (?:started|running|ready|listening)(?: on .{1,80})?",
    "tftp_client": r"TFTP from server .{1,120}",
    "tftp_error": r"TFTP (?:timeout|failed|error)(?:[: ].{0,120})?",
    "ram_boot_option": r"(?:[0-9]+[.) :] +)?(?:boot from RAM|load to RAM via TFTP)",
    "flash_operation": r"(?:erasing flash|writing (?:image )?to flash|programming flash)(?:[ .:].{0,100})?",
}
RULES = {k: re.compile(v, re.I | re.ASCII) for k, v in PATTERNS.items()}


def hints(text, kernel):
    hits = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if kernel.fullmatch(line):
            break
        if len(line) > 160:
            continue
        for key, rule in RULES.items():
            if rule.fullmatch(line):
                hits.setdefault(key, number)
    return {"first_matching_lines": hits, "ethernet_recovery_verified": False,
            "ram_boot_verified": False, "transfer_allowed": False}
