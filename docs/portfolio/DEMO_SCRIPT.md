# 3-minute demo video: script and shot list (you record it; use only screens with no private content)

Rule: show only what really works on your machine today; if a step fails on camera, cut the claim, not the failure.

| Time | Shot | Voice-over (rewrite in your words) | On-screen caption |
| :-- | :-- | :-- | :-- |
| 0:00-0:20 | Face or title card, then a menu in a foreign-language app | The problem: short UI text without context is ambiguous. | "Same word, different meaning" |
| 0:20-0:50 | VS Code: capture "Branch" -> popup shows the IDE sense with the context pill | The app reads the foreground application and picks the matching term. | "Context: VS Code (IDE)" |
| 0:50-1:15 | Word (or a form): capture "Branch" -> different sense | Same string, different application, different term. | "Context: Word (Office)" |
| 1:15-1:40 | Browser tab on a site covered by a rule | Site-level context decides when the app is just "Chrome". | "Context: GitHub (IDE)" |
| 1:40-2:05 | Translation memory: capture "3 files changed" then "12 files changed" -> badge *Memory* | Learned templates answer repeats without an engine call. | "Memory: no engine call" |
| 2:05-2:30 | Privacy: Settings > Privacy / engines list; the Google hint | What leaves the machine, what does not. | "Screenshots never leave the PC" |
| 2:30-3:00 | Terminal: `python -m experiments.run_all --quick`, then `results/status.json` | How I evaluated it, and what I have not measured yet. | "Evidence: reproducible; gaps listed" |

Checklist before recording: close private windows and notifications; use a clean profile; check the Windows features you show against `docs/MANUAL_QA.md`.
