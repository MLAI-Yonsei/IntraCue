# MELD-Na (UNOS/OPTN)

Triggers: MELD-Na, MELD Na, UNOS, OPTN, Model for End-Stage Liver Disease, liver allocation score.

- For the classic UNOS/OPTN MELD-Na calculation, first convert creatinine to mg/dL. Use the MELD inputs with the prescribed floors/caps: bilirubin and INR at least 1.0; creatinine at least 1.0 and at most 4.0 mg/dL; set creatinine to 4.0 for qualifying dialysis (at least two sessions in the prior week or continuous dialysis for at least 24 hours).
- Calculate base MELD as `10 × [0.957 ln(creatinine) + 0.378 ln(bilirubin) + 1.120 ln(INR)] + 6.43`. Do not multiply the constant 6.43 by 10.
- For MELD-Na, cap sodium to 125–137 mEq/L. When base MELD >11, calculate `MELD-Na = MELD + 1.32 × (137 − Na) − 0.033 × MELD × (137 − Na)`. Apply the named version's rounding convention only at the end.
- Use values from the requested time point and only dialysis sessions completed by that time. When scoring the initial pretreatment state, do not count dialysis performed later in the same hospitalization toward the two-sessions-in-the-prior-week criterion.
