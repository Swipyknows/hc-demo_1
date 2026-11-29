"""Readable terminal output for the CLI: sections, step headers, coloured diffs and verdicts.

Plain ANSI escape codes, no extra dependencies. Colour is switched off when stdout is not a
terminal or NO_COLOR is set, so redirected output (files, CI logs) stays clean.
"""
import os
import re
import shutil
import sys
import textwrap

try:                                    # never crash on a console that can't print '─' etc.
    sys.stdout.reconfigure(errors="replace")
except (AttributeError, ValueError):
    pass

UNICODE = "utf" in (getattr(sys.stdout, "encoding", "") or "").lower()
# Line-drawing glyphs, with ASCII fallbacks for consoles that can't show them
H, BAR, DOT, ARROW, BULLET, MORE = (("─", "│", "·", "→", "•", "…") if UNICODE
                                    else ("-", "|", "-", "->", "*", "..."))
COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ
_CODES = {"bold": "1", "dim": "2", "italic": "3", "red": "31", "green": "32", "yellow": "33",
          "blue": "34", "magenta": "35", "cyan": "36"}
STATUS_COLORS = {
    "PASS": "green", "FIXED": "green", "SUCCESS": "green", "OK": "green", "NO_FAULT": "green",
    "FAIL": "red", "FAILED": "red", "BUILD_FAIL": "red", "HARDFAULT": "red", "NOT": "red",
    "UNHANDLED_EXCEPTION": "red", "REJECTED": "red", "DENIED": "red",
    "ATTEMPT_LIMIT": "yellow", "STEP_LIMIT": "yellow",
}
LABEL_PAD = 12


def style(text, *names):
    names = [n for n in names if n]
    if not COLOR or not names:
        return text
    return "".join(f"\033[{_CODES[n]}m" for n in names) + text + "\033[0m"


def status_color(value):
    return STATUS_COLORS.get(str(value).split()[0].rstrip(",:") if value else "")


def width():
    return max(60, min(shutil.get_terminal_size((100, 24)).columns, 110))


def rule(title="", color="cyan"):
    head = f"{H * 2} {title} " if title else ""
    print("\n" + style(head + H * max(0, width() - len(head)), color, "bold"))


def field(label, value, color=None):
    """'  Label        value' with the value wrapped and aligned under itself."""
    indent = 2 + LABEL_PAD + 1
    lines = []
    for para in str(value).splitlines() or [""]:
        lines += textwrap.wrap(para, width() - indent) or [""]
    print("  " + style(label.ljust(LABEL_PAD), "dim") + " " + style(lines[0], color))
    for l in lines[1:]:
        print(" " * indent + style(l, color))


def color_line(line):
    """Colour diff lines, '> ' marked source lines and 'KEY: value' report lines."""
    if line.startswith(("+++", "---")):
        return style(line, "bold")
    if line.startswith("+"):
        return style(line, "green")
    if line.startswith("-"):
        return style(line, "red")
    if line.startswith("@@"):
        return style(line, "cyan")
    if line.lstrip().startswith("> "):
        return style(line, "yellow")
    m = re.match(r"([A-Z][A-Z /()+-]*):(\s*)(.*)$", line)
    if not m:
        return line
    key, sp, val = m.groups()
    c = status_color(val)
    if key == "UART CHECK":
        c = "green" if val.startswith("all") else "yellow"
    return style(key + ":", "bold") + sp + style(val, c)


def block(text, indent=4, max_lines=10, colorize=color_line):
    """Indented, gutter-marked text, long lines clipped, long blocks truncated."""
    lines = str(text).rstrip().splitlines() or ["(empty)"]
    room = width() - indent - 2
    pad = " " * indent
    for l in lines[:max_lines]:
        l = l if len(l) <= room else l[:room - len(MORE)] + MORE
        print(pad + style(BAR + " ", "dim") + (colorize(l) if colorize else l))
    if len(lines) > max_lines:
        print(pad + style(f"{BAR} {MORE} {len(lines) - max_lines} more lines", "dim"))


def sources(result, indent=4):
    """retrieve_docs result -> one bullet per cited page."""
    cites = re.findall(r"^\[(.+?) p\.(\d+)\]$", result, re.M)
    if not cites:
        block(result, indent, 3)
    for src, page in cites:
        print(" " * indent + style(BULLET + " ", "magenta") + f"{src}, p.{page}")


def _tool_summary(tool, args):
    if tool == "gdb_command":
        return style(args.get("command", ""), "cyan")
    if tool == "retrieve_docs":
        return style(f'"{args.get("query", "")}"', "cyan")
    if tool == "read_source":
        rng = f":{args['start']}-{args.get('end', '')}" if "start" in args else ""
        return style(args.get("path", "main.c") + rng, "cyan")
    if tool == "apply_patch":
        return style(args.get("path", "main.c"), "cyan")
    return ""


class AgentPrinter:
    """Prints agent-loop events (see Agent.run) as readable, sectioned output."""

    MAX_LINES = {"run_firmware": 16, "verify_fix": 6, "read_source": 6, "apply_patch": 30}

    def __init__(self):
        self.loop_started, self.last_thought, self.last_t = False, None, 0.0

    def thinking(self, step):
        if COLOR:                                       # transient line, overwritten next
            print(style(f"  [{step:>2}] waiting for the model{MORE}", "dim"), end="\r", flush=True)

    def event(self, step, thought, tool, args, result, t):
        if COLOR:
            print("\033[2K", end="")                   # clear the 'waiting' line
        dt, self.last_t = t - self.last_t, t           # time this step took (model + tool)
        if step == 0 and tool == "analyze":
            rule(f"OBSERVE {DOT} build and run in QEMU")
            block(result, max_lines=30)
            return
        if step == 0 and tool == "retrieve_docs":
            print("\n  " + style("Fault documentation (retrieved automatically)", "magenta", "bold"))
            print("    " + style("query ", "dim") + args.get("query", ""))
            sources(result)
            return
        if not self.loop_started:
            rule(f"AGENT LOOP {DOT} " + f" {ARROW} ".join(["analyze", "debug", "fix", "verify"]))
            self.loop_started = True

        print(f"\n  {style(f'[{step:>2}]', 'bold', 'blue')} {style(tool, 'bold')}  "
              f"{_tool_summary(tool, args)}  {style(f'+{dt:.1f}s', 'dim')}")
        if thought and (step, thought) != self.last_thought:
            self.last_thought = (step, thought)
            lines = textwrap.wrap(" ".join(thought.split()), width() - 8)
            for l in lines[:4]:
                print("      " + style(l, "dim", "italic"))
            if len(lines) > 4:
                print("      " + style(MORE, "dim"))
        if tool == "(none)":
            print("    " + style("no tool call; asked the model to continue", "yellow"))
        elif tool == "retrieve_docs":
            sources(result)
        else:
            if tool == "apply_patch" and args.get("root_cause"):
                print("    " + style("root cause ", "dim") + args["root_cause"])
            block(result, max_lines=self.MAX_LINES.get(tool, 8))
