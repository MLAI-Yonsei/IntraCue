# Anion gap, delta gap, and fractional sodium excretion

Triggers: delta gap, delta AG, delta-delta, anion gap, albumin-corrected anion gap, bicarbonate, corrected sodium, hyperglycemia, osmolality, FENa, fractional excretion of sodium, urine sodium, urine creatinine.

## Fractional excretion of sodium (FENa)

- Calculate `FENa (%) = (urine Na × serum creatinine) / (serum Na × urine creatinine) × 100`. Use paired urine and serum measurements from the requested time. Keep sodium units consistent with each other and creatinine units consistent with each other; the ratios then cancel.
- Do not round intermediate values. Preserve at least five decimal places in the final percentage when meaningful if no precision is specified. Report the percent-valued number, not the fractional proportion; omit a `%` sign when the requested format is a bare scalar.

- Calculate the anion gap as `AG = Na − (Cl + HCO3)`, using values from the requested time.
- Distinguish serum total CO₂/bicarbonate (a concentration, usually mmol/L or mEq/L) from PaCO₂ (a partial pressure in mmHg); PaCO₂ is not the bicarbonate input. If the note gives an initial ABG with explicit HCO₃ and labels a CO₂ value in mmHg, use the stated HCO₃ rather than treating PaCO₂ as bicarbonate. Do not substitute a later ABG for the requested initial sample.
- For albumin-corrected AG, first calculate AG from the contemporaneous sodium, chloride, and bicarbonate, then use `corrected AG = AG + 2.5 × (4.0 − albumin in g/dL)` unless the question supplies another normal albumin. Convert albumin from g/L to g/dL by dividing by 10. If a quoted AG conflicts with the component electrolytes, recalculate from the electrolytes rather than silently carrying forward the inconsistent value.
- In this task, “delta gap” means `ΔAG = AG − 12 mEq/L` (normal AG 12). Do not add bicarbonate: `(AG − 12) + HCO3` is corrected bicarbonate/delta-delta, a different quantity even if a source uses “delta gap” differently.
- Preserve the sign: an AG below 12 gives a negative delta gap.
- For a delta ratio, use `(AG − 12) / (24 − HCO3)`; keep it distinct from delta gap and corrected bicarbonate.
- For the Hillier (1999) hyperglycemia correction, use `corrected Na = measured Na + 2.4 × ((glucose − 100) / 100)` when glucose is in mg/dL. Do not use the 1.6 coefficient when Hillier (1999) is specified.
- Calculated serum osmolality in conventional US units is `2 × Na + glucose/18 + BUN/2.8`, with glucose and BUN in mg/dL. Add ethanol divided by 4.6 if the question does not instruct you to assume alcohol is zero.
