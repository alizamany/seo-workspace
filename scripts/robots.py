"""robots.txt همان‌طور که گوگل می‌خواند (RFC 9309): * و $ در مسیر، گروه دقیق‌تر برای هر ربات، و برد با بلندترین قانون.

urllib.robotparser این‌ها را ندارد و قانونی مثل Disallow: /*?orderby= را نمی‌بیند.
"""
from __future__ import annotations

from urllib.parse import unquote, urlsplit

GOOGLE, OURS = "googlebot", "seo-workspace"


class Robots:
    def __init__(self, text: str):
        self.sitemaps: list[str] = []
        self.groups: dict[str, list[tuple[bool, str]]] = {}
        self.delays: dict[str, float] = {}
        agents, naming = [], False
        for line in text.removeprefix("\ufeff").splitlines():
            name, _, value = line.split("#")[0].partition(":")
            name, value = name.strip().lower(), value.strip()
            if name == "user-agent":
                agents = [*agents, value.lower()] if naming else [value.lower()]
                self.groups.setdefault(value.lower(), [])
                naming = True
            elif name in ("allow", "disallow"):
                naming = False
                for agent in agents if value else []:
                    self.groups[agent].append((name == "allow", value))
            elif name == "crawl-delay":
                try:
                    self.delays.update({agent: float(value) for agent in agents})
                except ValueError:
                    pass
            elif name == "sitemap" and value:
                self.sitemaps.append(value)

    def _group(self, agent: str) -> str:
        return max((name for name in self.groups if name and name != "*" and agent.startswith(name)), key=len, default="*")

    def closes(self, url: str, agent: str = GOOGLE) -> str:
        """قانونی که این آدرس را می‌بندد؛ خالی یعنی باز است."""
        parts = urlsplit(url)
        path = unquote((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        fitting = [(len(rule), allow, rule) for allow, rule in self.groups.get(self._group(agent), []) if _fits(unquote(rule), path)]
        _, allow, rule = max(fitting, default=(0, True, ""))  # در تساوی، Allow برنده است
        return "" if allow else f"Disallow: {rule}"

    def delay(self, agent: str = OURS) -> float:
        return self.delays.get(self._group(agent), 0.0)


def _fits(rule: str, path: str) -> bool:
    ends = rule.endswith("$")
    head, *middle = (rule[:-1] if ends else rule).split("*")
    if ends and not middle:
        return path == head
    if not path.startswith(head):
        return False
    tail, at = middle.pop() if ends else "", len(head)
    for part in middle:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return path.endswith(tail) and len(path) - len(tail) >= at
