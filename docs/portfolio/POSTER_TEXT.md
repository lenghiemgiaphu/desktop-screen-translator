# Poster text (A1)
Take every number from the output of `python scripts/build_report.py`; the three charts are in `assets/charts/`. Large type for the titles of the boxes: they alone must tell the story.

**Title:** What can the translations of open-source programs teach a screen translator?

| Box | Title of the box | Text |
| :-- | :-- | :-- |
| Problem | One word, several translations | Text on a screen is short and has no sentence around it. It seems natural to let the running program choose the word. |
| System | Which program is it? | Capture, context, lookup, result. The lookup prefers glossary terms of the program's domain. |
| Data | Translations that people wrote | Files of 17 open-source programs in eight languages at pinned commits, six more programs for the last experiment. All limits were fixed before each run. |
| Study A | Following the domain showed no gain | Figure 1. One program is held out, and a rule guesses its translations from the others. |
| Study B | A small model finds the button, but does not know when it is missing | Figures 2 and 3. The model picks one label out of 30. It is not in the application. |
| Study C | The verdict on RQ5, word for word | Each person explains 12 labels, half with the application and half with their usual way. Before the study: "Not run yet", and the criteria. |
| Limits | What this does not show | Lists of labels, not real screens. Few programs per domain. Participants who know the author. Text recognition on real screens was not tested. |
| Ethics | Consent, privacy, AI assistance | Adults with informed consent, anonymous codes, only totals published. An AI assistant wrote most of the code and drafted much of the text. |
| Reproduce | Everything is public | Commit, commands, QR code to the repository, contact. |
