# Pitches (rewrite in your own voice; keep only true claims)

**30 seconds.** "Translating software menus is hard because a word like *Branch* means different things in a code editor and in an office
form. I built a Windows tray app that reads which application you are using and chooses the right term, and I wrote the experiments to test
whether that really helps - including the parts I have not been able to measure yet."

**2 minutes.** Problem (ambiguity of isolated UI strings) -> approach (foreground application and site context, glossary with domain
scores, learned placeholder translation memory, OCR tuned for UI text) -> what I tested (whether the application predicts the wording that human
translators of open-source programs chose: no gain shown; whether a small trained model finds a named button on a screen in another language: yes, but it cannot tell reliably when the button is missing) -> what I did not test (real-screenshot OCR, Windows profile, user study
so far) -> what I learned (rigorous evaluation is harder than building features; honest limits make a project stronger) -> what next.
