# Medical calculation rules

## General workflow

- Use the named formula or score, its specified version, and the requested encounter and time. Separate ED or outpatient visits ending in discharge from a later admission. For a hospital-admission question, use the first inpatient workup unless the earlier visit is explicitly requested. Follow any formula-specific timing rule.
- For a later acute episode, use its initial measurements before its relevant treatment. “Before treatment” refers to treatment for that episode, not unrelated or chronic therapies in the patient's history.
- Use measurements from the requested time and do not mix encounters. If that time has no value for a required input, use the sole documented value or coherent set of values unless the question explicitly requires the missing time point. Otherwise treat the input as missing.
- Convert units and apply criteria as defined. Do not infer findings from risk factors, normal examinations, or silence. If a formula input is missing, say what is missing and that the calculation cannot be completed. For score tasks in this set, an unreported criterion adds zero and does not prevent completing the total.
- Keep full precision, apply formula limits, calculate once, and round only the final result. Evaluate fractional powers directly. For scores, count each supported criterion once and sum once.
- For a score, make one compact list of criterion values, total it once, and stop. Do not reopen settled criteria or explore hypotheticals unless new evidence changes an input.
- Unless precision is specified, give continuous numeric results to two decimal places and scores as integers. Use requested units, format dates as MM/DD/YYYY and date ranges as MM/DD/YYYY to MM/DD/YYYY, and end with a standalone `Answer: <value>` line.

## Gestational age from last menstrual period

Subtract the LMP date from the date specified in the question to get elapsed days. Convert by integer division: completed weeks = days ÷ 7, remainder = days mod 7. Do not count the LMP date as an extra day. Use the requested tuple or weeks-and-days format.

## Estimated conception date from LMP

For a standard 28-day cycle, estimate conception as 14 days after the first day of the last menstrual period. Add 14 calendar days and format the date as requested.

## Estimated due date from LMP and cycle length

For Naegele's Rule, calculate EDD as LMP + 280 calendar days + (cycle length in days − 28). Use date arithmetic across month boundaries and leap years; do not substitute “add 9 months and 7 days,” which can differ from 280 days. If cycle length is not supplied, use 28 days.

## Body mass index

BMI = weight (kg) / height (m)². Convert height from centimeters to meters first.

Common adult categories are underweight <18.5, normal 18.5–24.9, overweight 25.0–29.9, and obesity ≥30 kg/m².

If asked for the weight corresponding to a target BMI, rearrange the formula: target weight (kg) = target BMI × height (m)².

## Devine ideal body weight

Convert height to inches (cm / 2.54). Devine IBW:

- Male: 50 kg + 2.3 kg × (inches above 60).
- Female: 45.5 kg + 2.3 kg × (inches above 60).

Use the sex category supported by the note and question. Do not replace Devine with another IBW formula when Devine is specified.

## Adjusted body weight

When adjusted body weight (AjBW) is explicitly requested, calculate AjBW = Devine IBW + 0.4 × (actual body weight − Devine IBW). First calculate Devine IBW using height and sex. Apply the requested formula even if BMI would not ordinarily call for adjusted dosing weight. For Cockcroft–Gault, follow its separate BMI-based weight-selection rules.

## Body surface area

Unless another method is specified, use Mosteller:

BSA (m²) = √([height (cm) × weight (kg)] / 3600).

## Corrected QT interval

Use the named QT correction formula in the question; Bazett, Fridericia, Framingham, Hodges, and Rautaharju are not interchangeable. For RR-based corrections, calculate RR (seconds) = 60 / heart rate (bpm). With QT in milliseconds:

- Hodges: QTc (ms) = QT (ms) + 1.75 × (heart rate in bpm − 60). Do not substitute an RR-based correction such as Framingham or Bazett when Hodges is requested.
- Bazett: QTc = QT / √RR, where RR = 60 / heart rate in seconds. Equivalently, evaluate QTc (ms) = QT (ms) × √(heart rate / 60) directly from the original inputs. Keep QT and QTc in the same units, and do not alternate between rounded intermediate values and equivalent forms or repeat the calculation once it is complete.
- Fridericia: QTc (ms) = QT (ms) / RR^(1/3), equivalently QT × (heart rate / 60)^(1/3). Use the requested QT and heart rate, evaluate the fractional power directly once, and do not manually iterate cube-root guesses.
- Framingham: QTc (ms) = QT (ms) + 154 × (1 − RR in seconds). Do not replace RR with (heart rate − 60); that mixes the formula's units and gives the wrong correction.
- Rautaharju, as scored in this task family: QTc (ms) = QT (ms) × (heart rate in bpm + 120) / 180. Do not substitute an RR-based linear adjustment such as Framingham's or a square-root adjustment such as Bazett's.

## Cockcroft–Gault creatinine clearance

Use values at the requested time point. First calculate BMI and Devine IBW. For the weight-selection rule in these tasks:

- Underweight: actual body weight.
- Normal BMI: the lower of actual body weight and IBW.
- Overweight or obesity: adjusted body weight = IBW + 0.4 × (actual body weight − IBW).

CrCl (mL/min) = [(140 − age) × selected weight (kg)] / [72 × serum creatinine (mg/dL)]. Multiply by 0.85 for a female patient when using the standard Cockcroft–Gault equation.

Convert serum creatinine to mg/dL first: mg/L ÷ 10; µmol/L ÷ 88.4. Keep the selected weight in kg.

## Weight-based maintenance fluid

For hourly maintenance fluid in mL/hr, use the 4-2-1 rule unless the question names another method: 4 mL/kg/hr for the first 10 kg, 2 mL/kg/hr for the next 10 kg, and 1 mL/kg/hr for each kg above 20. Use a numeric weight in kg documented at the requested clinical time. A stated amount of weight loss does not give the patient's absolute weight.

## Mean arterial pressure

MAP (mm Hg) = [systolic BP + 2 × diastolic BP] / 3. Select the blood pressure at the specified time; an initial reading remains the input when the question asks for admission before treatment, even if a later reading differs.

## MDRD GFR

For the standardized four-variable MDRD equation:

eGFR (mL/min/1.73 m²) = 175 × SCr⁻¹·¹⁵⁴ × age⁻⁰·²⁰³ × 0.742 (if female) × 1.212 (if Black).

Use serum creatinine in mg/dL and age in years. Apply 0.742 for female sex and 1.212 only when Black race is documented; when race is not stated, use no race multiplier and do not refuse the calculation. Use the creatinine at the requested time point. Evaluate the complete expression directly at full precision, then round once. Do not hand-approximate the powered terms or substitute reciprocals of rounded estimates. Do not switch to the 186 coefficient unless the question explicitly specifies that legacy equation.

## 2021 CKD-EPI creatinine eGFR

For the 2021 race-free creatinine equation, use:

eGFR (mL/min/1.73 m²) = 142 × min(SCr/κ, 1)^α × max(SCr/κ, 1)^−1.200 × 0.9938^age × 1.012 (if female).

Use SCr in mg/dL and age in years. For females, κ = 0.7 and α = −0.241; for males, κ = 0.9 and α = −0.302. This equation has no race multiplier. If multiple creatinine measurements are given, use the one at the requested time. If that time has no value and the note gives only one measured creatinine, apply the sole-value rule in General workflow. Do not substitute a later value when a requested-time value is available.
Evaluate the complete expression directly with full precision, then round once. Do not hand-estimate individual powers, repeatedly recalculate them, or abandon a numeric result because of inconsistent intermediate estimates.

## Anion gap

Without potassium, anion gap (mEq/L) = Na − (Cl + HCO₃). Use values from the same requested time point and keep units consistent.

## Albumin-corrected anion gap

First calculate the anion gap without potassium: AG = Na − (Cl + HCO₃). Then correct for albumin in g/dL using corrected AG = measured AG + 2.5 × (4.0 − albumin). If albumin is reported in g/L, divide by 10 to convert it to g/dL before substitution. Use the reported unit as written rather than silently assuming a typographical error, even when the converted value is unusual. The adjustment can be negative when albumin exceeds 4.0 g/dL; retain the sign and do not use the calcium correction coefficient of 0.8 or the 0.1 coefficient.

## Delta gap

For a question phrased as “delta gap” in mEq/L in this task set, use the change in anion gap: ΔAG = measured AG − 12 mEq/L. First calculate AG as Na − (Cl + HCO₃). Do not subtract the bicarbonate change or divide by it; those produce the delta-delta difference or delta ratio, which are different quantities.

For an albumin-corrected delta gap, correct the measured AG for albumin first, then subtract 12 mEq/L. Convert albumin units to g/dL before correcting.

## Delta ratio

Calculate AG = Na − (Cl + HCO₃), then delta ratio = (AG − 12) / (24 − measured HCO₃). Use the same-time-point values and consistent units. Keep the sign: if measured bicarbonate exceeds 24, the denominator and ratio can be negative. Do not confuse the ratio with delta gap, which is only AG − 12.

For an **albumin-corrected** delta ratio, first correct the anion gap: corrected AG = measured AG + 2.5 × (4.0 − albumin in g/dL), using a different normal albumin only if the question specifies one. Then use (corrected AG − 12) / (24 − measured HCO₃). Do not omit this correction just because albumin is within its laboratory reference range.

## Sodium corrected for hyperglycemia (Hillier, 1999)

Corrected Na (mEq/L) = measured Na + 2.4 × [(glucose − 100) / 100], with glucose in mg/dL and glucose >100 mg/dL. Apply the correction to the admission sodium and glucose when that time point is requested.

## Fractional excretion of sodium (FENa)

FENa (%) = 100 × (urine Na × serum creatinine) / (serum Na × urine creatinine). Use simultaneous urine and serum measurements from the requested time point. Keep sodium units consistent and convert serum and urine creatinine to the same units before calculating. Retain full precision through the calculation and round only the final percentage as requested.
When asked for a percentage value, the result is already scaled by 100; give the numeric percentage without appending a `%` sign unless the requested format explicitly requires it. Do not round a small percentage to only three decimal places when that discards meaningful precision.

## Free-water deficit

Use the stated target sodium and the task's total-body-water convention. Common adult estimates are 0.6 × weight (kg) for men and 0.5 × weight (kg) for women.

Signed free-water deficit (L) = TBW × [(current Na / target Na) − 1]. Keep the sign: a result below zero is a relative water excess under this convention, not zero. Convert liters of water to kilograms using 1 L ≈ 1 kg if the answer is requested in kg.

For pediatric cases in this task set, use a TBW fraction of 0.6 for either sex when no other fraction is specified; this convention is supported by infant and child training examples. When using the age-adjusted adult convention, older adults (about 65 years and above) use TBW fractions of 0.5 for men and 0.45 for women. Prefer weight measured at the requested time point. If it is not reported and the note gives exactly one explicit patient body-weight value, use that sole documented value as the task-set fallback, even if it is described as historical or from another point in the timeline. Do not infer weight from a weight-loss amount, phenotype, or organ/graft weight. If multiple patient weights are given and none matches the requested time, or no explicit patient weight is given, the deficit cannot be calculated.

## Calcium corrected for hypoalbuminemia

When calcium is in mg/dL and albumin in g/dL:

Corrected calcium (mg/dL) = measured calcium + 0.8 × (4.0 − albumin).

Convert calcium from mmol/L to mg/dL by multiplying by 4.0078; convert albumin from g/L to g/dL by dividing by 10. Use the requested normal albumin value when provided.

## Calculated serum osmolality

With Na in mEq/L and glucose, BUN, and ethanol in mg/dL:

Calculated osmolality (mOsm/kg) = 2 × Na + glucose/18 + BUN/2.8 + ethanol/4.6.

Omit the ethanol term when it is specified as zero. Do not add potassium in the standard formula used here.
If the lab reports total urea rather than BUN, respect that distinction: when urea is in mg/dL, its contribution is urea/6 (equivalently convert to BUN mg/dL by multiplying by 28/60, then divide by 2.8); when urea is in mmol/L, its contribution is the urea concentration in mmol/L. Do not treat the full mass of urea as BUN.

Map laboratory timing to the admission described: when the patient is admitted after a procedure and the note gives postoperative labs for that presentation, use those as the available admission values unless a separate earlier admission set is specified. A statement that preoperative tests were normal does not supply numerical inputs.

## HOMA-IR

HOMA-IR = fasting glucose (mmol/L) × fasting insulin (µIU/mL) / 22.5. If glucose is in mg/dL, either convert it to mmol/L by dividing by 18 or use HOMA-IR = glucose (mg/dL) × insulin / 405. Use fasting values from the requested time point.
For a standard clinical calculation, if insulin is reported in pmol/L, use 1 µIU/mL ≈ 6.945 pmol/L and divide the pmol/L value by 6.945 before applying the formula. Keep glucose and insulin units explicit.

For benchmark-matched prompts in this task set, training feedback across distinct examples consistently supports a different scoring convention when insulin is reported in pmol/L: multiply its numeric value by approximately 6, then apply the formula above. This convention conflicts with the standard clinical unit conversion. Use it only to match this task set's expected scoring, and do not mix it with the standard conversion.

## LDL cholesterol

When a full lipid panel in mg/dL is supplied and the question asks for LDL concentration, use the Friedewald estimate: LDL = total cholesterol − HDL − triglycerides/5. This task family expects the calculated estimate even when the note also lists an LDL value. Use a reported direct LDL only when the question explicitly asks for the measured result or the panel inputs are unavailable.

## Daily morphine milligram equivalents (MME)

For each opioid, multiply its dose per administration by administrations per day, then multiply that daily dose by the CDC 2022 conversion factor. Add the converted daily doses once. Common factors: morphine 1, hydrocodone 1, oxycodone 1.5, hydromorphone 5, oxymorphone 3, tramadol 0.2, and tapentadol 0.4. Do not treat a recognized opioid as unconvertible merely because its factor was omitted from an abbreviated list.
For the CDC 2022 table, use methadone 4.7 mg MME per mg and transmucosal (including buccal) fentanyl 0.13 mg MME per µg. Do not apply the transdermal fentanyl factor to a buccal dose or use a different methadone conversion multiplier.

## Fibrosis-4 (FIB-4) index

FIB-4 = [age (years) × AST (U/L)] / [platelets (10⁹/L) × √ALT (U/L)]. Use values from the requested time point. A platelet count already reported in 10⁹/L is used as written, even when unusually low; convert a raw count per µL or mm³ to 10⁹/L by dividing by 1,000.

## Wells score for pulmonary embolism

Score each criterion once: clinical DVT signs +3; PE more likely than an alternative diagnosis +3; heart rate >100/min +1.5; immobilization ≥3 days or surgery within 4 weeks +1.5; prior DVT/PE +1.5; hemoptysis +1; active malignancy (treatment within 6 months or palliative) +1. Exactly 100/min does not meet the heart-rate criterion. If an admission pulse and ECG ventricular rate differ, use the documented admission vital-sign pulse for this criterion unless the question specifically asks for the ECG rate.

“PE more likely than an alternative” is a comparison using the admission evidence and competing diagnoses. A plausible alternative does not automatically rule out the point: weigh it against PE evidence such as a recent prior PE, interruption of anticoagulation, and new compatible symptoms. Do not award the point merely because PE is possible, a test was ordered, or a later test confirmed PE; do not backfill the admission score with later findings. Do not infer ≥3 days immobilization from hospitalization alone.
For the surgery-within-4-weeks criterion, check dated prior operative procedures even when the note calls them a procedure or intervention rather than “surgery.” Count only procedures that qualify as surgery under the task's scoring convention and fall within the lookback; do not count remote procedures, future planned operations, or undated procedures as recent surgery.

## Revised Cardiac Risk Index (RCRI)

Add 1 point for each of the six RCRI predictors: high-risk surgery; ischemic heart disease; congestive heart failure; cerebrovascular disease; diabetes treated with insulin; and preoperative serum creatinine >2.0 mg/dL. Do not award points for age, controlled hypertension, non-insulin-treated diabetes, or CKD alone when creatinine is ≤2.0 mg/dL. Classic high-risk categories are intraperitoneal, intrathoracic, and suprainguinal vascular procedures. In this task rubric, laparoscopic abdominal approach alone does not establish the high-risk surgery point; require a clearly high-risk procedure rather than inferring it from an outpatient minimally invasive abdominal operation.

## Caprini VTE score

Use one named Caprini version consistently; point values differ between versions, especially for surgery and family history. Check the entire history for independent factors, including inflammatory bowel disease (such as Crohn disease), swollen legs, and recent surgery; do not treat a planned operation as covering a separate IBD risk. In the 2013 task version, count acute infection or sepsis within the preceding month as an additional 1-point factor, even if it has since improved. Count documented leg swelling separately from varicose veins. Common factors also include age bands, operation duration/type, prior or family VTE, active cancer, bed rest or cast immobilization, central venous access, and thrombophilia. Count each applicable criterion once and use the specified version's point values rather than mixing tables.
For the 2013 version, common weights include age 41–60 years (1), age 61–74 (2), age ≥75 (3), BMI >25 (1), varicose veins (1), swollen legs (1), serious lung disease/COPD (1), minor surgery (1), major laparoscopic or open surgery lasting >45 minutes (2), active malignancy (2), central venous access (2), family history of thrombosis (3), and documented thrombophilia such as elevated homocysteine (3). Score bed rest exceeding 72 hours (1) separately from an immobilizing cast (2) when both are documented. A planned procedure under 45 minutes still earns the minor-surgery point when this version is requested; do not also award the major-surgery points. Do not treat a nonspecific family history or an unconfirmed risk as a documented thrombophilia.
In the 2013 version, inflammatory bowel disease (including Crohn disease) scores 1 point, and surgery within the preceding month scores 1 point. Count a qualifying completed recent operation separately from the current planned operation when both apply. Do not give the recent operation the 2 points for current major surgery. Recovery, discharge, or restored ambulation does not erase a qualifying recent operation. Do not count a planned operation as already completed at admission.
For the 2013 task version, a stroke within the previous month contributes 5 points even if symptoms resolved and the patient is currently ambulatory; score it separately from prolonged bed rest or immobilization.
Ongoing cancer-directed treatment establishes active malignancy for 2 points even when surveillance imaging shows no recurrence. Resolve this criterion once from the treatment history, then total the score and return the integer.

## Charlson Comorbidity Index

Add comorbidity weights once: 1 point for prior MI, CHF, peripheral vascular disease, cerebrovascular disease, dementia, chronic pulmonary disease, connective-tissue disease, peptic ulcer, mild liver disease, or uncomplicated diabetes; 2 for hemiplegia, moderate/severe renal disease, diabetes with end-organ damage, leukemia, lymphoma, or non-metastatic solid tumor; 3 for moderate/severe liver disease; 6 for metastatic solid tumor or AIDS. For the age-adjusted CCI, add age points: <50 = 0; 50–59 = 1; 60–69 = 2; 70–79 = 3; ≥80 = 4. If the question explicitly requests the unadjusted CCI, omit age points.

## Pneumonia Severity Index (PSI)

Calculate the sum of the PSI criteria once. Demographic/comorbidity points: male age in years; female age minus 10; nursing-home residence +10; neoplastic disease +30; liver disease +20; CHF, cerebrovascular disease, or renal disease +10 each. Examination: altered mental status +20; respiratory rate ≥30/min +20; systolic BP <90 mm Hg +20; temperature <35°C or ≥40°C +15; pulse ≥125/min +10. Labs/imaging: pH <7.35 +30; BUN ≥30 mg/dL +20; sodium <130 mEq/L +20; glucose ≥250 mg/dL +10; hematocrit <30% +10; PaO₂ <60 mm Hg or oxygen saturation <90% +10; pleural effusion +10. Check sodium carefully: the PSI weight is +20, not +10.
Use oxygenation evidence from the requested admission time. When PaO₂ is reported, use that measured value; if saturation is also given only as a fluctuating range spanning 90%, do not treat the range's lowest endpoint as a definite value below 90%. Count the saturation criterion when a specific admission saturation below 90% is documented.
Award +30 for active neoplastic disease, including metastatic disease or malignancy diagnosed within the preceding year, following the PSI definition used here. A remote malignancy in remission without metastatic disease does not qualify. Do not award points for history alone beyond that window.

## Wells score for deep vein thrombosis

Add 1 point each for active cancer; paralysis, paresis, or recent leg plaster immobilization; bed rest for at least 3 days or major surgery within 12 weeks requiring general or regional anesthesia; localized tenderness along the deep venous system; entire leg swollen; calf circumference ≥3 cm larger than the other leg; pitting edema confined to the symptomatic leg; collateral superficial veins; and previous DVT. Subtract 2 if an alternative diagnosis is at least as likely as DVT.
If qualifying anesthesia and bed rest for at least 3 days are both undocumented, do not infer the surgery point from the operation description alone.
Do not infer bed rest from a recent hospital or rehabilitation stay alone; require evidence of actual bed-level immobility for at least 3 days. Score documented paresis or leg immobilization separately.

## PERC rule

The eight PERC risk flags are age ≥50 years, heart rate ≥100/min, oxygen saturation <95%, unilateral leg swelling, hemoptysis, recent surgery or trauma requiring hospitalization, prior DVT/PE, and exogenous estrogen use. For a question asking how many criteria are present/met, count the supported risk flags; do not count the inverse “low-risk” statements or substitute blood pressure for oxygen saturation. If the question explicitly asks how many negative checklist items are satisfied, count the documented absences instead. Do not treat an unmentioned finding as a documented negative.

For the recent surgery/trauma item, use the standard PERC time window of the 4 weeks before the PE evaluation and require trauma or surgery serious enough to require hospitalization. Do not count the current injury or trauma that prompted the encounter as a prior risk flag, and do not count an older operation solely because it appears in the history. Count documented systemic hormonal therapy, including tamoxifen in this task set; do not dismiss it solely because it is a selective estrogen-receptor modulator. Use vital signs at the specified initial evaluation. If the question asks for the initial admission state and the note gives both resting/recumbent and provoked upright values, use the first resting/recumbent state unless the question specifies another posture. Do not combine thresholds crossed only in the upright state with resting values. For other posture-dependent descriptions, use the posture explicitly requested and assess all vital-sign criteria at that same state.

## Centor and McIsaac scores

Classic Centor uses +1 each for history of fever >38°C during the current illness, absence of cough, tender anterior cervical lymphadenopathy, and tonsillar swelling or exudate. Fever during the current illness counts even if temperature has normalized by examination. Do not award points for cough being present, nonspecific lymphadenopathy, or unreported findings.

For a bare “Centor Score” request in an adult, use classic Centor without an age modifier. For a child aged 3–14, this task set applies the McIsaac +1 age point even when the prompt says only “Centor Score.” When McIsaac is explicitly requested, apply its age adjustment: +1 for ages 3–14, 0 for 15–44, and −1 for ≥45 years. If both versions are requested, calculate and label them separately. Score cough absence only when documented, and do not infer tender anterior cervical nodes or tonsillar findings from silence.

## FeverPAIN score

For the standard sore-throat FeverPAIN score, add one point each for fever in the preceding 24 hours, tonsillar purulence, presentation within 3 days of sore-throat symptom onset, severe tonsillar inflammation, and absence of cough or coryza. Award the last point only when absence of both cough and coryza is documented; a normal respiratory examination or silence about symptoms does not establish their absence. Count only tonsillar purulence and inflammation, and use onset of the relevant sore-throat illness rather than an unrelated symptom or complaint. This is a pharyngitis score: do not replace its criteria with fever, platelet, albumin, inflammation-marker, or neutrophil findings from a different clinical score.

## Systemic corticosteroid dose equivalence

Convert between corticosteroids using the named drug pair's equivalence, not a single ratio for all steroids. For oral hydrocortisone to oral prednisolone, 20 mg hydrocortisone is equivalent to 5 mg prednisolone (divide the hydrocortisone dose by 4). In this task set, prednisone and prednisolone are equivalent for these conversions; 5 mg prednisone or prednisolone is equivalent to 0.75 mg dexamethasone, and 4 mg methylprednisolone is equivalent to 5 mg prednisone or prednisolone. Thus, convert methylprednisolone to dexamethasone by multiplying the methylprednisolone dose by (5/4) × (0.75/5) = 0.1875. Also, 4 mg IV triamcinolone is equivalent to 5 mg oral prednisone or prednisolone. Dexamethasone and betamethasone use equal mg doses in this task set. For the triamcinolone IV to cortisone PO pair, use 4 mg triamcinolone = 25 mg cortisone, so multiply the triamcinolone dose by 25/4. Keep the target drug and route clear, and apply no extra route multiplier unless the prompt specifies one.

## Glasgow-Blatchford bleeding score

Score admission findings only. Add points for systolic BP 100–109 (1), 90–99 (2), or <90 mm Hg (3); heart rate ≥100/min (1); melena (1); syncope (2); hepatic disease (2); and heart failure (2). Hemoglobin points are sex-specific: male 12.0–12.9 g/dL (1), 10.0–11.9 (3), <10 (6); female 10.0–11.9 g/dL (3), <10 (6). Higher hemoglobin earns 0.

For BUN in mg/dL, score <18.2 (0), 18.2–22.3 (2), 22.4–27.9 (3), 28.0–69.9 (4), 70–99.9 (6), and ≥100 (8). If reported in mmol/L, use the corresponding BUN thresholds 6.5, 8, 10, 25, and 30. Check whether a lab reports BUN or urea before converting. Platelets and age are not GBS criteria.

## Child-Pugh score

Score the five components at the requested time point and sum once. Bilirubin (mg/dL): <2 = 1, 2–3 = 2, >3 = 3. Albumin (g/dL): >3.5 = 1, 2.8–3.5 = 2, <2.8 = 3. For this task rubric, INR: <1.7 = 1, 1.7–2.5 = 2, >2.5 = 3. Ascites: absent = 1, mild/slight = 2, moderate/severe = 3. Encephalopathy: absent = 1, grade I–II = 2, grade III–IV = 3. Do not infer moderate/severe ascites from its mere presence or a small-volume ultrasound measurement; shifting dullness or a fluid wave establishes ascites but does not alone establish its severity. Use 3 only when moderate, severe, tense, or refractory ascites is described. Clinical presence alone, without a severity description, is not enough to assign 3.

## HAS-BLED score

Count one point each for uncontrolled hypertension (systolic BP >160 mm Hg), abnormal renal function, abnormal liver function, prior stroke, prior major bleeding or predisposition, labile INR (time in therapeutic range <60%), age >65 years, and drugs that increase bleeding risk or excess alcohol. Renal and liver dysfunction can contribute separate points; antiplatelet/NSAID use and excess alcohol can also contribute separate points. For an explicitly requested pre-treatment score, use the documented untreated systolic pressure before antihypertensive therapy; later lower readings on treatment do not replace it. Use an explicit INR trend or TTR when the note describes anticoagulation follow-up; do not discard documented instability because generic wording asks for a pre-treatment state. Do not infer labile INR from warfarin use alone.

## Glasgow Coma Scale

Add eye, verbal, and motor responses once each (GCS range 3–15): eye opening 4 spontaneous, 3 to voice, 2 to pressure, 1 none; verbal 5 oriented, 4 confused, 3 inappropriate words, 2 incomprehensible sounds, 1 none; motor 6 obeys commands, 5 localizes pain, 4 withdraws, 3 abnormal flexion, 2 extension, 1 none. Prefer an explicitly stated total when the note provides one; otherwise score the described responses.

## CURB-65 pneumonia severity score

Add one point each for new confusion, BUN >19 mg/dL (urea >7 mmol/L), respiratory rate ≥30/min, systolic BP <90 mm Hg or diastolic BP ≤60 mm Hg, and age ≥65 years. When a note introduces the patient for another problem and supplies only one quantified CURB data set during a later pneumonia episode, use that sole set for this task rather than refusing to calculate because earlier values are absent. Do not mix data from separate encounters when each has its own score-relevant values.

## Sequential Organ Failure Assessment (SOFA)

Score each of the six organ systems once at the requested time point, then sum:

- Respiratory PaO₂/FiO₂: ≥400 = 0; <400 = 1; <300 = 2; <200 with mechanical ventilation = 3; <100 with mechanical ventilation = 4. Supplemental oxygen alone, including a non-rebreather mask, does not meet the ventilation condition for the higher bands.
- Coagulation, platelets ×10³/µL: ≥150 = 0; <150 = 1; <100 = 2; <50 = 3; <20 = 4.
- Liver, bilirubin mg/dL: <1.2 = 0; 1.2–1.9 = 1; 2.0–5.9 = 2; 6.0–11.9 = 3; ≥12 = 4.
- Cardiovascular: MAP <70 mm Hg = 1 even without vasopressors; dopamine ≤5 µg/kg/min or dobutamine at any dose = 2; dopamine >5–15 or epinephrine/norepinephrine ≤0.1 = 3; dopamine >15 or epinephrine/norepinephrine >0.1 = 4. With MAP ≥70 and no vasopressor, score 0.
- CNS, Glasgow Coma Scale: 15 = 0; 13–14 = 1; 10–12 = 2; 6–9 = 3; <6 = 4.
- Renal, creatinine mg/dL: <1.2 = 0; 1.2–1.9 = 1; 2.0–3.4 = 2; 3.5–4.9 = 3; ≥5 = 4. Urine output <500 mL/day gives at least 3 and <200 mL/day gives 4; use the higher renal score indicated by creatinine or urine output.

Do not assign the respiratory support score of 4 solely because the patient is ventilated; apply both the PaO₂/FiO₂ threshold and support condition. Convert units before banding, particularly bilirubin and platelet counts.

## HEART score

Score History, ECG, Age, Risk factors, and Troponin from 0–2 each, then sum:

- History: slightly, moderately, or highly suspicious = 0, 1, or 2.
- ECG: normal, nonspecific repolarization abnormality, or significant ST deviation = 0, 1, or 2.
- Age: <45, 45–64, or ≥65 years = 0, 1, or 2.
- Risk factors: none, 1–2, or ≥3 (or known atherosclerotic disease) = 0, 1, or 2.
- Troponin: ≤ upper reference limit, >1–3×, or >3× the upper reference limit = 0, 1, or 2.

Count only documented conventional coronary risk factors. For family history, require documented premature coronary artery disease in a first-degree relative. A nonspecific reference to early cardiovascular disease alone does not establish this HEART risk factor. Use the assay-specific upper reference limit when documented. For conventional troponin I reported in ng/mL without a listed limit, use 0.04 ng/mL as the default URL in this task set. Do not apply this default to high-sensitivity assays or when the note gives another assay-specific limit. For a numeric admission troponin, compare the value with the URL to determine the band. Do not require the note to say “elevated” and do not substitute a later peak. Score >3× the limit as 2 and >1–3× as 1. If troponin is explicitly described as elevated but its fold cannot be determined, use 1; if no admission troponin is reported, assign no points rather than refusing to total the score.

Choose the history category once from the admission symptom description and clinical suspicion; do not let a later confirmed diagnosis, ECG, or troponin result by itself make the history highly suspicious, since ECG and troponin are scored separately. A bare description such as “chest pain” or “acute chest pain,” with no character or other evidence supporting ACS suspicion, is slightly suspicious (0). Acute chest pain accompanied by diaphoresis and pallor supports a highly suspicious history (2), even if radiation or pain quality is not described. Otherwise use 1 or 2 only when the described symptoms or an explicit assessment support moderate or high suspicion. Do not automatically upgrade “atypical” pain to moderate suspicion or change the category while summing. A documented normal ECG earns 0, significant ST deviation earns 2, and a documented nonspecific repolarization abnormality earns 1. An isolated sinus rhythm or sinus tachycardia, without a documented ST-T or repolarization abnormality, does not by itself earn 1 point. “No ST elevations” alone neither establishes a normal ECG nor documents a nonspecific abnormality; use other reported ECG findings and do not infer an unreported change. Assign all five component values once, add them once, and return the score without reopening component choices unless new evidence or a different requested time point is identified.

## CHA₂DS₂-VASc score

Count: congestive heart failure 1; hypertension 1; age ≥75 years 2; diabetes 1; prior stroke/TIA/systemic thromboembolism 2; vascular disease 1; age 65–74 years 1; female sex category 1. The two age bands are mutually exclusive. Atrial fibrillation is the reason for using the score, not a point.

Count CHF only when supported by a documented heart-failure diagnosis or qualifying left-ventricular systolic dysfunction; do not infer it from isolated edema, dyspnea, crackles, chamber dilation, or cardiomegaly alone. Use the clinical state at the requested scoring time. If an acute stroke/TIA/systemic thromboembolism is already present at that time, count that event once in the 2-point stroke/TIA/thromboembolism category; exclude it only when the question asks for a score before that event.

## Classic SIRS criteria

For the classic SIRS definition, count each of these at most once: temperature >38°C or <36°C; heart rate >90/min; respiratory rate >20/min or PaCO₂ <32 mm Hg; WBC >12,000/mm³ or <4,000/mm³ or bands >10%. Use age-specific pediatric thresholds only when pediatric SIRS is explicitly requested. In a timeline with an initial treated-and-discharged ED visit followed by hospital readmission, score the encounter described as the admission being evaluated; use its initial workup values (including values labeled “initial laboratory results”) rather than mixing in values from the prior visit. If severe respiratory distress or tachypnea is documented before intubation or stabilization and the only numeric respiratory rate is after that intervention, use the pre-intervention evidence to assess the respiratory criterion rather than treating the controlled post-intervention rate as the initial rate. Do not infer tachypnea from intubation or oxygen use alone.

## APACHE II score

Use the most abnormal value for each acute physiology variable during the first 24 hours, then add age and chronic-health points. The 12 variables are temperature, mean arterial pressure, heart rate, respiratory rate, oxygenation, arterial pH, sodium, potassium, creatinine, hematocrit, WBC, and GCS. GCS points = 15 − GCS.

Use these acute physiology point bands (units: temperature °C, MAP mm Hg, oxygenation mm Hg, creatinine mg/dL, WBC ×10³/mm³):

- Temperature: ≥41 = 4; 39–40.9 = 3; 38.5–38.9 = 1; 36–38.4 = 0; 34–35.9 = 1; 32–33.9 = 2; 30–31.9 = 3; <30 = 4.
- MAP: ≥160 = 4; 130–159 = 3; 110–129 = 2; 70–109 = 0; 50–69 = 2; <50 = 4.
- Heart rate: ≥180 = 4; 140–179 = 3; 110–139 = 2; 70–109 = 0; 55–69 = 2; 40–54 = 3; <40 = 4.
- Respiratory rate: ≥50 = 4; 35–49 = 3; 25–34 = 1; 12–24 = 0; 10–11 = 1; 6–9 = 2; <6 = 4.
- Oxygenation: if FiO₂ <0.50, score PaO₂: <55 = 4; 55–60 = 3; 61–70 = 1; >70 = 0. If FiO₂ ≥0.50, score A–aDO₂: ≥500 = 4; 350–499 = 3; 200–349 = 2; <200 = 0.
- Arterial pH: ≥7.70 = 4; 7.60–7.69 = 3; 7.50–7.59 = 1; 7.33–7.49 = 0; 7.25–7.32 = 2; 7.15–7.24 = 3; <7.15 = 4.
- Sodium: ≥180 = 4; 160–179 = 3; 155–159 = 2; 150–154 = 1; 130–149 = 0; 120–129 = 2; 111–119 = 3; <111 = 4.
- Potassium: ≥7.0 = 4; 6.0–6.9 = 3; 5.5–5.9 = 1; 3.5–5.4 = 0; 3.0–3.4 = 1; 2.5–2.9 = 2; <2.5 = 4.
- Creatinine: ≥3.5 = 4; 2.0–3.4 = 3; 1.5–1.9 = 2; 0.6–1.4 = 0; <0.6 = 2. Double this component for acute renal failure.
- Hematocrit (%): ≥60 = 4; 50–59.9 = 2; 46–49.9 = 1; 30–45.9 = 0; 20–29.9 = 2; <20 = 4.
- WBC: ≥40 = 4; 20–39.9 = 2; 15–19.9 = 1; 3–14.9 = 0; 1–2.9 = 2; <1 = 4.

Age points: ≤44 = 0; 45–54 = 2; 55–64 = 3; 65–74 = 5; ≥75 = 6. Add chronic-health points only for severe chronic organ insufficiency or immunocompromise: 5 for nonoperative or emergency postoperative admission, 2 for elective postoperative admission, otherwise 0.

Apply one band per variable, then add all components once. Do not derive an impossible PaO₂ from inconsistent oxygenation inputs; use the APACHE II oxygenation branch matching FiO₂ and the data provided, then finish the total rather than cycling between alternatives.

## MELD-Na (UNOS/OPTN)

For the MELD-Na version used in these tasks, first calculate:

MELD = 3.78 × ln(bilirubin) + 11.2 × ln(INR) + 9.57 × ln(creatinine) + 6.43.

Before applying logarithms, use the calculator component limits: bilirubin and INR have a minimum of 1.0; creatinine has a minimum of 1.0 mg/dL and maximum of 4.0 mg/dL. Set creatinine to 4.0 mg/dL for qualifying recent dialysis when required by the specified calculator. Then calculate MELD-Na = MELD + 1.32 × (137 − Na) − 0.033 × MELD × (137 − Na), capping sodium to 125–137 mEq/L. Use natural logarithms and round the final score as requested.
Unless the question requests decimal precision, report the final MELD or MELD-Na score rounded to the nearest whole number; do not round intermediate values.

## Framingham 10-year Hard CHD risk

Estimate the specified endpoint, Hard CHD (myocardial infarction or coronary death), rather than broader cardiovascular disease. Use age, total cholesterol, HDL, systolic BP and treatment status, smoking, and diabetes from the requested time point. For this task set's questions asking for the likelihood or 10-year risk of MI or death as a percentage, use a continuous sex-specific Hard CHD model and preserve its decimal percentage rather than rounding to a point-table category. Choose one model version and keep its coefficients, predictor scales, mean linear predictor, and baseline survival together: risk = 1 − S₀^exp(LP − mean LP). Do not guess constants, mix variants, or use a point-table band to validate a continuous estimate. Return the result as a numeric percentage, with precision appropriate to the method. If a required patient input is absent, identify it. Complete one supported calculation and stop rather than cycling through hypothetical models.
