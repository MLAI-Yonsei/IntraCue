# Symptom-to-diagnosis decision guide

Choose the single best-supported diagnosis from the supplied label set. Give greatest weight to specific combinations, morphology, timing, triggers, location, and associated symptoms. Fever, fatigue, headache, dizziness, nausea, and itching are common and weak on their own.

- Use only facts stated in the case. Do not invent a medication start, exposure, measured blood pressure, fever, rash morphology, or disease history.
- Compare the leading candidates directly. A symptom that can occur in a disease is weaker than a feature that separates it from its closest competitor.
- A finding that is not mentioned is unknown, not explicitly absent. Missing hallmark findings lower confidence but do not prove their absence. If two labels remain plausible, choose the one explaining the most distinctive reported features and do not overstate certainty.
- In a constrained-label task, select a listed diagnosis rather than adding an unlisted alternative. End with the exact canonical label in `[DIAGNOSIS]label[/DIAGNOSIS]`.

Frequent anchors from the examples:

- Excess thirst together with frequent urination, especially with fatigue or persistent blurred vision, favors **diabetes**. Fatigue, weakness, increased appetite, or blurred vision alone is not enough to infer diabetes without the thirst/polyuria pattern. Frequent urination with painful urination or blood favors **urinary tract infection**. Do not use headache or transient visual distortion alone to infer diabetes.
- Yellow skin or eyes together with dark urine and itching strongly favors **jaundice**.
- Neck pain plus radiating symptoms, weakness, balance difficulty, or lightheadedness favors **cervical spondylosis**. Swollen, painful joints with stiffness that limits walking or general movement favors **arthritis**.
- Headache with chest discomfort and dizziness can occur in the training examples labeled **hypertension**, but these symptoms are nonspecific. Do not claim a blood pressure measurement that was not provided.
- Isolated fatigue, weakness, or daytime sleepiness is nonspecific; do not infer malaria, fever, chills, or sweating. For this sparse profile only, **chicken pox** is a very-low-confidence benchmark tie-breaker; prefer better-supported labels.

