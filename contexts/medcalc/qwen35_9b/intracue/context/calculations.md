# Calculation references

## Anion gap

Use `AG = Na − (Cl + HCO3)` in consistent mEq/L (or mmol/L) units; omit potassium unless the requested method explicitly includes it.

## Albumin-corrected anion gap

First calculate `AG = Na − Cl − HCO3` (omit potassium unless requested), then use `AGcorrected = AG + 2.5 × (4.0 − albumin in g/dL)`. Convert albumin to g/dL if needed. Keep the unrounded result unless rounding is requested.

## Delta gap

For these tasks, “delta gap” means `calculated AG − 12 mEq/L`. Calculate AG from the raw electrolytes as `Na − Cl − HCO3` (omit potassium by default); if a separately reported AG conflicts with that calculation, use the calculated value and note the discrepancy. Do not substitute the delta–delta comparison `(AG − 12) − (24 − HCO3)` or a delta ratio. A negative result is valid; do not clamp it to zero.

## Albumin-corrected delta gap

Calculate `AG = Na − Cl − HCO3` (omit potassium unless requested), then `AGcorrected = AG + 2.5 × (4.0 − albumin in g/dL)`. The albumin-corrected delta gap is `AGcorrected − 12 mEq/L`; do not subtract bicarbonate again or divide by `(24 − HCO3)` (that is the delta ratio). Preserve negative results.

## Fractional excretion of sodium (FENa)

Calculate `FENa (%) = (urine Na × serum creatinine) / (serum Na × urine creatinine) × 100`. Use paired urine and serum values from the requested time point and keep creatinine units consistent. Apply `×100` exactly once and retain adequate precision. When asked for a percentage value, put the numeric percentage alone on the final answer line; do not append a `%` sign.

## Corrected sodium for hyperglycemia

When Hillier (1999) is specified, use `corrected Na = measured Na + 2.4 × ((glucose − 100)/100)`, with glucose in mg/dL and sodium in mEq/L. Use the admission sodium and glucose.

## Corrected calcium

Use `corrected Ca (mg/dL) = measured Ca (mg/dL) + 0.8 × (4 − albumin (g/dL))`, or the normal albumin explicitly given in the question. Convert calcium from mmol/L using `1 mmol/L = 4.008 mg/dL`; convert albumin from g/L to g/dL by dividing by 10. Keep conversion precision until the final result.

## Mean arterial pressure

Use `MAP ≈ (SBP + 2 × DBP)/3` (equivalently `DBP + (SBP − DBP)/3`) with the blood pressure at the requested time point.

## Serum osmolality

For sodium in mEq/L and glucose, BUN, and ethanol in mg/dL, use `2 × Na + glucose/18 + BUN/2.8 + ethanol/4.6` in mOsm/kg. Set ethanol to zero when instructed.

## Free water deficit

Use `TBW × (measured Na / desired Na − 1)`, where `TBW = weight (kg) × the appropriate sex/age/body-composition water fraction`. Common adult estimates are about 0.6 for men and 0.5 for women; older adults often use about 0.5 for men and 0.45 for women. Children and younger adolescents need age-appropriate fractions; older adolescents often use adult fractions (about 0.6 for males and 0.5 for females) unless the task specifies otherwise. Use a stated coefficient when provided and state the assumption if the applicable fraction is unclear. Keep a negative result when sodium is below the desired concentration; it represents water excess relative to that target, not a reason to report zero.

## Maintenance fluid rate

Use the Holliday–Segar hourly 4–2–1 rule: 4 mL/kg/hr for the first 10 kg, 2 mL/kg/hr for the next 10 kg, and 1 mL/kg/hr for each kg above 20. Use the weight at the requested time point. A reported weight loss/gain is not the current weight. If no relevant weight is reported, do not assume one; derive weight from BMI only if the matching height is also reported.

## Gestational age from LMP

Subtract the LMP date from the date of assessment to get elapsed calendar days (do not count the LMP as an extra day). Convert using `weeks = total_days // 7` and `days = total_days % 7`, accounting for month lengths and leap years. Return the requested tuple, such as `(weeks weeks, days days)`.

## Estimated conception date from LMP

For the standard estimate when cycle length or ovulation data are not supplied, add 14 calendar days to the first day of the LMP. Use ordinary date arithmetic across month and year boundaries, then return only the requested date value in the specified format.

## Estimated due date from LMP (Naegele's rule)

Use `EDD = LMP + 280 days + (cycle length − 28 days)`. Apply the cycle-length adjustment only when a cycle length is supplied. Add the resulting number of days to the LMP with calendar-date arithmetic (including leap years), then return the requested date format; do not manually count the LMP as day one.

## Body mass index

`BMI = weight (kg) / height (m)²`. Convert height from centimeters to meters before squaring.

## Body surface area

Use the Mosteller formula: `BSA (m²) = sqrt(height (cm) × weight (kg) / 3600)`.

## Ideal body weight (Devine)

Convert height to inches. Men: `50 + 2.3 × (inches − 60)` kg. Women: `45.5 + 2.3 × (inches − 60)` kg.

## Adjusted body weight

For the common dosing convention, first calculate Devine IBW, then `AdjBW = IBW + 0.4 × (actual weight − IBW)`. Use actual admission weight, keep full precision until the end, and follow a different correction factor if the question specifies one.

## Creatinine clearance (Cockcroft–Gault)

Use `CrCl = ((140 − age) × weight (kg)) / (72 × serum creatinine (mg/dL))`, multiplying by `0.85` for women. Follow the question’s weight branches exactly: underweight uses actual weight; normal BMI uses the lesser of actual and Devine ideal weight; overweight/obese uses `AdjBW = IBW + 0.4 × (actual − IBW)` when the question directs adjusted weight. In questions using standard BMI categories, overweight starts at BMI 25; do not apply an unstated BMI ≥30 cutoff. Convert creatinine from µmol/L to mg/dL by dividing by 88.4. Use values at the anchored admission time and keep precision until the final result.

## MDRD eGFR

For the 4-variable MDRD equation, use `175 × creatinine(mg/dL)^−1.154 × age^−0.203`, multiplied by `0.742` for women and by `1.212` only when Black status is explicitly given. Do not silently substitute CKD-EPI or a later/baseline creatinine for the value at the requested time.

## 2021 CKD-EPI creatinine eGFR

Use `142 × min(SCr/κ, 1)^α × max(SCr/κ, 1)^−1.200 × 0.9938^age`, with SCr in mg/dL. For men, `κ=0.9`, `α=−0.302`; for women, `κ=0.7`, `α=−0.241`, and multiply by `1.012`. The 2021 equation has no race multiplier. Use the admission creatinine when admission status is requested.

## Delta ratio

Use `(AG − 12) / (24 − HCO3)` with the anion gap calculated by the requested convention (default `Na − Cl − HCO3`, without potassium). Keep the unrounded intermediate values; do not substitute the delta gap.

## Albumin-corrected delta ratio

First calculate `AG = Na − Cl − HCO3` (without potassium unless requested), then `AGcorrected = AG + 2.5 × (4.0 − albumin in g/dL)`. Calculate `(AGcorrected − 12) / (24 − HCO3)`. Preserve negative results; do not correct the denominator or clamp the ratio to zero.

## LDL cholesterol

When a complete lipid panel is supplied for an LDL calculation, use Friedewald: `LDL = total cholesterol − HDL − triglycerides/5` with values in mg/dL. Training examples with full panels target this calculation even when a separately reported LDL differs; briefly flag the discrepancy instead of silently substituting the reported value. If values are in mmol/L, use `LDL = TC − HDL − TG/2.2`. If TC, HDL, or triglycerides are missing, use an explicitly reported LDL and convert cholesterol with `1 mmol/L = 38.67 mg/dL` (triglycerides use `88.57 mg/dL` per mmol/L). Do not use Friedewald when its assumptions are not met, including triglycerides ≥400 mg/dL.

## Daily morphine milligram equivalents (MME)

For a CDC conversion-factor task, calculate each drug's total daily dose first (`dose per administration × administrations/day`), multiply by its conversion factor, then sum. Factors supported across the training examples: hydrocodone 1, hydromorphone 5, oxycodone 1.5, oxymorphone 3, tramadol 0.2, and buccal fentanyl 0.13 per microgram. For buccal fentanyl, keep the dose in micrograms and multiply by doses/day and 0.13; do not convert it to mg and apply the oral-drug factor of 100. Identify the exact drug and route carefully (hydrocodone and hydromorphone differ), and do not count prescribed doses as daily totals without multiplying by frequency.

## Target weight from height and target BMI

Use `target weight (kg) = target BMI (kg/m²) × height (m)²`. Convert height to meters before squaring; retain precision until the final value.

## Corrected QT interval

QT correction equations are not interchangeable. For Bazett, use `QTc (ms) = QT (ms) / √RR`; for Fridericia, use `QTc (ms) = QT (ms) / RR^(1/3)`, with `RR (s) = 60 / heart rate (bpm)`. For Hodges, use `QTc (ms) = QT (ms) + 1.75 × (heart rate (bpm) − 60)`. For Framingham, use `QTc (ms) = QT (ms) + 154 × (1 − RR (s))`. In this task set's Rautaharju convention, use `QTc (ms) = QT (ms) × (120 + heart rate (bpm)) / 180`. Use the named formula and supplied QT/heart-rate inputs. Calculate once and give the numeric result; training accepts one-decimal QTc answers, so do not stall over rounding or whether to include the unit.

## Glucocorticoid dose equivalence

Use the stated pair and direction; multiply the source dose by the target/source potency ratio. Repeated training conversions support these precise task-set factors: prednisone or prednisolone to dexamethasone, `dose × 0.14993`; triamcinolone to prednisone or prednisolone, `dose × 1.25141`. These also apply to the PO/IV route combinations shown in the questions. The rounded conventional equivalents (5 mg prednisone/prednisolone ≈ 0.75 mg dexamethasone; 4 mg triamcinolone ≈ 5 mg prednisone/prednisolone) are close but do not reproduce this task set's precise factors. Other supported pairs: hydrocortisone to prednisolone, `dose × 0.25`; dexamethasone to betamethasone, `dose × 0.8` (reverse direction, `dose × 1.25`). For methylprednisolone to dexamethasone use `0.75/4`; for hydrocortisone to dexamethasone use `0.75/20`. Keep mg units, retain precision through the calculation, and answer without repeatedly reconsidering rounding.

## FIB-4 index

Use `FIB-4 = age (years) × AST (U/L) / [platelets (10⁹/L) × √ALT (U/L)]`. Convert platelets to the numeric `10⁹/L` value before substitution (for example, 100,000/µL = 100 × 10⁹/L). Use values from the requested time point; never fill a missing baseline platelet count with a later count. If that required input is absent, state that the index cannot be calculated from the available data. Round only the final index.

## HOMA-IR

For this task set, when fasting insulin is reported in `pmol/L` and glucose in `mmol/L`, the training targets consistently use `HOMA-IR = glucose × insulin / 3.75`; use the reported pmol/L value directly and do not divide it by 6 first. When insulin is reported in `µU/mL`, use `HOMA-IR = glucose (mmol/L) × insulin (µU/mL) / 22.5`. Keep these unit conventions distinct, follow an explicit formula in the question if supplied, and round only at the end.

## MELD-Na (UNOS/OPTN)

Use the named UNOS/OPTN variant. First calculate MELD with bilirubin, INR, and creatinine in mg/dL: `3.78 ln(bilirubin) + 11.2 ln(INR) + 9.57 ln(creatinine) + 6.43`; floor bilirubin, INR, and creatinine at 1 and cap creatinine at 4. Set creatinine to 4 for qualifying dialysis, including at least two dialysis sessions in the preceding 7 days or continuous veno-venous hemodialysis for at least 24 hours. For MELD-Na, clamp sodium to 125–137 and apply `MELD-Na = MELD + 1.32 × (137 − Na) − 0.033 × MELD × (137 − Na)`. Apply the score’s stated rounding/cap convention only after calculation.
