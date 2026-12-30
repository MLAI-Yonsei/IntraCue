# Corrected QT formulas

Triggers: QTc, corrected QT, QT interval, Rautaharju, Hodges, Bazett, Fridericia.

- Use the formula named in the question. For the Rautaharju correction used here, `QTc = QT × (120 + heart rate in bpm) / 180`, with QT and QTc in the same time units.
- Do not substitute the Hodges correction (`QTc = QT + 1.75 × (HR − 60)`) or a rate correction based on RR interval. These are different formulas.
- Substitute the reported QT and heart rate, retain precision until the final value, and return the requested units.
