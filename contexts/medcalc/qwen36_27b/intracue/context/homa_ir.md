# HOMA-IR

Triggers: HOMA-IR, HOMA IR, Homeostatic Model Assessment for Insulin Resistance, fasting insulin, insulin resistance score.

- Standard HOMA-IR: `(fasting glucose in mmol/L × fasting insulin in µU/mL) / 22.5`, equivalently `(glucose in mg/dL × insulin in µU/mL) / 405`.
- Convert insulin from pmol/L to µU/mL by dividing by 6. Therefore, when insulin is in pmol/L, use `(glucose in mmol/L × insulin in pmol/L) / 135`. Do not insert pmol/L directly into the formula whose insulin unit is µU/mL.
- Convert glucose units before calculation (`mg/dL ÷ 18 = mmol/L`). Keep full precision through the calculation; HOMA-IR is dimensionless.
