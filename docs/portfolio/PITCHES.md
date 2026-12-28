# Pitches (rewrite in your own voice; keep only true claims)

**30 seconds.** "A word like *Branch* means one thing in a code editor and another in an office form. I built a Windows app that translates any text on the screen and looks
at which program it comes from. Then I tested the idea behind it on translations that people wrote for open-source programs, and it showed no gain. That negative result
stands in my paper, next to the parts that worked."

**2 minutes**

1. **Problem.** Text on a screen is short and has no sentence around it, so a translator has to guess.
2. **What I built.** A tray app: select a region, it recognises the text, looks in a glossary that knows domains, then in a memory of earlier translations, then asks an engine.
3. **Study A.** Does the domain of a program predict the translation its human translators chose? Three experiments, limits fixed before each run: no gain shown.
4. **Study B.** Can a small trained model find the button that an English tutorial names, on a screen in another language? It finds it more often than every baseline. It cannot tell reliably when the
   button is missing, and a second model did not solve that, so neither is in the app.
5. **Study C.** Does the app help people? *Before the study:* the criteria are public and no session has been run. *After it:* say the verdict in the words of the paper.
6. **Not tested.** Text recognition on real screens. The labels of study B were lists, not screens.
7. **What I learned and what comes next.** Your own words.

An AI assistant wrote most of the code and drafted much of the paper. Say so before somebody asks, and say what you decided and checked (`docs/AI_ASSISTANCE.md`).
