"""Analyze Nginx access logs and write visitor statistics to stats.txt."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

# Typical Nginx combined log format:
# 127.0.0.1 - - [27/Mar/2026:12:00:00 +0000] "GET /projects HTTP/1.1" 200 1234 "-" "UA"
LOG_PATTERN = re.compile(
    r'^(?P<ip>\S+)\s+\S+\s+\S+\s+\[[^\]]+\]\s+"(?P<method>[A-Z]+)\s+(?P<path>\S+)\s+[^"]+"\s+\d+\s+\d+'
)


def parse_access_log(log_path: Path) -> tuple[set[str], Counter[str]]:
    """Return unique IPs and path visit counts from an Nginx access log."""
    unique_ips: set[str] = set()
    path_counts: Counter[str] = Counter()

    if not log_path.exists():
        return unique_ips, path_counts

    with log_path.open("r", encoding="utf-8", errors="ignore") as file:
        for raw_line in file:
            line = raw_line.strip()
            match = LOG_PATTERN.match(line)
            if not match:
                continue
            unique_ips.add(match.group("ip"))
            path = match.group("path")
            # Strip query string for cleaner popularity stats.
            normalized_path = path.split("?", 1)[0]
            path_counts[normalized_path] += 1

    return unique_ips, path_counts


def write_stats(output_path: Path, unique_ips: set[str], path_counts: Counter[str]) -> None:
    """Write a simple text report with totals and popular pages."""
    top_pages = path_counts.most_common(20)
    lines = [
        "Portfolio Visitor Stats",
        "=======================",
        f"Unique IP addresses: {len(unique_ips)}",
        f"Total page hits: {sum(path_counts.values())}",
        "",
        "Top pages:",
    ]

    if not top_pages:
        lines.append("- No valid log entries found.")
    else:
        for path, count in top_pages:
            lines.append(f"- {path}: {count}")

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    # Default VPS path for Nginx access logs.
    access_log = Path("/var/log/nginx/access.log")
    stats_file = Path("stats.txt")
    unique_ips, path_counts = parse_access_log(access_log)
    write_stats(stats_file, unique_ips, path_counts)


if __name__ == "__main__":
    main()
