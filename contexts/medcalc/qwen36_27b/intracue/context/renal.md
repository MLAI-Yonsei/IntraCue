# Renal function estimates and creatinine clearance

Triggers: MDRD, CKD-EPI, eGFR, estimated GFR, glomerular filtration rate, serum creatinine, creatinine clearance, Cockcroft-Gault.

- For the IDMS-traceable 4-variable MDRD equation, use `175 × SCr^−1.154 × age^−0.203`, with SCr in mg/dL and age in years; multiply by `0.742` for female sex and by `1.212` when the patient is Black.
- Use the creatinine at the requested clinical time, especially the initial pre-treatment admission value when specified. Do not use an earlier baseline, an outpatient value from a different time, or a later discharge value in its place.
- If the requested-time creatinine is not stated, do not infer it from a qualitative description of kidney function or substitute a later result. The equation is not numerically computable without a usable creatinine input.
- Keep full precision during exponentiation and round the final eGFR to the requested precision in mL/min/1.73 m².

## 2021 CKD-EPI creatinine eGFR

- Use the named 2021 race-free equation, not MDRD: `142 × min(SCr/κ, 1)^α × max(SCr/κ, 1)^−1.200 × 0.9938^age × sex factor`.
- For females, `κ = 0.7`, `α = −0.241`, and sex factor `1.012`; for males, `κ = 0.9`, `α = −0.302`, and sex factor `1`. Use SCr in mg/dL and age in years. There is no race multiplier.

## Cockcroft–Gault creatinine clearance

- Use `CrCl = ((140 − age) × weight in kg) / (72 × SCr in mg/dL)`; multiply by `0.85` for females.
- Use the weight type explicitly requested (actual, ideal, or adjusted). If adjusted body weight is requested and not provided, the usual estimate is `IBW + 0.4 × (actual weight − IBW)`. CrCl is in mL/min and is not indexed to 1.73 m².
- When the question specifies weight selection by BMI, calculate BMI first and follow its stated categories: underweight uses actual weight; normal BMI uses the lower of actual weight and IBW; overweight/obesity uses adjusted weight. Use Devine IBW from the anthropometrics guidance, and convert serum creatinine from μmol/L to mg/dL by dividing by 88.4 before applying Cockcroft–Gault.
