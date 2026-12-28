# 3-minute demo video: script and shot list (you record it; use only screens with no private content)

**Rules**

* Show only what really works on your machine today. If a step fails on camera, cut the claim, not the failure.
* The video shows how the application works. It does not show that context makes translations better: study A found no gain.
* Do not publish the video or send it to anyone who may take part before the user study is finished, and show none of the 12 labels of `study/task_cards.md`.

| Time | Shot | Voice-over (rewrite in your words) | On-screen caption |
| :-- | :-- | :-- | :-- |
| 0:00-0:20 | Title card, then a menu in a foreign-language app | Text on a screen is short, so one word can have several translations. | "One word, several translations" |
| 0:20-0:45 | VS Code: capture "Branch"; the result window shows the programming sense and the context | The app reads which program is in front and looks for a term of that domain. | "Context: VS Code (IDE)" |
| 0:45-1:05 | Word or LibreOffice: capture "Branch"; another sense | Same word, other program, other entry of the glossary. | "Context: Word (Office)" |
| 1:05-1:25 | A GitHub page in the browser | In a browser the website decides, not the browser. | "Context: GitHub (IDE)" |
| 1:25-1:45 | Translation memory: capture "3 files changed", then "12 files changed"; badge *Memory* | It has learned the pattern, so the second capture asks no engine. | "Memory: no engine call" |
| 1:45-2:05 | Settings > Translation engines | The picture stays on the computer; the text goes to the engines that are switched on. | "Screenshots never leave the PC" |
| 2:05-2:40 | The three charts in `assets/charts/` | Does the program's domain predict what human translators chose? In my tests: no gain. A small model finds a named button in another language better than the baselines, but it does not stay silent reliably, so I left it out of the app. | "No gain shown" / "Finding: yes. Refusing: not good enough" |
| 2:40-3:00 | The verdict on the user study, then the repository | The verdict of the study in the words of the paper, and what is still not measured. | The verdict, word for word |

Checklist before recording: close private windows and notifications; use a clean profile; the bundled database must be switched on for "Branch"; try every shot once; check the Windows features you show against `docs/MANUAL_QA.md`.
